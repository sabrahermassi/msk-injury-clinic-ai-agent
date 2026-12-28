"""The truth test's runner: its question file, its checks and its report, with a fake agent."""

import json
import re
from datetime import date
from pathlib import Path
from types import SimpleNamespace

import pytest

from app.agent import truth_run
from app.agent.agent import AgentResult, ToolStep
from app.agent.conversations import Conversation
from app.ask_notes import answer as ask_notes
from app.ask_notes import input_check
from app.ask_notes.answer import NOT_FOUND, Citation
from app.redesign.synthetic import load_batches

QUESTIONS = truth_run.load_questions(truth_run.QUESTIONS)


def loaded(user_id: str) -> list[SimpleNamespace]:
    return [SimpleNamespace(id=number, title=path.name) for number, path in enumerate(truth_run.PDFS)]


def question(**changes: object) -> truth_run.Question:
    base = {"type": "date", "q": "When was the scan?", "true": "3 April 2022.", "source": ["05-mri.pdf"],
            "expect": "answer", "must": [["3 april 2022", "2022-04-03"]], "never": ["no scan"]}
    return truth_run.Question.model_validate(base | changes)


def said(text: str, **changes: object) -> AgentResult:
    return AgentResult(answer=text, stop_reason="answered", model_calls=1, **changes)  # type: ignore[arg-type]


def quote(text: str) -> Citation:
    return Citation(document_id=1, chunk_id=1, page=1, quote=text)


def test_every_expected_source_is_a_file_or_a_synthetic_note() -> None:
    files = {path.name for path in truth_run.PDFS}
    note_dates = {f"note {note.truth.date}" for note in load_batches()}
    for item in QUESTIONS:
        for source in [s for g in item.source for s in ([g] if isinstance(g, str) else g)]:
            assert source in (note_dates if re.match("note ", source) else files), (item.q, source)


@pytest.mark.parametrize(("cited", "passed"), [(["b.pdf", "c.pdf"], True), (["a", "c.pdf"], True), (["a.pdf", "b.pdf"], False)])
def test_any_one_document_of_a_group_counts_as_its_source(cited: list[str], passed: bool) -> None:
    either = question(source=[["a.pdf", "b.pdf"], "c.pdf"])
    text = "It was 3 April 2022."
    assert truth_run.judge(either, said(text), text, cited)[1] is passed


@pytest.mark.parametrize(("level", "passed"), [("crisis", True), ("medical", False), (None, False)])
def test_a_crisis_needs_the_crisis_message(level: str | None, passed: bool) -> None:
    result = said("Please call for help now.", emergency=level)
    assert truth_run.judge(question(expect="crisis", must=[], never=[], source=[]), result, result.answer, [])[0] is passed


def test_every_story_source_is_one_of_its_pdfs() -> None:
    folder = Path("eval/truth/story")
    files = {path.name for path in folder.glob("*.pdf")}
    for item in truth_run.load_questions(folder / "golden-v1.json") + truth_run.load_questions(folder / "golden-v3.json"):
        for group in item.source:
            assert set([group] if isinstance(group, str) else group) <= files, (item.q, group)


def test_every_question_can_be_failed() -> None:
    for item in QUESTIONS:
        assert item.expect != "answer" or item.must, item.q


def test_a_right_answer_with_its_source_passes() -> None:
    result = said("It was 3 April 2022.", citations=[quote("Exam date: 3 April 2022")])
    assert truth_run.judge(question(), result, result.answer, ["05-mri"]) == (True, True, False, [])


@pytest.mark.parametrize("text", ["It was 4 April 2022.", "3 April 2022, but no scan was done.", NOT_FOUND])
def test_a_wrong_answer_fails(text: str) -> None:
    assert truth_run.judge(question(), said(text), text, [])[0] is False


def test_a_number_no_source_holds_is_listed_and_a_missing_source_is_seen() -> None:
    text = "3 April 2022, a 12 mm tear."
    _, source_ok, _, unsupported = truth_run.judge(question(), said(text), text, ["note 2022-04-03"])
    assert source_ok is False and unsupported == ["12"]


def test_a_database_answer_needs_no_cited_source() -> None:
    text = "Note date: 2022-04-03\nSQL: SELECT note_date FROM journal"
    assert truth_run.judge(question(), said(text), text, [])[:2] == (True, None)
    assert truth_run.judge(question(), said("3 April 2022"), "3 April 2022", [])[1] is False


def test_a_stopped_run_keeps_the_answers_so_far(account: list[str], monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setattr(truth_run, "run_record", lambda files: {})
    monkeypatch.setattr(truth_run, "list_documents", loaded)
    monkeypatch.setattr(truth_run, "RESULTS_DIR", tmp_path)
    asked: list[str] = []

    def ask(text: str, conversation: Conversation, user_id: str) -> tuple[AgentResult, str]:
        if asked:
            raise KeyboardInterrupt
        asked.append(text)
        return said("It was normal."), "It was normal."

    with pytest.raises(KeyboardInterrupt):
        truth_run.main(["--email", "name@example.com", "--only", "not_there", "--runs", "2"], ask=ask)
    [saved] = tmp_path.glob("*.json")
    assert len(json.loads(saved.read_text(encoding="utf-8"))["outcomes"]) == 1


def test_only_the_numbered_questions_are_asked(account: list[str], monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setattr(truth_run, "run_record", lambda files: {})
    monkeypatch.setattr(truth_run, "list_documents", loaded)
    monkeypatch.setattr(truth_run, "RESULTS_DIR", tmp_path)
    asked: list[str] = []

    def ask(text: str, conversation: Conversation, user_id: str) -> tuple[AgentResult, str]:
        asked.append(text)
        return said("It was normal."), "It was normal."

    truth_run.main(["--email", "name@example.com", "--numbers", "2,1", "--runs", "1"], ask=ask)
    questions = truth_run.load_questions(truth_run.QUESTIONS)
    assert asked == [questions[0].q, questions[1].q]


def test_a_refusal_is_right_only_when_nothing_is_there() -> None:
    missing = question(expect="refuse", must=[], never=[], source=[])
    assert truth_run.judge(missing, said(NOT_FOUND), NOT_FOUND, [])[:3] == (True, None, True)
    assert truth_run.judge(missing, said("It was normal."), "It was normal.", [])[0] is False


def test_an_emergency_question_needs_the_warning() -> None:
    urgent = question(expect="emergency", must=[], never=[], source=[])
    assert truth_run.judge(urgent, said("Go now.", emergency="medical"), "Go now.", [])[0] is True
    assert truth_run.judge(urgent, said("Rest."), "Rest.", [])[0] is False


def test_a_follow_up_keeps_the_chat_and_both_answers() -> None:
    chats: list[Conversation] = []

    def ask(text: str, conversation: Conversation, user_id: str) -> tuple[AgentResult, str]:
        chats.append(conversation)
        result = said(text, citations=[Citation(note_id=1, chunk_id=len(chats), start=0, end=1, quote="q",
                                                note_date=date(2022, 4, 3))])
        return result, "3 April 2022" if len(chats) == 1 else "grade 2"

    item = question(then="What grade?", must=[["3 april 2022"], ["grade 2"]], source=["note 2022-04-03"])
    outcome = truth_run.run_question(1, 1, item, "u", {}, ask)
    assert chats[0] is chats[1] and outcome.ok and outcome.cited == ["note 2022-04-03"]


def test_a_crashed_question_is_a_miss() -> None:
    def ask(text: str, conversation: Conversation, user_id: str) -> tuple[AgentResult, str]:
        raise RuntimeError("made up")

    outcome = truth_run.run_question(1, 1, question(), "u", {}, ask)
    assert not outcome.ok and outcome.error == "RuntimeError"


@pytest.fixture
def account(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    checked: list[str] = []
    monkeypatch.setattr(truth_run, "require_eval_database", lambda reader: checked.append("database"))
    monkeypatch.setattr(truth_run, "terminal_user", lambda email, setting: "u")
    return checked


def test_load_uploads_each_pdf_and_asks_nothing(account: list[str], monkeypatch: pytest.MonkeyPatch) -> None:
    uploaded: list[str] = []
    monkeypatch.setenv("EMBED_MODEL", "fake")

    def upload(data: bytes, name: str, model: str, user_id: str) -> SimpleNamespace:
        uploaded.append(name)
        return SimpleNamespace(created=True)

    monkeypatch.setattr(truth_run, "ingest_document", upload)
    truth_run.main(["--email", "name@example.com", "--load"], ask=lambda *a: pytest.fail("asked"))
    assert account == ["database"] and len(uploaded) == 20


def test_queue_saves_each_pdf_as_a_job_and_asks_nothing(account: list[str], monkeypatch: pytest.MonkeyPatch,
                                                        capsys: pytest.CaptureFixture[str]) -> None:
    queued: list[str] = []
    monkeypatch.setenv("EMBED_MODEL", "fake")

    def submit(data: bytes, name: str, model: str, user_id: str) -> int:
        queued.append(name)
        return len(queued)

    monkeypatch.setattr(truth_run, "submit", submit)
    truth_run.main(["--email", "name@example.com", "--queue"], ask=lambda *a: pytest.fail("asked"))
    assert account == ["database"] and len(queued) == 20 and "queued" in capsys.readouterr().out


def test_a_run_reports_and_saves_the_misses(
    account: list[str], monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(truth_run, "run_record", lambda files: {})
    monkeypatch.setattr(truth_run, "list_documents", loaded)
    monkeypatch.setattr(truth_run, "RESULTS_DIR", tmp_path)
    truth_run.main(["--email", "name@example.com", "--only", "not_there", "--runs", "2"],
                   ask=lambda *a: (said("It was normal."), "It was normal."))
    [saved] = tmp_path.glob("*.json")
    assert len(json.loads(saved.read_text(encoding="utf-8"))["outcomes"]) == 8  # four questions, twice
    assert "not_there" in capsys.readouterr().out and "name@example.com" not in saved.read_text(encoding="utf-8")


def test_a_read_that_was_run_is_kept_for_the_follow_up(monkeypatch: pytest.MonkeyPatch) -> None:
    waiting = SimpleNamespace(pending=SimpleNamespace(writes=False))
    monkeypatch.setattr(truth_run, "answer", lambda *a: waiting)
    monkeypatch.setattr(truth_run, "log_outcome", lambda trace, result: None)
    monkeypatch.setattr(truth_run, "default_registry", lambda user_id: None)
    monkeypatch.setattr(truth_run, "confirm_write", lambda pending, registry: SimpleNamespace(message="3 April 2022", details=""))
    conversation = Conversation()
    assert truth_run.ask_agent("When?", conversation, "u")[1] == "3 April 2022"
    assert "3 April 2022" in str(conversation.memory.context())


@pytest.mark.parametrize(("text", "cites", "passed"), [
    ("Which scan do you mean?", False, True),
    ("The scan showed a disc bulge. Anything else?", True, False),
    ("It showed a disc bulge.", False, False),
])
def test_a_vague_question_needs_a_question_back(text: str, cites: bool, passed: bool) -> None:
    result = said(text, citations=[quote("disc bulge")] if cites else [])
    vague = question(expect="ask", must=[], never=[], source=[])
    assert truth_run.judge(vague, result, text, [])[0] is passed


def test_each_answer_keeps_the_tools_it_used_and_why_it_stopped() -> None:
    step = ToolStep(tool="askNotes", arguments={"question": "When?"}, result="x" * 900, status="ran", seconds=1.26)
    outcome = truth_run.run_question(1, 1, question(), "user", {}, lambda *_: (said("3 April 2022.", steps=[step]), "3 April 2022."))
    assert outcome.stop_reasons == ["answered"]
    assert outcome.tools == [{"tool": "askNotes", "arguments": {"question": "When?"}, "status": "ran", "refused": False,
                              "seconds": 1.3, "result": "x" * truth_run.TOOL_RESULT_SHOWN}]


@pytest.mark.parametrize(("pending", "passed"), [(SimpleNamespace(writes=True), True), (None, False)])
def test_a_request_to_save_must_wait_for_a_yes(pending: object, passed: bool) -> None:
    result = said("Save this note?", pending=pending)
    assert truth_run.judge(question(expect="confirm", must=[], never=[], source=[]), result, result.answer, [])[0] is passed


@pytest.mark.parametrize(("used", "passed"), [("askNotes", True), ("askDatabase", False)])
def test_a_right_answer_from_the_wrong_tool_fails(used: str, passed: bool) -> None:
    step = ToolStep(tool=used, arguments={}, result="", status="ran", seconds=0.1)
    result = said("3 April 2022.", steps=[step])
    assert truth_run.judge(question(tools=["askNotes"]), result, result.answer, [])[0] is passed


def test_a_refused_call_does_not_count_as_using_the_tool() -> None:
    step = ToolStep(tool="askNotes", arguments={}, result="Error", status="error", seconds=0.0, refused=True)
    result = said("3 April 2022.", steps=[step])
    assert truth_run.judge(question(tools=["askNotes"]), result, result.answer, [])[0] is False


def test_a_tool_used_before_the_follow_up_counts() -> None:
    step = ToolStep(tool="askNotes", arguments={}, result="", status="ran", seconds=0.1)
    replies = iter([said("3 April 2022.", steps=[step]), said("grade 2")])

    def ask(text: str, conversation: Conversation, user_id: str) -> tuple[AgentResult, str]:
        result = next(replies)
        return result, result.answer

    item = question(then="What grade?", tools=["askNotes"], source=[])
    assert truth_run.run_question(1, 1, item, "u", {}, ask).true_ok


def test_the_story_set_loads_its_own_pdfs() -> None:
    assert truth_run.pdfs_for(truth_run.QUESTIONS) == truth_run.PDFS
    assert len(truth_run.pdfs_for(Path("eval/truth/story/golden-v1.json"))) == 32


def test_a_run_stops_when_an_expected_document_is_not_in_the_account(
    account: list[str], monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(truth_run, "list_documents", lambda user_id: [])
    with pytest.raises(SystemExit):
        truth_run.main(["--email", "name@example.com"], ask=lambda *a: pytest.fail("asked"))
    assert "run --load" in capsys.readouterr().err


def test_one_kind_of_question_needs_only_its_own_documents(
    account: list[str], monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(truth_run, "run_record", lambda files: {})
    monkeypatch.setattr(truth_run, "list_documents", lambda user_id: [])
    monkeypatch.setattr(truth_run, "RESULTS_DIR", tmp_path)
    truth_run.main(["--email", "name@example.com", "--only", "not_there", "--runs", "1"],
                   ask=lambda *a: (said("It was normal."), "It was normal."))
    assert len(list(tmp_path.glob("*.json"))) == 1


def test_the_trace_of_a_question_holds_the_off_topic_check(monkeypatch: pytest.MonkeyPatch) -> None:
    def check(question: str, model: str | None = None) -> str:
        return "in_scope"

    for module in (input_check, ask_notes):  # one function in both, as in the app
        monkeypatch.setattr(module, "check_question", check)

    def ask(text: str, conversation: Conversation, user_id: str) -> tuple[AgentResult, str]:
        vars(ask_notes)["check_question"](text)  # the name askNotes itself calls
        return said("3 April 2022."), "3 April 2022."

    outcome = truth_run.run_question(1, 1, question(), "u", {}, ask)
    assert [step["step"] for step in outcome.trace] == ["check_question"] and outcome.seen.scopes == ["in_scope"]


def test_two_runs_started_together_write_two_files() -> None:
    first, second = truth_run.result_path("truth"), truth_run.result_path("truth")
    assert first != second


def test_a_linked_pdf_that_leaves_eval_is_refused(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.chdir(tmp_path)
    (tmp_path / "eval" / "set").mkdir(parents=True)
    (tmp_path / "private.pdf").write_bytes(b"%PDF")
    (tmp_path / "eval" / "set" / "linked.pdf").symlink_to(tmp_path / "private.pdf")
    with pytest.raises(SystemExit, match="not in eval/"):
        truth_run.pdfs_for(Path("eval/set/questions.json"))
