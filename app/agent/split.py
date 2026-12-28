"""Two questions joined with "and" are searched one at a time, so one search does not have to find both."""

import logging
import re
from datetime import date

from pydantic import BaseModel, Field

from app.agent.follow_up import MAX_CHARS, POINTS, WHICH_ONE, adds_too_much, keeps_to
from app.core.llm import chat
from app.core.step_log import logged

logger = logging.getLogger(__name__)

ASKS = r"(?:what|how|when|who|which|where|why|did|does|do|was|were|is|are|has|have)\b"
STARTS_ASKING = re.compile(rf"^\W*{ASKS}", re.IGNORECASE)
# "back and hips" stays whole: only an "and" followed by a question word starts a second question
SECOND = re.compile(rf",?\s+and\s+(?={ASKS})", re.IGNORECASE)
MIN_WORDS = 4
LATER = re.compile(r"\blater\b", re.IGNORECASE)
# one question about two things: searched apart, the difference itself is never answered
COMPARES = re.compile(r"\b(?:differ\w*|compar\w*|between|versus|vs)\b", re.IGNORECASE)
# up to two words before "entries" ("which wrist entries"), but no verb: "what did the GP record" is not a list
LISTS = re.compile(r"^\W*(?:which|what)(?: of my)?(?: (?!(?:did|does|do|was|were|is|are|has|have)\b)[\w'-]+){0,2}?"
                   r" (?:entry|entries|notes?|records?)\b", re.IGNORECASE)
# "after" counts only at the end ("the week after?"): "after surgery" names its own thing
POINTS_BACK = re.compile(r"\b(?:it|its|that|those|them|they|same|then|later|afterwards)\b|\bafter\b(?=\W*$)"
                         r"|\b(?:next|following) (?:day|week|month|year)\b", re.IGNORECASE)
DATES = re.compile(r"\d+|\b(?:january|february|march|april|may|june|july|august|september|october|november|december)\b",
                   re.IGNORECASE)
MONTHS = ("January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November",
          "December")
MONTH = "|".join(MONTHS)
WRITTEN_DATE = re.compile(rf"\b(?:\d{{1,2}} )?({MONTH})(?: \d{{1,2}},?)? (\d{{4}})\b", re.IGNORECASE)
COUNTS = ("one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "eleven", "twelve")
# "after surgery" names its own event: an "after" counts from the first question only before punctuation or these verbs
BACK = r"after(?: that| it| then)?(?=\s*(?:[?.!,;]|$)|\s+(?:show|do|help|find|say)\b)"
NEXT = rf"(?:the )?(?:next|following) (?P<next>month|year)\b(?: {BACK}|(?! after\b))|the (?P<after>month|year) {BACK}"
COUNTED = rf"(?P<count>\d{{1,2}}|a|{'|'.join(COUNTS)}) (?P<unit>month|year)s? (?:later|afterwards|{BACK})"
NAMED = rf"the following (?P<month>{MONTH})\b(?: {BACK}|(?! after\b))"
FROM_THEN = re.compile(rf"\b(?:{NEXT}|{COUNTED}|{NAMED})", re.IGNORECASE)
SYSTEM = """You get one message that holds two questions. Write each as a question that makes sense on its own.
Where the second one leans on the first ("it", "later", "the next month"), name what it means, using the words of the message.
Keep every other word. Do not answer. Do not add facts.
Example: "Who scanned my wrist, and what did they find the week after?"
gives {"first": "Who scanned my wrist?", "second": "What did the person who scanned my wrist find the week after the scan?"}
Example: "What did the blood test show, and what did the tablets a few weeks later do?"
gives {"first": "What did the blood test show?", "second": "What did the tablets a few weeks after the blood test do?"}
Reply with JSON only, with the keys "first" and "second", as in the example."""


WHEN_SYSTEM = """You get one question about an event. Write the question that asks when that event happened.
Name the event in the words of the message. Do not answer. Do not add facts.
The answer must start with "When", also when the question asks who, what or where.
Example: "How long did the second ankle brace help?" gives {"question": "When was the second ankle brace?"}
Example: "Who put the cast on my wrist?" gives {"question": "When was the cast put on my wrist?"}
Reply with JSON only, with the key "question"."""


class When(BaseModel):
    question: str = Field(min_length=5, max_length=MAX_CHARS)


class Parts(BaseModel):
    first: str = Field(min_length=5, max_length=MAX_CHARS)
    second: str = Field(min_length=5, max_length=MAX_CHARS)


def halves(question: str) -> list[str]:
    """The two questions as typed, or nothing when this is not clearly two."""
    pieces = SECOND.split(question.strip())
    two = len(pieces) == 2 and all(len(piece.split()) >= MIN_WORDS for piece in pieces)
    clear = two and STARTS_ASKING.search(question) and not COMPARES.search(question)
    return pieces if clear and not any(LISTS.search(piece) for piece in pieces) else []


def dates(text: str) -> set[str]:
    return set(DATES.findall(text.lower()))


def borrows_a_date(full: list[str], typed: list[str]) -> bool:
    """True when a part got the other half's date: the search would then look in the wrong month.
    Only a second half that points back ("it", "later") may take one from the first."""
    second_may = typed[0] if POINTS_BACK.search(typed[1]) else ""
    return not (dates(full[0]) <= dates(typed[0]) and dates(full[1]) <= dates(f"{second_may} {typed[1]}"))


def still_points(part: str) -> bool:
    """An "it" left in a part is searched as it is, and can be answered about another treatment."""
    return bool(POINTS.search(part) or WHICH_ONE.search(part))


def written_date(answer: str, typed: str = "") -> date | None:
    """The month the answer writes, as its first day. Several count only when the typed phrase means the same time
    from each of them. None otherwise, so nothing is guessed."""
    months = {(int(year), MONTHS.index(month.title()) + 1) for month, year in WRITTEN_DATE.findall(answer)}
    found = sorted(date(*month, 1) for month in months)
    if len(found) > 1:
        meant = FROM_THEN.search(typed)
        if meant is None or len({period(meant, then) for then in found}) > 1:
            return None
    return found[0] if found else None


def counts_time(second: str) -> bool:
    return bool(FROM_THEN.search(second))


@logged
def when_question(first: str) -> str:
    """The question asking when the first one's event happened. Neither a document's date nor a date in a quote will do:
    a summary is written years later, and a quote may hold a review date. Nothing when the rewrite can't be trusted."""
    try:
        reply = chat([{"role": "system", "content": WHEN_SYSTEM}, {"role": "user", "content": first}], max_tokens=80)
        asked = When.model_validate_json(reply).question.strip()
    except Exception as error:  # noqa: BLE001 - an extra step: the second question is searched as typed
        logger.warning("when rewrite failed (%s)", type(error).__name__)
        return ""
    kept = (asked.startswith("When") and "\n" not in asked and not adds_too_much(asked, first, first)
            and set(re.findall(r"\d+", asked)) <= set(re.findall(r"\d+", first)))
    return asked if kept else ""


def period(found: re.Match[str], then: date) -> str:
    """"January 2025" or "2025": the time a phrase such as "the next month" means, counted from then."""
    if named := found["month"]:
        month = MONTHS.index(named.title()) + 1
        return f"{named.title()} {then.year + (month <= then.month)}"
    count = found["count"]
    number = 1 if count is None or count.lower() == "a" else int(count) if count.isdigit() else COUNTS.index(count.lower()) + 1
    if (found["next"] or found["after"] or found["unit"]).lower() == "year":
        return str(then.year + number)
    months = then.month - 1 + number
    return f"{MONTHS[months % 12]} {then.year + months // 12}"


@logged
def dated(part: str, typed: str, then: date) -> str:
    """The second question as rewritten, with the time the typed one means, counted from the first one's event.
    Code does the counting. A rewrite that replaced the phrase ("two months after the epidural") gets the time added."""
    meant = FROM_THEN.search(typed)
    if meant is None:
        return part
    when = f"in {period(meant, then)}"
    changed, found = FROM_THEN.subn(when, part, count=1)
    return changed if found else f"{part.rstrip('?. ')}, {when}?"


@logged
def split_question(question: str) -> list[str]:
    """Each half as a full question. Nothing when it is one question, or a rewrite can't be trusted."""
    typed = halves(question)
    if not typed:
        return []
    try:
        reply = chat([{"role": "system", "content": SYSTEM}, {"role": "user", "content": question}], max_tokens=200)
        parts = Parts.model_validate_json(reply)
    except Exception as error:  # noqa: BLE001 - an extra step: the whole question is still answered
        logger.warning("split failed (%s)", type(error).__name__)
        return []
    full = [parts.first.strip(), parts.second.strip()]
    # "later" may become "after <the first thing>", which the follow-up check would otherwise read as a new limit
    kept = all(keeps_to(part, half, question) or keeps_to(part, LATER.sub("after", half), question)
               for part, half in zip(full, typed, strict=True))
    return full if kept and not borrows_a_date(full, typed) and not any(map(still_points, full)) else []
