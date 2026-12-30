"""Answer a question from the notes, with quotes that plain code checks word for word."""

import logging
import re
import time
from collections.abc import Callable, Sequence
from datetime import date
from typing import Any

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    SerializerFunctionWrapHandler,
    ValidationError,
    field_validator,
    model_serializer,
    model_validator,
)

from app.ask_notes.agrees import contradicts_side, other_side_only, unsupported
from app.ask_notes.best_search import CANDIDATES, RERANK_CUTOFF, best_search
from app.ask_notes.exact_path import dates_named, with_exact_filters
from app.ask_notes.pdf_fields import dates_in
from app.ask_notes.input_check import (
    ADVICE_IN_ANSWER,
    NO_ADVICE,
    Scope,
    Verdict,
    asking_about_a_patient,
    check_question,
    gives_advice,
    logged_scope,
    medical_warning_shown,
    scope_message,
    without_help_lines,
)
from app.ask_notes.retrieve import RetrievedChunk, retrieve, with_page_before, with_whole_short_documents
from app.core import query_log
from app.ask_notes.stream_answer import AnswerField, AnswerStream
from app.ask_notes.sums import ASKS_FOR_SUM, Calc, pick_values
from app.core.links import passed_on_links
from app.core import llm, tracing
from app.core.llm import chat, chat_stream
from app.core.search_filters import SearchFilters
from app.core.step_log import logged
from app.semantic_search.extraction.check import all_parts

logger = logging.getLogger(__name__)

REFUSAL = "I couldn't find a reliable answer in your notes."
NOT_FOUND = "I could not find that in your notes."
SECOND_LOOK_WITHIN = 12.0  # seconds: the second look takes about as long, and the agent's tool gets 30

# Cosine similarity for "the notes clearly talk about this", chosen with app/ask_notes/evaluation/not_found.py.
# It only overrules an "out of scope" label; the agent's searchNotes also lists only the notes above it.
MIN_SCORE = 0.65

SYSTEM = """You answer questions about the user's own injury notes.
Use ONLY the numbered note passages you are given. Never use outside knowledge. Never guess.
Read every passage before you decide. If one of them states the answer, even in a table row, a list or a short sentence, answer from it.
Only if none of them does, return exactly: {"found": false, "answer": "", "quotes": []}
Otherwise return JSON: {"found": true, "quotes": [{"chunkId": 1, "text": "..."}], "answer": "..."}
- quotes: FIRST, copy the exact sentences that answer the question, word for word, with the passage number as chunkId.
- answer: THEN answer in one full sentence that says the same thing as the quotes. Never just "yes" or "no".
Answer what was asked: asked when, give the date; asked what helped, say what made it better, not what caused it.
Speak to the person as "you" and "your". Never write "the user" or "their".
If a quote says something did NOT happen, the answer must say it did not happen.
Every quote must appear exactly in its passage.
Each passage starts with its date. Passages can disagree: for how something is now, the newest date wins.
Every fact in the answer must come from a passage you quote: quote each passage you use.
A passage from a diary or log is split into <entry date="..."> blocks. A line belongs only to the block it is in: that date, not
the document's date, is when it happened."""


# Clinic rules. The fact list: the small model often gave half of a two-part answer.
# No "asked what helped" example: it answered that instead of the question asked.
PATIENT_SYSTEM = SYSTEM.replace(
    "Answer what was asked: asked when, give the date; asked what helped, say what made it better, not what caused it.",
    "Answer what was asked.",
).replace(
    'Otherwise return JSON: {"found": true, "quotes"',
    "Otherwise, before you write the answer, extract each fact that directly answers the question, one entry per fact, "
    "with the passage number and the exact sentence that supports it. Leave out facts that only give background. "
    "The answer must contain every extracted fact.\n"
    'Return JSON: {"found": true, "facts": [{"fact": "...", "chunkId": 1, "text": "..."}], "quotes"',
).replace(
    "You answer questions about the user's own injury notes.",
    "You answer clinic staff's questions about one patient, from that patient's documents.",
).replace(
    'Speak to the person as "you" and "your". Never write "the user" or "their".',
    'The reader is clinic staff, not the patient. Call the patient "the patient". Never write "you" or "your".',
)


class Quote(BaseModel):
    """One quote the model says it used. chunkId is the passage number in the prompt (1, 2, 3...)."""

    model_config = ConfigDict(populate_by_name=True)

    chunk_id: int = Field(alias="chunkId")
    text: str = Field(min_length=5)

    @field_validator("chunk_id", mode="before")
    @classmethod
    def a_title_is_not_a_number(cls, value: Any) -> Any:
        """The small model often writes a title where the passage number belongs ("3. Diagnosis", the file name of a PDF).
        That becomes 0, "no passage", which place_quotes tries to fix from the quote's own words. A number is kept as it is."""
        if isinstance(value, int) and not isinstance(value, bool):
            return value
        if isinstance(value, str) and value.strip().isdigit():
            return int(value)
        return 0


class ModelAnswer(BaseModel):
    """The shape the model must return. Pydantic rejects anything else."""

    found: bool = True  # False = the model says the passages don't answer the question
    answer: str = ""
    quotes: list[Quote] = []

    @model_validator(mode="after")
    def found_needs_answer_and_quotes(self) -> "ModelAnswer":
        if self.found and (not self.answer.strip() or not self.quotes):
            raise ValueError("when found is true, give an answer and at least one quote")
        return self


NOTE_ONLY = ("note_id", "start", "end", "note_date")
PDF_ONLY = ("document_id", "page", "section_title", "title", "doc_date")


class Citation(BaseModel):
    """A checked quote, with where it comes from, so the UI can show and highlight it.

    Two kinds, as in api-reference.md: a note citation (note_id, start, end, note_date) and a PDF citation (document_id, page,
    section_title, title, doc_date, no offsets: a PDF has no saved text to point into). A citation has note_id or document_id,
    never both, and it is written out with the keys of its own kind only, so a note citation looks as it always did."""

    note_id: int | None = None
    document_id: int | None = None
    chunk_id: int
    start: int | None = None  # where the quote is in the note's text (the whole chunk if it can't be pinned down)
    end: int | None = None
    quote: str
    note_date: date | None = None  # the note's date, so "When was that?" can be answered from memory
    page: int | None = None
    section_title: str | None = None
    title: str | None = None
    doc_date: date | None = None

    @model_validator(mode="after")
    def one_kind(self) -> "Citation":
        if (self.note_id is None) == (self.document_id is None):
            raise ValueError("a citation names a note or a document: exactly one of note_id and document_id")
        if self.note_id is not None and (self.start is None or self.end is None):
            raise ValueError("a note citation needs start and end")
        if self.document_id is not None and (self.page is None or self.start is not None or self.end is not None):
            raise ValueError("a PDF citation needs a page and has no start or end")
        return self

    @model_serializer(mode="wrap")
    def only_its_own_keys(self, handler: SerializerFunctionWrapHandler) -> dict[str, Any]:
        data: dict[str, Any] = handler(self)
        for key in PDF_ONLY if self.note_id is not None else NOTE_ONLY:
            data.pop(key, None)
        return data


class AskResult(BaseModel):
    answer: str
    citations: list[Citation]
    refused: bool  # True when no checked answer could be given
    scope: Scope = "in_scope"  # out_of_scope (advice too) and urgent questions are never searched
    calc: Calc | None = Field(default=None, exclude=True)  # a sum for the agent to work out: then there is no answer yet
    sentence: str = Field(default="", exclude=True)  # with calc: the model's sentence, each unproven number blanked


def normalize(text: str) -> str:
    """Collapse runs of spaces and line breaks into one space, so line breaks don't break a match."""
    return " ".join(text.split())


# The model starts a quote with a note's date line, sometimes another note's ("May 21" over May 29's words)
DATE_LINE = re.compile(r"\s*(?:[A-Z][a-z]+ \d{1,2},? \d{4}|\d{4}-\d{2}-\d{2}|\d{1,2}/\d{1,2}/\d{4})[ \t]*\n")


def without_date_line(quote: Quote, chunks: list[RetrievedChunk]) -> Quote:
    """The quote without its leading date line, only when the whole of it is in no passage."""
    found = DATE_LINE.match(quote.text)
    if found is None or any(normalize(quote.text) in normalize(chunk.text) for chunk in chunks):
        return quote
    rest = quote.text[found.end():].strip()
    return quote.model_copy(update={"text": rest}) if rest else quote


def without_label(quote: Quote, chunks: list[RetrievedChunk]) -> Quote:
    """The quote without a passage's "(document ..., page 1)" header, which the model copies in front of its words."""
    for chunk in chunks:
        head = r"\s+".join(map(re.escape, f"({passage_label(chunk)})".split()))
        found = re.search(head, quote.text)
        rest = quote.text[found.end():].strip() if found else ""
        if len(rest) >= 5:  # cut from the original text, so the words still match the note line for line
            return quote.model_copy(update={"text": rest})
    return quote


SENTENCE_END = re.compile(r"[.!?][\"')\]]*(?=\s|$)")
CARRIED_CHARS = 300


def carried_words(chunk: RetrievedChunk) -> str:
    """The start of the passage's first sentence, when it is on the page before: "Pain was 4 out of" / "10 at rest".
    Only when the page before stops mid-sentence and the passage goes on in small letters or a number."""
    if not chunk.before or not (chunk.text[:1].islower() or chunk.text[:1].isdigit()):
        return ""
    last = chunk.before.rstrip().rsplit("\n", 1)[-1]
    ends = [found.end() for found in SENTENCE_END.finditer(last)]
    rest = last[ends[-1]:].strip() if ends else last.strip()
    return rest if len(rest) <= CARRIED_CHARS else rest[-CARRIED_CHARS:].partition(" ")[2]


def without_carried_words(quote: Quote, chunks: list[RetrievedChunk]) -> Quote:
    """The quote of a whole sentence that starts on the page before, cut to the words on the passage's own page."""
    for chunk in chunks:
        if words := carried_words(chunk).split():
            found = re.match(r"\s*" + r"\s+".join(map(re.escape, words)), quote.text)
            rest = quote.text[found.end():].strip() if found else ""
            if len(rest) >= 5 and normalize(rest) in normalize(chunk.text):
                return quote.model_copy(update={"text": rest})
    return quote


ENTRY_TAG = re.compile(r"</?entry\b[^>\n]*>")


def without_entry_tags(quote: Quote) -> Quote:
    """The quote without the entry markers of the prompt, which the model can copy along with a line."""
    rest = ENTRY_TAG.sub("", quote.text).strip()
    return quote.model_copy(update={"text": rest}) if rest != quote.text and len(rest) >= 5 else quote


def split_across_passages(quote: Quote, chunks: list[RetrievedChunk]) -> list[Quote]:
    """A quote the model joined from several lines, as one quote per line. Only when every line of it is word for word
    in exactly one passage: otherwise it stays whole and is rejected."""
    if any(normalize(quote.text) in normalize(chunk.text) for chunk in chunks):
        return [quote]
    split: list[Quote] = []
    for line in filter(str.strip, quote.text.splitlines()):
        text = normalize(line)
        holders = [number for number, chunk in enumerate(chunks, start=1) if text in normalize(chunk.text)]
        if len(text) < 5 or len(holders) != 1:
            return [quote]
        split.append(Quote(chunkId=holders[0], text=line.strip()))
    return split if len(split) > 1 else [quote]


# The model adds a full stop or drops a comma and nothing else. A mark before a digit stays: ".5" is not "5".
LOOSE_MARKS = re.compile(r'[.,;:](?!\d)|[()\[\]"\u201c\u201d]')


# Dropping one of these would change what is said: "Pain: no, swelling: yes" is not "no swelling"
ANSWER_WORDS = r"\b(?:no|not|none|yes|absent|present|negative|positive)"
KEPT_MARKS = re.compile(rf"(?:[.;:]|{ANSWER_WORDS},)$", re.IGNORECASE)
# Adding one after these changes it too: "No swelling present" is not "No, swelling present"
ANSWER_MARKS = re.compile(rf"{ANSWER_WORDS}[.;:,]$", re.IGNORECASE)
# "Tenderness: no (swelling present)": the bracket is all that keeps "no" off the swelling
FENCED = re.compile(rf'{ANSWER_WORDS}[^\w]*?[()\[\]"\u201c\u201d]', re.IGNORECASE)
WRAPPERS = re.compile(r'[()\[\]"\u201c\u201d\s]')


def gaps(text: str, words: list[tuple[str, int, int]]) -> list[str]:
    """Each word but the last up to the next one, with a mark that stands alone and the next word's opening bracket."""
    return [text[start:following] + text[following:end].partition(word[:1])[0]
            for (_, start, _), (word, following, end) in zip(words, words[1:])]


def changes_a_break(said: list[str], kept: list[str]) -> bool:
    """True when the quote leaves out a mark that ends a statement or an answer in the passage, or adds one after yes or no."""
    for ours, theirs in zip(said, kept):
        if FENCED.search(theirs) and not FENCED.search(ours):
            return True
        ours, theirs = WRAPPERS.sub("", ours), WRAPPERS.sub("", theirs)
        if KEPT_MARKS.search(theirs) and not ours.endswith(theirs[-1]):
            return True
        if ANSWER_MARKS.search(ours) and not ANSWER_MARKS.search(theirs):
            return True
    return False


def plain_words(text: str) -> list[tuple[str, int, int]]:
    """Each word without the loose marks, with where it sits in the text."""
    words = ((LOOSE_MARKS.sub("", found[0]), found.start(), found.end()) for found in re.finditer(r"\S+", text))
    return [word for word in words if word[0]]


def own_words(quoted: str, passage: str) -> str | None:
    """The passage's own text for a quote that differs from it only in loose marks, so the strict check still applies."""
    said = plain_words(quoted)
    wanted = [word for word, _, _ in said]
    words = plain_words(passage)
    for first in range(len(words) - len(wanted) + 1):
        found = words[first:first + len(wanted)]
        if wanted and [word for word, _, _ in found] == wanted:
            if not changes_a_break(gaps(quoted, said), gaps(passage, found)):
                return passage[found[0][1]:found[-1][2]]
    return None


def with_own_words(quote: Quote, chunks: list[RetrievedChunk]) -> Quote:
    """A quote that is word for word nowhere, as the text of the one passage it matches but for punctuation. The passage it
    points to wins; two others with the same words leave it as it is, to be rejected."""
    if any(normalize(quote.text) in normalize(chunk.text) for chunk in chunks):
        return quote
    found = {n: text for n, chunk in enumerate(chunks, start=1) if (text := own_words(quote.text, chunk.text))}
    number = quote.chunk_id if quote.chunk_id in found else next(iter(found)) if len(found) == 1 else None
    return quote if number is None else quote.model_copy(update={"chunk_id": number, "text": found[number]})


def place_quotes(
    quotes: list[Quote], chunks: list[RetrievedChunk], fix_wrong_number: bool = False, one_each: bool = False
) -> list[Quote]:
    """A quote that points to no passage (a title in place of the number, or a number that is out of range) is moved to the
    one passage that holds its words. With fix_wrong_number, so is a quote whose number points to a passage that does not
    hold its words (the small model often writes 1 for every quote), a copied passage header is removed, and a quote joined from
    several passages is split, and one that differs only in punctuation takes the passage's own words (neither with one_each, for
    a caller that pairs each result with its pick): Ask turns this on. The
    doctor summary highlights do not: there a quote from another note than the one named must be dropped. Two passages with the same words, or none,
    leave it as it is: find_bad_quotes then rejects it. Nothing here accepts a quote that is not word for word in a passage:
    the check after it is unchanged."""
    placed = []
    quotes = [without_date_line(without_entry_tags(quote), chunks) for quote in quotes]
    if fix_wrong_number:
        quotes = [without_carried_words(without_label(quote, chunks), chunks) for quote in quotes]
        if not one_each:
            quotes = [part for quote in quotes for part in split_across_passages(quote, chunks)]
            quotes = [with_own_words(quote, chunks) for quote in quotes]
    for quote in quotes:
        text = normalize(quote.text)
        pointed = chunks[quote.chunk_id - 1].text if 1 <= quote.chunk_id <= len(chunks) else None
        if text and (pointed is None or (fix_wrong_number and text not in normalize(pointed))):
            holders = [number for number, chunk in enumerate(chunks, start=1) if text in normalize(chunk.text)]
            if len(holders) == 1:
                quote = quote.model_copy(update={"chunk_id": holders[0]})
        placed.append(quote)
    return placed


# Core function: the check that makes answers trustworthy. Plain code, no AI.
@logged
def find_bad_quotes(quotes: list[Quote], chunks: list[RetrievedChunk]) -> list[Quote]:
    """Quotes that are NOT word for word in the passage they point to (or point to no passage)."""
    bad = []
    for quote in quotes:
        text = normalize(quote.text)
        if len(text) < 5:
            bad.append(quote)  # empty or almost empty after removing spaces: quotes nothing
        elif not 1 <= quote.chunk_id <= len(chunks):
            bad.append(quote)  # points to a passage that doesn't exist
        elif text not in normalize(chunks[quote.chunk_id - 1].text):
            bad.append(quote)  # the words are not in that passage
    return bad


SMALL_TEXT = """
a an the and or but so if then than that this these those there here it its it's is are was were be been being
am do does did done have has had having will would can could should may might must shall not no nor yes
i i'm i've i'd me my mine you you're your yours we our us he she they them their his her him
to of in on at by for with from about into over under up down out off as also too very just only still
again more most less much many some any all both each every few one ones what which who whom whose when
where why how while because after before during since until note notes journal wrote write written said
say says according mention mentioned mentions passage passages quote quotes answer
"""
SMALL_WORDS = frozenset(SMALL_TEXT.split())
WORD = re.compile(r"[a-z0-9]+(?:'[a-z]+)?")
SUFFIXES = ("ing", "ed", "es", "s", "ly")


def stem(word: str) -> str:
    """A rough stem, enough to match "walked" and "walking", "knees" and "knee": not a dictionary."""
    for suffix in SUFFIXES:
        if word.endswith(suffix) and len(word) - len(suffix) >= 3:
            word = word[: -len(suffix)]
            break
    return word[:5]


def content_stems(text: str) -> set[str]:
    return {stem(w) for w in WORD.findall(text.lower().replace("\u2019", "'")) if w not in SMALL_WORDS}


def dated(day: date | None) -> str:
    """'2026-10-19 (October 19, 2026)': both forms, so an answer may say either."""
    return f"{day.isoformat()} ({day:%B} {day.day}, {day.year})" if day else "unknown"


def saved_part(body_part: str | None, text: str) -> str | None:
    return None if body_part and contradicts_side(body_part, text) else body_part


def without_side(part: str) -> str:
    return re.sub(r"^(?:left|right) ", "", part.lower())


def proving_parts(chunk: RetrievedChunk) -> list[str]:
    """The saved parts that can prove a side for this passage. From a PDF's list, only a part the passage names, unless it
    names none: a passage about the elbow takes no side from the knee."""
    if not chunk.is_part_list:
        return chunk.sided_parts
    named = {without_side(part) for part in all_parts(f"{chunk.section_title or ''} {chunk.text}")}
    return [part for part in chunk.sided_parts if not named or without_side(part) in named]


def proof(quotes: list[Quote], chunks: list[RetrievedChunk]) -> str:
    """What the answer's facts must come from: the quoted passages, each with its date, title, section and saved doctor.
    The saved body part counts too: a passage about "left hip" often says only "the pain". Not when the passage
    names the other side: one PDF can be about both.
    Not the question: "What did Dr. Smith say?" doesn't make Dr. Smith the one who said it."""
    used = [chunks[n - 1] for n in sorted({q.chunk_id for q in quotes})]
    return "\n".join(part for c in used for part in proven_by(c) if part)


def proven_by(chunk: RetrievedChunk) -> list[str | None]:
    """What one quoted passage can prove. The start of its first sentence and its entry's date may be on the page before."""
    text = f"{carried_words(chunk)} {chunk.text}".strip()
    parts = [saved_part(part, text) for part in proving_parts(chunk)]
    return [dated(chunk.note_date), chunk.title, chunk.section_title, *parts, chunk.doctor, carried_date(chunk), text]


def without_pages(answer: str, quotes: list[Quote], chunks: list[RetrievedChunk]) -> str:
    """The answer without "page 8" when a quoted passage is on page 8. In the proof, that 8 would also prove "8 days"."""
    pages = {chunks[q.chunk_id - 1].page for q in quotes}
    return re.sub(r"\bpage\s+(\d{1,4})\b", lambda m: "" if int(m[1]) in pages else m[0], answer, flags=re.IGNORECASE)


def blanked(answer: str, wrong: list[str]) -> str:
    """The answer with a gap for each claim the quotes don't hold. The rest passed the checks."""
    for claim in wrong:
        answer = re.sub(rf"(?<![\w-]){re.escape(claim)}(?![\w-])", "___", answer)
    return answer


def handed_over(
    question: str, reply: ModelAnswer, wrong: list[str], chunks: list[RetrievedChunk], model: str | None
) -> AskResult | None:
    """For a reply rejected only for its numbers: the values for the calculator, or None when none can be proven."""
    # a quote inside another one from the same note or PDF would have its numbers counted twice
    source = [(chunks[q.chunk_id - 1].note_id, chunks[q.chunk_id - 1].document_id) for q in reply.quotes]
    quotes = [q for i, q in enumerate(reply.quotes)
              if not any(source[i] == source[j] and q.text != o.text and q.text in o.text for j, o in enumerate(reply.quotes))]
    dates = [dated(chunks[q.chunk_id - 1].note_date) for q in quotes]
    calc = pick_values(question, [q.text for q in quotes], dates, model)
    if not calc:
        return None
    sentence = blanked(reply.answer, wrong)
    if unsupported(sentence, proof(reply.quotes, chunks)):  # a claim written another way ("1,000") was not blanked
        sentence = ""
    return AskResult(answer="", citations=make_citations(reply.quotes, chunks), refused=False, calc=calc, sentence=sentence)


def passage_label(chunk: RetrievedChunk) -> str:
    """What comes before a passage: a note's date, or for a PDF its title, date, page and section (the spec's fixed form)."""
    if chunk.document_id is None:
        return f"dated {dated(chunk.note_date)}"
    section = f', section "{chunk.section_title}"' if chunk.section_title else ""
    return f'document "{chunk.title}", dated {dated(chunk.note_date)}, page {chunk.page}{section}'


# A new diary or visit entry: a date alone, "Session 12: 19 May 2020", or "Wednesday 9 March 2022: Follow-up". A title only
# after a weekday: a letter's "3 May 2022: Discharged home" is no heading.
ENTRY_LINE = re.compile(
    r"^(?:(?P<weekday>(?:Mon|Tues|Wednes|Thurs|Fri|Satur|Sun)day )|[A-Z][a-z]+ \d+: )?"
    r"(?P<day>\d{1,2} (?:January|February|March|April|May|June|July|August|September|October|November|December)"
    r" \d{4})(?P<title>(?(weekday): [A-Z][A-Za-z -]{0,40}))?[ \t]*$",
    re.MULTILINE,
)


# A short line with no number after a finished sentence, such as "Summary": the last entry ends there.
HEADING_LINE = re.compile(r"(?<=[.!?:]\n)[A-Z][^\W\d]*(?:[ -][^\W\d]+){0,3}[ \t]*$", re.MULTILINE)


FROM_A_DAY = re.compile(r"\b(?:since|after|before|until|following)\b", re.IGNORECASE)
COMPARES = re.compile(
    r"\b(?:compar(?:e|ed|es|ing|ison)|versus|vs|previous (?:session|visit|appointment|time)|chang\w* (?:since|from)|"
    r"differen\w* (?:between|from))\b", re.IGNORECASE)
POINTS_BACK = re.compile(r"\b(?:last|previous|prior|earlier) (?:session|visit|appointment|time)\b|\bsince then\b", re.IGNORECASE)


def entry_starts(text: str, section_title: str | None) -> list[tuple[int, str]]:
    """Where each dated diary entry starts in a PDF passage, with its date. None for a letter's one bare date line."""
    first = ENTRY_LINE.fullmatch(section_title or "")  # the first entry's heading is the section, not in the text
    starts = [(0, first.group("day"))] if first else []
    headings = list(ENTRY_LINE.finditer(text))
    starts += [(found.start(), found.group("day")) for found in headings]
    titled = any(found.group("title") for found in headings)  # one titled heading is a visit, not a letter's date
    return starts if first or titled or len(starts) > 1 else []


def carried_date(chunk: RetrievedChunk) -> str | None:
    """The date of the entry that runs on from the page before into this passage."""
    if not chunk.before or chunk.before_section != chunk.section_title or ENTRY_LINE.match(chunk.text):
        return None
    starts = entry_starts(chunk.before, chunk.before_section)
    return starts[-1][1] if starts else None


def entries(chunk: RetrievedChunk) -> list[tuple[int, int, str]]:
    """The passage's dated entries as (start, end, date), the one carried from the page before included."""
    if chunk.document_id is None:
        return []
    carried = carried_date(chunk)
    if carried:  # the passage starts inside an entry of the page before, whatever date its section is named after
        starts = [(0, carried), *((found.start(), found.group("day")) for found in ENTRY_LINE.finditer(chunk.text))]
    else:
        starts = entry_starts(chunk.text, chunk.section_title)
    ends = [start for start, _ in starts[1:]] + [len(chunk.text)]
    return [(start, end, day) for (start, day), end in zip(starts, ends)]


def one_day(question: str) -> date | None:
    """The single day a question is about. None for a month, a range, or "since", "after", "before" or "until" a day."""
    first, last = dates_named(question)
    return first if first == last and not FROM_A_DAY.search(question) else None


def asked_day_last(question: str, chunks: list[RetrievedChunk]) -> list[RetrievedChunk]:
    """The same passages, for one day: those that mention it at the end, and the one holding that day's heading last of all.
    Visit notes look alike, and with that one first the small model took a figure from a later visit."""
    day = one_day(question)
    if day is None:
        return chunks

    def rank(chunk: RetrievedChunk) -> int:
        if any(day in dates_in(found.group("day")) for found in ENTRY_LINE.finditer(chunk.text)):
            return 2
        return int(day in dates_in(chunk.text) or any(day in dates_in(said) for _, _, said in entries(chunk)))

    return sorted(chunks, key=rank)


def other_visit(question: str, quotes: list[Quote], chunks: list[RetrievedChunk]) -> tuple[str, str] | None:
    """(the day asked about, the day quoted) when the question names one day that has its own entry and a quote is from
    another day's entry only and doesn't point back to it ("the massage of 25 May 2022 helped", "at the last session")."""
    first = one_day(question)
    if first is None:
        return None
    days = {day for chunk in chunks for _, _, day in entries(chunk) if first in dates_in(day)}
    if not days:
        return None
    others: list[str] = []
    on_the_day = False
    for quote in quotes:
        chunk = chunks[quote.chunk_id - 1]
        quoted = [day for start, end, day in entries(chunk) if normalize(quote.text) in normalize(chunk.text[start:end])]
        points_back = first in dates_in(quote.text) or POINTS_BACK.search(quote.text)
        if any(first in dates_in(day) for day in quoted):
            on_the_day = True
        elif quoted and not points_back:
            others.append(quoted[0])
    if not others or (on_the_day and COMPARES.search(question)):  # a comparison needs the other visit, beside the asked one
        return None
    return min(days), others[0]


def with_entry_blocks(chunk: RetrievedChunk) -> str:
    """A PDF passage's text with each dated entry in its own block, so a line isn't read under the wrong date."""
    dated_entries = entries(chunk)
    if not dated_entries:
        return chunk.text
    blocks = []
    for start, end, day in dated_entries:
        heading = HEADING_LINE.search(chunk.text, start, end)
        stop = heading.start() if heading else end
        if body := chunk.text[start:stop].strip():
            blocks.append(f'<entry date="{day}">\n{body}\n</entry>')
        if rest := chunk.text[stop:end].strip():
            blocks.append(rest)  # no date of its own
    before = chunk.text[: dated_entries[0][0]].strip()
    return "\n".join([before, *blocks] if before else blocks)


def page_before_note(chunk: RetrievedChunk) -> str:
    words = carried_words(chunk)
    return f'(Its first sentence starts on the page before with these words, never quote them: "{words}") ' if words else ""


def build_messages(question: str, chunks: list[RetrievedChunk]) -> list[dict[str, str]]:
    """The system rules, then the numbered passages, each with its note's date, and the question last."""
    passages = "\n\n".join(
        f"[{number}] ({passage_label(chunk)}) {page_before_note(chunk)}{with_entry_blocks(chunk)}"
        for number, chunk in enumerate(chunks, start=1)
    )
    return [
        {"role": "system", "content": PATIENT_SYSTEM if asking_about_a_patient() else SYSTEM},
        {"role": "user", "content": f"Passages:\n\n{passages}\n\nQuestion: {question}"},
    ]


@logged
def search_chunks(
    question: str, embed_model: str, filters: SearchFilters | None, top_k: int, user_id: str
) -> list[RetrievedChunk]:
    """The chunks to answer from: Project 3's search, top_k, without the ones MiniLM scores under RERANK_CUTOFF (unless a named
    doctor or date narrowed the search: see below), then each short PDF among them whole.

    With none left the answer is "I could not find that in your notes." and no model is called. Otherwise "not in the
    notes" is still the model's call (found: false), and every quote is checked word for word, so a weak chunk can't turn
    into a made-up answer. The query log gets the id and score of every chunk the model is given, in the order it numbers
    them, and how many chunks the cutoff removed.
    """
    with query_log.timed("retrieval_ms"):
        asked = filters
        filters = with_exact_filters(question, filters, user_id, embed_model)  # a named doctor or date narrows the PDFs first
        narrowed = filters is not asked
        found = best_search(question, embed_model, filters, top_k, user_id)
        # A named doctor or date already limited the search to that doctor's or day's documents, so the cutoff, which exists to
        # refuse questions the documents don't talk about, is skipped: the right section there often scores just under it.
        chunks = found if narrowed else [c for c in found if c.score >= RERANK_CUTOFF]
        dropped = len(found) - len(chunks)
        chunks = with_page_before(with_whole_short_documents(chunks, embed_model, user_id), user_id)
    trace = query_log.current()
    if trace is not None:
        trace.chunk_ids = [c.chunk_id for c in chunks]
        trace.scores = [c.score for c in chunks]
        trace.dropped_by_threshold = dropped
    return chunks


def next_chunks(
    question: str, embed_model: str, filters: SearchFilters | None, read: list[RetrievedChunk], body_parts: Sequence[str],
    top_k: int, user_id: str,
) -> list[RetrievedChunk]:
    """The best passages the first search didn't hand over, for the second look after "not found". A doctor or date the
    question names still narrows the PDFs: another day's passage must not answer for it."""
    seen = {chunk.chunk_id for chunk in read}
    with query_log.timed("retrieval_ms"):
        narrowed_to = with_exact_filters(question, filters, user_id, embed_model)
        narrowed = narrowed_to is not filters
        found = best_search(question, embed_model, narrowed_to, CANDIDATES, user_id)
        chunks = [c for c in found if c.chunk_id not in seen and (narrowed or c.score >= RERANK_CUTOFF)
                  and (not body_parts or about(c, body_parts))][:top_k]
        chunks = with_page_before(with_whole_short_documents(chunks, embed_model, user_id), user_id)
    # filtered again: a whole short PDF brings back passages about other parts
    return [chunk for chunk in chunks if chunk.chunk_id not in seen and (not body_parts or about(chunk, body_parts))]


def notes_talk_about(question: str, embed_model: str, filters: SearchFilters | None, user_id: str) -> bool:
    """True if a chunk is close in meaning (cosine at least MIN_SCORE): the notes or the PDFs clearly talk about it."""
    return any(c.score >= MIN_SCORE for c in retrieve(question, embed_model, filters, 1, user_id=user_id, documents=True))


def scoped_chunks(
    question: str, embed_model: str, filters: SearchFilters | None, top_k: int, user_id: str, model: str | None = None
) -> tuple[Verdict, list[RetrievedChunk]]:
    """The input check, then the search. Returns the final verdict and the chunks to answer from.

    Urgent: stop at once, no search. Out of scope: check the notes anyway, because the small model often
    calls real note questions "out of scope" ("What was my 10 km time?"). If the notes clearly talk about
    it, the question is in scope after all. Advice is never overruled: a question about what to take for
    "my knee" always talks about the notes, and it still asks for advice.
    """
    scope = check_question(question, model)
    if scope == "out_of_scope" and notes_talk_about(question, embed_model, filters, user_id):
        scope = "in_scope"
    trace = query_log.current()
    if trace is not None:
        trace.scope = logged_scope(scope)
    if scope != "in_scope":
        return scope, []
    return scope, search_chunks(question, embed_model, filters, top_k, user_id)


def about(chunk: RetrievedChunk, parts: Sequence[str]) -> bool:
    """False for a passage saved under another body part that never names one of these. One with no body part stays.
    In a PDF that names several, a passage that names none counts for the first one."""
    if chunk.body_part is None:
        return True
    said = f"{chunk.own_part or ''} {chunk.title or ''} {chunk.section_title or ''} {chunk.text}"
    named = all_parts(said) or [chunk.body_part.split(",")[0]]
    said = f"{said} {' '.join(named)}".lower()  # "lumbar spine" is the lower back
    return any(re.search(rf"\b{re.escape(part)}", said) for part in parts)


@logged
def only_about(
    parts: Sequence[str], chunks: list[RetrievedChunk], search: Callable[[str], list[RetrievedChunk]], top_k: int
) -> list[RetrievedChunk]:
    """The passages about the body parts asked about, topped up from a search of only those parts: with another part's
    passage in the list, "what helped my shoulder" was answered with what helped somewhere else."""
    kept = [chunk for chunk in chunks if about(chunk, parts)]
    if len(kept) == len(chunks) and chunks:
        return chunks
    seen = {chunk.chunk_id for chunk in kept}
    for part in parts:
        if len(kept) >= top_k:
            break
        for chunk in search(part):
            if chunk.chunk_id not in seen and len(kept) < top_k and about(chunk, parts):  # the search matches a PDF's list
                seen.add(chunk.chunk_id)
                kept.append(chunk)
    return kept


def make_citations(quotes: list[Quote], chunks: list[RetrievedChunk]) -> list[Citation]:
    """Checked quotes with their place in the note, so the page can highlight exactly the quoted words."""
    citations = []
    for q in quotes:
        chunk = chunks[q.chunk_id - 1]
        if chunk.note_id is None or chunk.start is None or chunk.end is None:  # a PDF chunk: the page and section, no offsets
            citations.append(Citation(document_id=chunk.document_id, chunk_id=chunk.chunk_id, quote=q.text, page=chunk.page,
                                      section_title=chunk.section_title, title=chunk.title, doc_date=chunk.note_date))
            continue
        found_at = chunk.text.find(q.text)
        if found_at >= 0:  # exact match: highlight just the quote
            start, end = chunk.start + found_at, chunk.start + found_at + len(q.text)
        else:  # matched only after normalizing spaces: highlight the whole chunk
            start, end = chunk.start, chunk.end
        citations.append(Citation(note_id=chunk.note_id, chunk_id=chunk.chunk_id, start=start, end=end, quote=q.text,
                                  note_date=chunk.note_date))
    return citations


def log_result(result: AskResult, quote_check: query_log.QuoteCheck | None = None) -> AskResult:
    """Record how the question ended in the query log (if one is active), then return the result unchanged."""
    trace = query_log.current()
    if trace is not None:
        trace.quote_check = quote_check
        if not result.refused:
            trace.outcome = "answered"
        elif result.answer == NOT_FOUND:
            trace.outcome = "not_found"
        else:
            trace.outcome = "refused"
    return result


def forget_last_call() -> None:
    """Clear what an earlier ask() in the same trace recorded, so the row describes this call alone.

    The agent can call askNotes twice in one question. Without this, an urgent second call (no search)
    would keep the first call's chunks. Tokens and timings stay: they add up over the whole question.
    """
    trace = query_log.current()
    if trace is not None:
        trace.scope, trace.chunk_ids, trace.scores = None, [], []
        trace.dropped_by_threshold = trace.quote_check = trace.outcome = None


@logged
def ask(
    question: str,
    embed_model: str,
    filters: SearchFilters | None = None,
    top_k: int = 5,
    *,
    user_id: str,
    stream: AnswerStream | None = None,
    model: str | None = None,
    on_found: Callable[[list[RetrievedChunk]], None] | None = None,
    body_parts: Sequence[str] = (),
    hand_over: bool = False,
    second_look: bool = False,
    keep_good_quotes: bool = False,
) -> AskResult:
    """Check the question, retrieve passages, ask the model, check every quote. Retry once, then refuse.

    body_parts: the ones the question names; passages about another one are left out.
    hand_over: for a sum the passages don't state, return the values to work out instead of refusing.
    second_look: after "not found", read once more with the next best passages added. Only that second result is returned.
    keep_good_quotes: a wrong quote beside good ones is dropped, and the other checks use the good ones.
    model: the model for the scope check and the answer (default LLM_MODEL), so an eval can compare two."""
    started = time.monotonic()
    forget_last_call()
    scope, chunks = scoped_chunks(question, embed_model, filters, top_k, user_id, model)
    if scope != "in_scope":
        return log_result(AskResult(answer=scope_message(scope), citations=[], refused=True, scope=logged_scope(scope)))
    if body_parts:
        base = filters or SearchFilters()
        trace = query_log.current()
        dropped = trace.dropped_by_threshold if trace else None
        chunks = only_about(
            body_parts, chunks,
            lambda part: search_chunks(question, embed_model, base.model_copy(update={"body_part": part}), top_k, user_id), top_k,
        )
        if trace is not None:  # each top-up search logged its own results: the row holds what the model is given
            trace.chunk_ids, trace.scores = [c.chunk_id for c in chunks], [c.score for c in chunks]
            trace.dropped_by_threshold = dropped

    def read(passages: list[RetrievedChunk], attempts: int = 2) -> AskResult:
        if not passages:
            return log_result(AskResult(answer=NOT_FOUND, citations=[], refused=True))
        if on_found:  # before the model writes: the page can say what is being read
            on_found(passages)
        return answer_from_chunks(
            question, passages, stream, model, hand_over, attempts=attempts, keep_good_quotes=keep_good_quotes)

    result = read(chunks)
    if second_look and result.refused and result.answer == NOT_FOUND and time.monotonic() - started < SECOND_LOOK_WITHIN:
        if more := next_chunks(question, embed_model, filters, chunks, body_parts, top_k, user_id):
            tracing.note(second_look=True)
            both = chunks + more  # together: an answer can need a passage from each
            if llm.prompt_chars(build_messages(question, both)) > llm.MAX_PROMPT_CHARS:
                both = more + chunks  # the last ones are cut to fit, and the new ones are why it reads again
            trace = query_log.current()
            if trace is not None:
                trace.chunk_ids, trace.scores = [c.chunk_id for c in both], [c.score for c in both]
            again = read(both, attempts=1)  # one try: two could pass the agent's time limit for a tool
            if not again.refused:
                result = again
            else:
                log_result(result)
    return result


@logged
def generate(messages: list[dict[str, str]], stream: AnswerStream | None, model: str | None = None) -> tuple[str, bool]:
    """The model's reply, and whether any of its answer was sent to the page while it was written."""
    if stream is None:
        return chat(messages, model=model), False
    field, parts, sent = AnswerField(), [], False
    for piece in chat_stream(messages, model=model):
        parts.append(piece)
        if text := field.feed(piece):
            sent = True
            stream.text(text)
    return "".join(parts), sent


@logged
def answer_from_chunks(
    question: str, chunks: list[RetrievedChunk], stream: AnswerStream | None = None, model: str | None = None,
    hand_over: bool = False, attempts: int = 2, keep_good_quotes: bool = False,
) -> AskResult:
    """Ask the model to answer from these chunks, check every quote, that the answer's numbers, dates, sides and doctors are in the
    quoted passages, that they aren't about the other side from the one asked, and that it gives no medical advice of its own.
    Retry once, then refuse.

    Its own function so Project 3 can answer from the chunks of any search mode and judge the answers.
    stream: the answer's text goes to the page as it is written, not checked yet. If the check fails the text
    is cleared (stream.reset) before the second try, or before the refusal.
    """
    retry: list[dict[str, str]] = []
    ranked, chunks = chunks, asked_day_last(question, chunks)
    may_hand_over = hand_over and bool(ASKS_FOR_SUM.search(question))  # once: the same lines give the same values
    for attempt in range(1, attempts + 1):
        refusal = REFUSAL
        messages = build_messages(question, chunks) + retry
        while len(ranked) > 1 and llm.prompt_chars(messages) > llm.MAX_PROMPT_CHARS:
            ranked = ranked[:-1]  # the lowest-ranked passage goes, wherever it stands in the prompt
            chunks = asked_day_last(question, ranked)
            messages = build_messages(question, chunks) + retry
            tracing.note(**{"prompt.shortened": True})
        if trace := query_log.current():  # the log numbers the passages as the model got them
            trace.chunk_ids, trace.scores = [c.chunk_id for c in chunks], [c.score for c in chunks]
        with query_log.timed("generation_ms"):
            raw, sent = generate(messages, stream, model)
        try:
            result = ModelAnswer.model_validate_json(raw)
        except ValidationError as error:
            tracing.note(bad_json=True)
            problem = f"Your reply was not valid JSON in the required shape: {error.errors()[0]['msg']}."
        else:
            # Layer 2, the instruction: the model is allowed to say the passages don't answer.
            if not result.found:
                if sent and stream is not None:
                    stream.reset()
                return log_result(AskResult(answer=NOT_FOUND, citations=[], refused=True))
            result.quotes = place_quotes(result.quotes, chunks, fix_wrong_number=True)
            bad = find_bad_quotes(result.quotes, chunks)
            if keep_good_quotes and 0 < len(bad) < len(result.quotes):  # the other checks judge the answer on the good ones
                result.quotes = [quote for quote in result.quotes if quote not in bad]
                bad = []
            warned = medical_warning_shown(question)
            stated = without_help_lines(result.answer) if warned else result.answer
            wrong = [] if bad else unsupported(without_pages(stated, result.quotes, chunks), proof(result.quotes, chunks))
            side = [] if bad else other_side_only(question, proof(result.quotes, chunks))
            # a note or PDF can plant a link for the answer to pass on
            links = passed_on_links(result.answer, question)
            visit = None if bad else other_visit(question, result.quotes, chunks)
            advises = gives_advice(result.answer, "\n".join(chunk.text for chunk in chunks), warned)
            if not bad and not wrong and not side and not visit and not links and not advises:
                citations = make_citations(result.quotes, chunks)
                answered = AskResult(answer=result.answer, citations=citations, refused=False)
                return log_result(answered, "passed" if attempt == 1 else "retried")
            if may_hand_over and wrong and not side and not visit and not links and not advises:
                may_hand_over = False  # before the second try: askNotes has a time limit, and a sum needs no retry
                if handed := handed_over(question, result, wrong, chunks, model):
                    if sent and stream is not None:
                        stream.reset()
                    return log_result(handed, "passed" if attempt == 1 else "retried")
            if links:
                problem = "The answer has a link or email address the user didn't give. Never pass one on."
            elif advises:
                problem = NO_ADVICE
                refusal = ADVICE_IN_ANSWER
            elif bad:
                problem = "These quotes are not word for word in their passage: " + "; ".join(
                    f'[{q.chunk_id}] "{q.text}"' for q in bad
                )
            elif visit:
                problem = (f"The question asks about {visit[0]}, but you quoted the entry of {visit[1]}. "
                           f"Quote the entry dated {visit[0]}, or return found false.")
            elif side:
                problem = (f"The question asks about the {', '.join(side)}, but the passages you quoted are about the other side. "
                           "Quote a passage about the side asked about, or return found false.")
            else:
                problem = (f"The answer says {', '.join(wrong)}, but the passages you quoted don't. Use the number, date, side or "
                           "doctor your quotes give, quote the passage that says it, or leave it out.")
        if sent and stream is not None:
            stream.reset()  # the text that was shown is not the answer
        logger.warning("answer attempt %s rejected", attempt)  # never log the question or note text
        retry = [
            {"role": "assistant", "content": raw},
            {"role": "user", "content": f"{problem} Fix it, with every quote copied exactly from its passage. Return JSON only."},
        ]
    return log_result(AskResult(answer=refusal, citations=[], refused=True), "failed")
