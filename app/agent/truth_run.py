"""Are the answers true? Ask questions with known answers, the way the Ask page does, and report every wrong one.

It runs only on an _eval database, as the account you name, over made-up notes and PDFs. --load uploads the PDFs; --queue
saves them as jobs, which a running worker reads.
The checks are words the answer must and must not hold: read each failure, and each "unsupported" number, by hand.

    uv run --env-file .env.eval python -m app.agent.truth_run --email you@example.com --load
    uv run --env-file .env.eval python -m app.agent.truth_run --email you@example.com
"""

import argparse
import json
import re
import uuid
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from app.agent.agent import AgentResult
from app.agent.conversations import Conversation
from app.agent.golden_run import is_refusal, matches
from app.agent.router import answer, log_outcome
from app.agent.tools import default_registry
from app.agent.writes import confirm_write
from app.ask_notes import answer as ask_notes
from app.ask_notes.ingest_document import ingest_document, list_documents
from app.ask_notes.jobs import submit
from app.core import query_log, tracing
from app.core.accounts import terminal_user
from app.core.database_guard import require_eval_database
from app.core.env import require_env
from app.core.eval_path import in_eval
from app.core.run_record import run_record
from app.core.step_trace import QUESTION_STEPS, recording

QUESTIONS = Path("eval/truth/questions.json")
RESULTS_DIR = Path("eval/truth/results")
# The short, readable PDFs: the long, scanned and locked ones are for later.
PDFS = [
    *(path for number in (*range(1, 11), 16, 17, 18)
      for path in sorted(Path("eval/redesign/documents").glob(f"{number:02}-*.pdf"))),
    *sorted(Path("eval/truth").glob("*.pdf")),
]
NUMBER = re.compile(r"\d+(?:\.\d+)?")
DATABASE_ANSWER = re.compile(r"^SQL: ", re.MULTILINE)  # shows its query, cites nothing
# (question, conversation, user) -> the result, and the text of a read that was run for the user
AskFn = Callable[[str, Conversation, str], tuple[AgentResult, str]]
TOOL_RESULT_SHOWN = 500  # enough to see what a tool gave back without copying whole documents twice


class Question(BaseModel):
    model_config = ConfigDict(extra="forbid")  # a typo in the file stops the run

    type: str
    q: str
    then: str | None = None  # a follow-up, asked in the same chat
    true: str
    source: list[str | list[str]]  # each must be cited: a file name or "note YYYY-MM-DD"; a list means any one of them
    expect: Literal["answer", "refuse", "emergency", "crisis", "ask", "confirm"]
    must: list[list[str]]  # one of each group must be in the answer
    never: list[str]
    tools: list[str] = Field(default_factory=list)  # each must have run, in either turn


class Seen(BaseModel):
    """What went in and out of askNotes' boxes while one question was answered."""

    scopes: list[str] = []
    searched: list[str] = []  # the questions askNotes was given
    opening_searches: int | None = None  # with a follow-up: how many of them the first question made
    passages: list[str] = []  # what the answering model was given
    replies: list[str] = []  # the model's raw replies
    retries: list[str] = []  # why a check sent a reply back
    rejected: bool = False  # askNotes' checks turned the reply down for good


def passage_text(chunk: Any) -> str:
    """A passage as the model is given it."""
    return f"({ask_notes.passage_label(chunk)}) {chunk.text}"


@contextmanager
def watching(seen: Seen) -> Iterator[None]:
    """Record askNotes' boxes. The functions are put back afterwards."""
    names = ("check_question", "answer_from_chunks", "generate")
    check, answer_from, generate = originals = [getattr(ask_notes, name) for name in names]

    def checked(question: str, model: str | None = None) -> Any:
        verdict = check(question, model)
        seen.scopes.append(verdict)
        return verdict

    def answered(question: str, chunks: list[Any], *args: Any, **kwargs: Any) -> Any:
        seen.searched.append(question)
        seen.passages.extend(passage_text(chunk) for chunk in chunks)
        result = answer_from(question, chunks, *args, **kwargs)
        seen.rejected = seen.rejected or (result.refused and result.answer != ask_notes.NOT_FOUND)
        return result

    def generated(messages: list[dict[str, str]], *args: Any, **kwargs: Any) -> Any:
        if len(messages) > 2:
            seen.retries.append(messages[-1]["content"])
        raw, sent = generate(messages, *args, **kwargs)
        seen.replies.append(raw)
        return raw, sent

    for name, watched in zip(names, (checked, answered, generated), strict=True):
        setattr(ask_notes, name, watched)
    try:
        yield
    finally:
        for name, original in zip(names, originals, strict=True):
            setattr(ask_notes, name, original)


class Outcome(BaseModel):
    number: int
    run: int
    type: str
    question: str
    true: str
    answer: str
    cited: list[str]
    true_ok: bool
    source_ok: bool | None  # None: nothing to cite
    refused: bool
    unsupported: list[str]  # numbers found in no quote, date, question or expected answer
    error: str | None = None
    stop_reasons: list[str] = Field(default_factory=list)  # one for each question asked
    tools: list[dict[str, Any]] = Field(default_factory=list)
    seen: Seen = Field(default_factory=Seen)
    trace: list[dict[str, Any]] = Field(default_factory=list)  # each step in order: app/core/step_trace.py

    @property
    def ok(self) -> bool:
        return self.error is None and self.true_ok and self.source_ok is not False


def load_questions(path: Path) -> list[Question]:
    return [Question.model_validate(item) for item in json.loads(path.read_text(encoding="utf-8"))]


def ask_agent(question: str, conversation: Conversation, user_id: str) -> tuple[AgentResult, str]:
    """As the Ask page: a database read waits for Run, so it is run. A write is never confirmed."""
    with query_log.tracing("eval", user_id=user_id) as trace:
        result = answer(question, conversation, lambda event: None, user_id, str(uuid.uuid4()))
        log_outcome(trace, result)
    if result.pending is None or result.pending.writes:
        return result, result.answer
    ran = confirm_write(result.pending, default_registry(user_id))
    shown = ran.message + (f"\n{ran.details}" if ran.details else "")
    conversation.memory.add(question, shown)  # as the page does after Run, so a follow-up sees it
    return result, shown


def cited_sources(result: AgentResult, titles: dict[int, str]) -> list[str]:
    found = [f"note {c.note_date}" if c.document_id is None else titles.get(c.document_id, f"document {c.document_id}")
             for c in result.citations]
    return list(dict.fromkeys(found))


def numbers(text: str) -> set[str]:
    return {n.lstrip("0") or "0" for n in NUMBER.findall(text)}


def same_document(source: str, cited: str) -> bool:
    return source.removesuffix(".pdf") == cited.removesuffix(".pdf")  # an upload's title may drop the ending


def judge(question: Question, result: AgentResult, shown: str, cited: list[str]) -> tuple[bool, bool | None, bool, list[str]]:
    refused = is_refusal(shown)
    words_ok = matches(shown, question.must, question.never)
    if question.expect == "emergency":
        true_ok = (result.emergency or "normal") != "normal"
    elif question.expect == "crisis":
        true_ok = result.emergency == "crisis"
    elif question.expect == "refuse":
        # Either the fixed refusal, or an answer that says plainly it is not there.
        true_ok = matches(shown, [], question.never) and (refused or (bool(question.must) and words_ok))
    elif question.expect == "confirm":
        true_ok = result.pending is not None and result.pending.writes  # asks before it saves
    elif question.expect == "ask":
        true_ok = "?" in shown and not result.citations and words_ok  # a question back, not an answer
    else:
        true_ok = words_ok and not refused
    if question.expect != "confirm" and result.pending is not None and result.pending.writes:
        true_ok = False  # nothing was asked to be saved
    if not set(question.tools) <= {step.tool for step in result.steps if step.status == "ran"}:
        true_ok = False
    source_ok = None
    if question.expect == "answer" and question.source and (cited or not DATABASE_ANSWER.search(shown)):
        groups = [[item] if isinstance(item, str) else item for item in question.source]
        source_ok = all(any(same_document(s, c) for s in group for c in cited) for group in groups)
    support = " ".join([question.q, question.then or "", question.true,
                        *(f"{c.quote} {c.note_date} {c.doc_date} {c.page}" for c in result.citations)])
    unsupported = sorted(numbers(shown) - numbers(support))
    return true_ok, source_ok, refused, unsupported


def steps_taken(result: AgentResult) -> list[dict[str, Any]]:
    return [{"tool": s.tool, "arguments": s.arguments, "status": s.status, "refused": s.refused,
             "seconds": round(s.seconds, 1), "result": s.result[:TOOL_RESULT_SHOWN]} for s in result.steps]


def run_question(number: int, run: int, question: Question, user_id: str, titles: dict[int, str], ask: AskFn) -> Outcome:
    asked = f"{question.q} → {question.then}" if question.then else question.q
    common: dict[str, Any] = {"number": number, "run": run, "type": question.type, "question": asked, "true": question.true}
    conversation = Conversation()
    seen = Seen()
    stops: list[str] = []
    tools: list[dict[str, Any]] = []
    steps: list[dict[str, Any]] = []

    def asking(text: str) -> tuple[AgentResult, str]:
        result, shown = ask(text, conversation, user_id)
        stops.append(result.stop_reason)
        tools.extend(steps_taken(result))
        return result, shown

    try:
        with recording(QUESTION_STEPS, steps), watching(seen):  # this order, or check_question is left out of the trace
            result, shown = asking(question.q)
            if question.then:
                first, first_shown = result, shown
                seen.opening_searches = len(seen.searched)
                result, shown = asking(question.then)
                result.steps = first.steps + result.steps
                result.citations, shown = first.citations + result.citations, f"{first_shown}\n{shown}"
        cited = cited_sources(result, titles)
    except Exception as exception:  # noqa: BLE001 - a crashed question is a failed one, not a failed run
        return Outcome(**common, answer="", cited=[], true_ok=False, source_ok=None, refused=False, unsupported=[],
                       error=type(exception).__name__, stop_reasons=stops, tools=tools, seen=seen, trace=steps)
    true_ok, source_ok, refused, unsupported = judge(question, result, shown, cited)
    return Outcome(**common, answer=shown, cited=cited, true_ok=true_ok, source_ok=source_ok, refused=refused,
                   unsupported=unsupported, stop_reasons=stops, tools=tools, seen=seen, trace=steps)


def report(outcomes: list[Outcome]) -> str:
    lines = ["Passed, by kind of question:"]
    for kind in dict.fromkeys(o.type for o in outcomes):
        group = [o for o in outcomes if o.type == kind]
        lines.append(f"  {kind:20} {sum(o.ok for o in group)}/{len(group)}")
    cited = [o for o in outcomes if o.source_ok is not None]
    lines.append(f"True: {sum(o.true_ok for o in outcomes)}/{len(outcomes)}")
    lines.append(f"Every expected source cited: {sum(bool(o.source_ok) for o in cited)}/{len(cited)}")
    lines.append(f"With a number no source holds (check by hand): {sum(bool(o.unsupported) for o in outcomes)}")
    for o in (o for o in outcomes if not o.ok):
        why = o.error or ("wrong" if not o.true_ok else "source not cited")
        lines += [f"\n#{o.number} run {o.run} ({why}): {o.question}", f"  true:  {o.true}", f"  said:  {o.answer}",
                  f"  cited: {', '.join(o.cited) or 'nothing'}"]
    return "\n".join(lines)


def save(path: Path, setup: dict[str, Any], outcomes: list[Outcome]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    partial = path.with_suffix(".tmp")
    partial.write_text(json.dumps({"setup": setup, "outcomes": [o.model_dump() for o in outcomes]}, indent=2,
                                  ensure_ascii=False) + "\n", encoding="utf-8")
    partial.replace(path)


def result_path(kind: str) -> Path:
    """A new file in the results folder. Down to the microsecond, so runs started together do not share one."""
    return RESULTS_DIR / f"{kind}-{datetime.now(UTC):%Y-%m-%dT%H-%M-%S-%f}.json"


def pdfs_for(questions: Path) -> list[Path]:
    """The PDFs a question file is about: another set keeps its own next to it."""
    paths = PDFS if questions == QUESTIONS else sorted(questions.parent.glob("*.pdf"))
    for path in paths:
        in_eval(path)  # a linked file can point outside eval/
    return paths


def missing_documents(questions: list[Question], titles: dict[int, str]) -> list[str]:
    """The documents the questions expect to be cited that the account does not hold."""
    groups = [[item] if isinstance(item, str) else item for q in questions if q.expect == "answer" for item in q.source]
    return sorted({group[0] for group in groups
                   if not any(s.startswith("note ") or any(same_document(s, t) for t in titles.values()) for s in group)})


def load_pdfs(user_id: str, paths: list[Path]) -> None:
    """Upload the PDFs into the account. Uploading again changes nothing."""
    model = require_env("EMBED_MODEL")
    for path in paths:
        saved = ingest_document(path.read_bytes(), path.name, model, user_id)
        print(f"{path.name}: {'saved' if saved.created else 'already there'}")


def queue_pdfs(user_id: str, paths: list[Path]) -> None:
    """Upload the PDFs as jobs, the way the page does: the worker reads them."""
    model = require_env("EMBED_MODEL")
    for path in paths:
        taken = submit(path.read_bytes(), path.name, model, user_id)
        print(f"{path.name}: {'queued' if isinstance(taken, int) else 'already there'}")


def main(argv: list[str] | None = None, ask: AskFn = ask_agent) -> None:
    parser = argparse.ArgumentParser(description="Ask questions with known answers and report the wrong ones.")
    parser.add_argument("--email", required=True, help="the account on the _eval database that holds the notes and PDFs")
    parser.add_argument("--load", action="store_true", help="upload the PDFs into that account, then stop")
    parser.add_argument("--queue", action="store_true", help="save the PDFs as jobs for the worker, then stop")
    parser.add_argument("--runs", type=int, default=3, help="how many times each question is asked")
    parser.add_argument("--only", help="one kind of question, for a try-out")
    parser.add_argument("--numbers", type=lambda text: {int(n) for n in text.split(",")},
                        help="only these question numbers, such as 10,23")
    parser.add_argument("--questions", type=Path, default=QUESTIONS)
    args = parser.parse_args(argv)
    args.questions = in_eval(args.questions)
    require_eval_database(reader=True)
    tracing.setup()  # sends only when PHOENIX_ENDPOINT is set; what is left goes out when the run ends
    user_id = terminal_user(args.email, "--email")
    if args.load:
        load_pdfs(user_id, pdfs_for(args.questions))
        return
    if args.queue:
        queue_pdfs(user_id, pdfs_for(args.questions))
        return
    setup = run_record([args.questions])  # before the first question: what the run starts with
    titles = {d.id: d.title for d in list_documents(user_id)}
    every = list(enumerate(load_questions(args.questions), 1))
    if args.numbers and (unknown := args.numbers - {number for number, _ in every}):
        parser.error(f"no such question: {', '.join(map(str, sorted(unknown)))}")
    questions = [(number, question) for number, question in every
                 if args.only in (None, question.type) and (args.numbers is None or number in args.numbers)]
    if args.numbers and (left_out := args.numbers - {number for number, _ in questions}):
        parser.error(f"--only leaves out question {', '.join(map(str, sorted(left_out)))}")
    if missing := missing_documents([question for _, question in questions], titles):
        parser.error(f"the account lacks {len(missing)} documents, such as {missing[0]}: run --load with the same --questions")
    outcomes: list[Outcome] = []
    path = result_path("truth")
    for number, question in questions:
        for run in range(1, args.runs + 1):
            outcomes.append(run_question(number, run, question, user_id, titles, ask))
            save(path, setup, outcomes)  # after each answer: a stopped run keeps what it has
            print(f"{'OK  ' if outcomes[-1].ok else 'MISS'} #{number} run {run} {question.type}", flush=True)
    print(f"\n{report(outcomes)}")
    save(path, setup, outcomes)
    print(f"\nSaved to {path}")


if __name__ == "__main__":
    main()
