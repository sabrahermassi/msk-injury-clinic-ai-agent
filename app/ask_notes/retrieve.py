"""Find the chunks closest in meaning to a question, with the same field filters as Project 1."""

import re
from collections import Counter
from datetime import date
from typing import Any

from pydantic import BaseModel, Field, model_validator

from app.core.db import connect
from app.core.embed import embed_query
from app.core.search_filters import SearchFilters
from app.core.step_log import logged


class DocumentFilters(SearchFilters):
    """The filters of a note search, plus the exact-path filters that narrow PDF chunks only: a note has no doctor, and a note's
    date is not filtered by a date the question names. SearchFilters and the API's filter body stay as they are."""

    doctor: str | None = Field(default=None, max_length=100)
    doc_date_from: date | None = None
    doc_date_to: date | None = None
    document_id: int | None = None  # one PDF only: notes are left out


class RetrievedChunk(BaseModel):
    """A chunk of a note (note_id, with offsets) or of a PDF (document_id, with page and section): exactly one of the two."""

    chunk_id: int
    note_id: int | None = None
    document_id: int | None = None
    position: int
    start: int | None = None  # where the chunk sits in the note's text, for highlighting the citation; None for a PDF chunk
    end: int | None = None
    text: str
    score: float  # cosine similarity: 1 = same meaning, 0 = unrelated
    body_part: str | None
    severity: int | None
    note_date: date | None  # the note's date, or the document's doc_date for a PDF chunk
    page: int | None = None  # PDF chunks only
    section_title: str | None = None
    title: str | None = None  # the document's title (the name it was uploaded with)
    doctor: str | None = None  # the doctor saved with the document
    before: str | None = None  # the text of the chunk before, when that one ends the page before (with_page_before)
    before_section: str | None = None

    @model_validator(mode="after")
    def one_owner(self) -> "RetrievedChunk":
        if (self.note_id is None) == (self.document_id is None):
            raise ValueError("a chunk belongs to a note or to a document: exactly one of note_id and document_id")
        return self

    @property
    def own_part(self) -> str | None:
        """The saved body part, if it can speak for this passage. A PDF's list is every part it mentions, only for finding it."""
        return None if self.is_part_list else self.body_part

    @property
    def is_part_list(self) -> bool:
        """A PDF saved under several parts. A note's value is the user's own, commas and all."""
        return self.document_id is not None and "," in (self.body_part or "")

    @property
    def sided_parts(self) -> list[str]:
        """The saved parts that can prove a side. In a list: each with a side the list gives that part no other of."""
        listed = [part.strip() for part in (self.body_part or "").split(",") if part.strip()]
        if not self.is_part_list or len(listed) < 2:
            return [self.body_part] if self.body_part and not self.is_part_list else listed
        sided = [(part, part.lower().split(" ", 1)) for part in listed if part.lower().startswith(("left ", "right "))]
        counts = Counter(words[1] for _, words in sided)
        return [part for part, words in sided if counts[words[1]] == 1]


def like_pattern(text: str) -> str:
    """'knee' -> '%knee%', with % and _ escaped so they match themselves, not anything."""
    escaped = text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


def doctor_pattern(last_name: str) -> str:
    """'Hall' -> a whole-word, any-case regex: it finds 'Dr. Nora Hall' but not 'Dr. Ines Marshall'."""
    return rf"\m{re.escape(last_name)}\M"


# MATERIALIZED makes Postgres filter first, then rank every eligible chunk. Without it the HNSW index looks at only ~40 nearest
# chunks and filters afterwards, which can leave fewer than top_k. PDFs are off unless %(documents)s, and never pass min_severity.
SQL = """
WITH eligible AS MATERIALIZED (
    SELECT c.id, c.note_id, NULL::bigint AS document_id, c.position, c.start_offset, c.end_offset, c.text, c.embedding,
           n.body_part, n.severity, n.note_date, NULL::int AS page, NULL::text AS section_title, NULL::text AS title,
           NULL::text AS doctor
    FROM chunks c
    JOIN notes n ON n.id = c.note_id
    WHERE n.user_id = %(user_id)s
      AND c.embed_model = %(embed_model)s
      AND (%(body_part)s::text IS NULL OR n.body_part ILIKE %(body_part)s)
      AND (%(min_severity)s::int IS NULL OR n.severity >= %(min_severity)s)
      AND (%(date_from)s::date IS NULL OR n.note_date >= %(date_from)s)
      AND (%(date_to)s::date IS NULL OR n.note_date <= %(date_to)s)
      AND %(document_id)s::bigint IS NULL
    UNION ALL
    SELECT c.id, NULL::bigint, c.document_id, c.position, NULL::int, NULL::int, c.text, c.embedding,
           d.body_part, NULL::int, d.doc_date, c.page, c.section_title, d.original_name, d.doctor
    FROM chunks c
    JOIN documents d ON d.id = c.document_id
    WHERE %(documents)s
      AND d.user_id = %(user_id)s
      AND c.embed_model = %(embed_model)s
      AND (%(body_part)s::text IS NULL OR d.body_part ILIKE %(body_part)s)
      AND %(min_severity)s::int IS NULL
      AND (%(date_from)s::date IS NULL OR d.doc_date >= %(date_from)s)
      AND (%(date_to)s::date IS NULL OR d.doc_date <= %(date_to)s)
      AND (%(doctor)s::text IS NULL OR d.doctor ~* %(doctor)s)
      AND (%(doc_date_from)s::date IS NULL OR d.doc_date >= %(doc_date_from)s)
      AND (%(doc_date_to)s::date IS NULL OR d.doc_date <= %(doc_date_to)s)
      AND (%(document_id)s::bigint IS NULL OR d.id = %(document_id)s)
)
SELECT id, note_id, document_id, position, start_offset, end_offset, text,
       1 - (embedding <=> %(question)s::vector) AS score,
       body_part, severity, note_date, page, section_title, title, doctor
FROM eligible
ORDER BY embedding <=> %(question)s::vector
LIMIT %(top_k)s
"""


def filter_params(filters: SearchFilters | None, user_id: str, embed_model: str, documents: bool) -> dict[str, object]:
    """The query parameters both searches share: the note filters, and the exact-path filters that only PDF chunks see."""
    filters = filters or SearchFilters()
    exact = filters if isinstance(filters, DocumentFilters) else DocumentFilters.model_validate(filters.model_dump())
    return {
        "user_id": user_id,
        "embed_model": embed_model,
        "documents": documents,
        "body_part": like_pattern(filters.body_part) if filters.body_part else None,
        "min_severity": filters.min_severity,
        "date_from": filters.date_from,
        "date_to": filters.date_to,
        "doctor": doctor_pattern(exact.doctor) if exact.doctor else None,
        "doc_date_from": exact.doc_date_from,
        "doc_date_to": exact.doc_date_to,
        "document_id": exact.document_id,
    }


@logged
def retrieve(
    question: str,
    embed_model: str,
    filters: SearchFilters | None = None,
    top_k: int = 5,
    *,
    user_id: str,
    documents: bool = False,
) -> list[RetrievedChunk]:
    """Question in, the top_k closest chunks out, best first. Filters are applied inside the same SQL query.

    Notes only, unless `documents` is true: then the user's PDF chunks are searched with them."""
    if top_k < 1:
        raise ValueError(f"top_k must be 1 or more, got {top_k}")
    question_vector = embed_query(question, embed_model)
    params = {**filter_params(filters, user_id, embed_model, documents), "question": str(question_vector), "top_k": top_k}
    with connect(read_limits=True) as conn:  # a locked or slow table fails in seconds, never hangs
        rows = conn.execute(SQL, params).fetchall()
    return [
        RetrievedChunk(
            chunk_id=row[0], note_id=row[1], document_id=row[2], position=row[3], start=row[4], end=row[5], text=row[6],
            score=float(row[7]), body_part=row[8], severity=row[9], note_date=row[10],
            page=row[11], section_title=row[12], title=row[13], doctor=row[14],
        )
        for row in rows
    ]


# A short PDF is cut into pieces of one heading each (50 to 150 characters in the made-up ones), so search can find its title
# and miss the finding two pieces down. 1500 keeps five such PDFs well inside the model's context.
SHORT_DOCUMENT_CHARS = 1500
SHORT_DOCUMENTS_SQL = """
SELECT c.id, c.document_id, c.position, c.text, d.body_part, d.doc_date, c.page, c.section_title, d.original_name, d.doctor
FROM chunks c
JOIN documents d ON d.id = c.document_id
WHERE d.user_id = %(user_id)s
  AND c.embed_model = %(embed_model)s
  AND d.id = ANY(%(ids)s)
  AND (SELECT sum(length(x.text)) FROM chunks x WHERE x.document_id = d.id AND x.embed_model = %(embed_model)s) <= %(chars)s
ORDER BY c.document_id, c.position
"""


@logged
def with_whole_short_documents(chunks: list[RetrievedChunk], embed_model: str, user_id: str) -> list[RetrievedChunk]:
    """The chunks, then the rest of each short PDF among them. Added at the end: in reading order, title pieces pushed
    the right passage out of the first 5 and the PDF golden run's recall fell from 0.92 to 0.83."""
    ids = sorted({chunk.document_id for chunk in chunks if chunk.document_id is not None})
    if not ids:
        return chunks
    params = {"user_id": user_id, "embed_model": embed_model, "ids": ids, "chars": SHORT_DOCUMENT_CHARS}
    with connect(read_limits=True) as conn:
        rows = conn.execute(SHORT_DOCUMENTS_SQL, params).fetchall()
    whole: dict[int, list[tuple[Any, ...]]] = {}
    for row in rows:
        whole.setdefault(row[1], []).append(row)
    given = {hit.chunk_id for hit in chunks}
    best: dict[int, RetrievedChunk] = {}
    for hit in chunks:
        if hit.document_id in whole:
            best.setdefault(hit.document_id, hit)
    return chunks + [
        RetrievedChunk(
            chunk_id=row[0], document_id=row[1], position=row[2], text=row[3], score=hit.score, body_part=row[4],
            severity=None, note_date=row[5], page=row[6], section_title=row[7], title=row[8], doctor=row[9],
        )
        for document_id, hit in best.items()
        for row in whole[document_id]
        # details edited since the search: the new ones may not pass its filters
        if row[0] not in given and (row[4], row[5], row[9]) == (hit.body_part, hit.note_date, hit.doctor)
    ]


PAGE_BEFORE_SQL = """
SELECT c.id, p.text, p.section_title
FROM chunks c
JOIN documents d ON d.id = c.document_id
JOIN chunks p ON p.document_id = c.document_id AND p.embed_model = c.embed_model
    AND p.position = c.position - 1 AND p.page = c.page - 1
WHERE d.user_id = %(user_id)s AND c.id = ANY(%(ids)s)
"""


@logged
def with_page_before(chunks: list[RetrievedChunk], user_id: str) -> list[RetrievedChunk]:
    """The same chunks. A PDF chunk that is first on its page also gets the text of the chunk before it, to be read with it:
    a chunk never crosses a page, so a sentence or a diary entry can start on the page before."""
    ids = [chunk.chunk_id for chunk in chunks if chunk.document_id is not None and (chunk.page or 1) > 1]
    if not ids:
        return chunks
    with connect(read_limits=True) as conn:
        rows = conn.execute(PAGE_BEFORE_SQL, {"user_id": user_id, "ids": ids}).fetchall()
    found = {row[0]: {"before": row[1], "before_section": row[2]} for row in rows}
    return [chunk.model_copy(update=found[chunk.chunk_id]) if chunk.chunk_id in found else chunk for chunk in chunks]
