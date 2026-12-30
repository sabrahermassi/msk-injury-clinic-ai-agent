"""The agent's tools for one patient's PDFs, read only.

The patient is fixed when the tools are made. No tool takes a patient id, and every read filters by the patient's id, so
another patient's document id finds nothing. No tool writes, and none reads notes, saved facts or the database.
"""

from datetime import date
from functools import partial

from pydantic import BaseModel, ConfigDict, Field

from app.agent.agent import WHICH_ONE, parts_said
from app.agent.tools import (
    CALCULATOR,
    MAX_QUESTION_CHARS,
    AskUserArgs,
    CalculatorArgs,
    Tool,
    ToolRegistry,
    calculate,
    calculator_call,
    keep_citations,
    never_run,
    parts_named,
    report_found,
    shown_sum,
)
from app.ask_notes.answer import NOT_FOUND, REFUSAL, AskResult, ask
from app.ask_notes.best_search import RERANK_CUTOFF, best_search
from app.ask_notes.exact_path import with_exact_filters
from app.ask_notes.input_check import ADVICE, ADVICE_IN_ANSWER
from app.ask_notes.ingest_document import list_documents
from app.ask_notes.retrieve import DocumentFilters, RetrievedChunk
from app.core.db import connect
from app.core.env import require_env

FOUND = 5  # passages a search returns
MAX_PAGE_CHARS = 6000  # a page is shorter than this; the cut only guards the model's prompt
NOTHING = "No documents found."
NOT_IN_DOCUMENTS = "I could not find that in this patient's documents."
# the journal's fixed replies, said to clinic staff instead
REWORDED = {
    NOT_FOUND: NOT_IN_DOCUMENTS,
    REFUSAL: "I couldn't find a reliable answer in this patient's documents.",
    ADVICE: ("I can't give medical advice or say whether a result is good or bad. I can tell you what the patient's "
             "documents say, for example the value itself: try asking for that."),
    ADVICE_IN_ANSWER: ("I couldn't answer that without giving medical advice, so I stopped. I can tell you what the "
                       "patient's documents say: try asking for that."),
    WHICH_ONE: "Which one do you mean? Name the document, scan or visit in your question.",
}


class Answered(str):
    """askDocuments' text with the checked answer of that very call. The reply is taken from these, never from the model's text.

    It reaches a step only when the call finished in time: a late call's answer can't pass for another's.
    """

    result: AskResult

    def __new__(cls, result: AskResult) -> "Answered":
        text = super().__new__(cls, result.answer)
        text.result = result
        return text


class SearchArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")

    query: str = Field(min_length=1, max_length=MAX_QUESTION_CHARS, description="What to look for")
    document_id: int | None = Field(default=None, ge=1, description="Only this PDF, by its id from listDocuments or searchDocuments")
    date_from: date | None = Field(default=None, description="Only PDFs dated on or after this day, YYYY-MM-DD")
    date_to: date | None = Field(default=None, description="Only PDFs dated on or before this day, YYYY-MM-DD")

    def filters(self) -> DocumentFilters | None:
        if self.document_id is None and self.date_from is None and self.date_to is None:
            return None
        return DocumentFilters(document_id=self.document_id, doc_date_from=self.date_from, doc_date_to=self.date_to)


class AskArgs(BaseModel):
    # no document or date to pick: a PDF the model picked wrongly read as "not found"
    model_config = ConfigDict(extra="ignore")

    question: str = Field(min_length=1, max_length=MAX_QUESTION_CHARS, description="The question, whole and in plain words")


class ListArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")


class PageArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")

    document_id: int = Field(ge=1, description="The PDF's id")
    page: int = Field(ge=1, description="The page number")


def document_list(owner_id: str) -> str:
    """One line per PDF, oldest first, the undated ones last."""
    documents = sorted(list_documents(owner_id), key=lambda d: (d.doc_date is None, d.doc_date or date.min, d.title))
    lines = [f"- document {d.id}: {d.title}, dated {d.doc_date or 'unknown'}, {d.doc_type or 'type unknown'}, "
             f"{d.page_count} page{'s' if d.page_count != 1 else ''}" for d in documents]
    return "\n".join(lines) or NOTHING


def passage(chunk: RetrievedChunk) -> str:
    return f"[document {chunk.document_id}, {chunk.title}, page {chunk.page}]\n{chunk.text}"


def search_documents(args: SearchArgs, owner_id: str) -> str:
    model, asked = require_env("EMBED_MODEL"), args.filters()
    filters = with_exact_filters(args.query, asked, owner_id, model)
    found = best_search(args.query, model, filters, FOUND, owner_id)
    # as in askDocuments: after a named doctor or date narrowed the search, the right section often scores just under the cutoff
    chunks = found if filters is not asked else [chunk for chunk in found if chunk.score >= RERANK_CUTOFF]
    report_found(chunks)
    return "\n\n".join(passage(chunk) for chunk in chunks) or NOTHING


def read_page(args: PageArgs, owner_id: str) -> str:
    with connect(with_vectors=False, read_limits=True) as conn:
        rows = conn.execute(
            "SELECT c.section_title, c.text FROM chunks c JOIN documents d ON d.id = c.document_id"
            " WHERE d.user_id = %s AND d.id = %s AND c.page = %s AND c.embed_model = %s ORDER BY c.position",
            (owner_id, args.document_id, args.page, require_env("EMBED_MODEL")),
        ).fetchall()
    text = "\n".join(f"{title}\n{body}" if title else str(body) for title, body in rows)
    return text[:MAX_PAGE_CHARS] or "No text on that page."


def ask_documents(args: AskArgs, owner_id: str) -> Answered:
    """The same ask() as the journal: search, answer, check every quote."""
    # the parts the question names count also when no PDF is saved under them: a knee report must not answer for a shoulder
    known = [document.body_part for document in list_documents(owner_id) if document.body_part]
    body_parts = parts_named(args.question, [*known, *parts_said(args.question)])
    result = ask(args.question, require_env("EMBED_MODEL"), user_id=owner_id, on_found=report_found,
                 body_parts=body_parts, hand_over=True, second_look=True,
                 keep_good_quotes=True)
    if result.calc is not None:  # a sum the passages don't state: code works it out, so the model never writes the number
        call = calculator_call(result.calc)
        result = result.model_copy(update={"answer": shown_sum(call, calculate(CalculatorArgs.model_validate(call)))})
    result = result.model_copy(update={"answer": REWORDED.get(result.answer, result.answer)})
    keep_citations(result.citations)
    return Answered(result)


def registry(owner_id: str) -> ToolRegistry:
    """One patient's tools for one run."""
    tools = ToolRegistry(owner_id)
    tools.register(CALCULATOR)
    tools.register(Tool(
        name="listDocuments", description="The patient's PDFs: id, title, date, type and pages.", args_model=ListArgs,
        run=lambda _: document_list(owner_id), untrusted=True,
    ))
    tools.register(Tool(
        name="searchDocuments",
        description="Find passages in the patient's PDFs, to see which document and page a question is about.",
        args_model=SearchArgs, run=partial(search_documents, owner_id=owner_id), untrusted=True,
    ))
    tools.register(Tool(
        name="readPage", description="The text of one page of one of the patient's PDFs.", args_model=PageArgs,
        run=partial(read_page, owner_id=owner_id), untrusted=True,
    ))
    tools.register(Tool(
        name="askDocuments",
        description="Answer a question about the patient from their PDFs, with checked quotes. Its answer is shown as it is.",
        args_model=AskArgs, run=partial(ask_documents, owner_id=owner_id), untrusted=True,
    ))
    tools.register(Tool(
        name="askUser",
        description="Ask the staff member one short question when you can't tell what they mean and no tool can find it.",
        args_model=AskUserArgs, run=never_run,
    ))
    return tools
