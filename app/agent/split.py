"""Two questions joined with "and" are searched one at a time, so one search does not have to find both."""

import logging
import re

from pydantic import BaseModel, Field

from app.agent.follow_up import MAX_CHARS, POINTS, WHICH_ONE, keeps_to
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
SYSTEM = """You get one message that holds two questions. Write each as a question that makes sense on its own.
Where the second one leans on the first ("it", "later", "the next month"), name what it means, using the words of the message.
Keep every other word. Do not answer. Do not add facts.
Example: "Who scanned my wrist, and what did they find the week after?"
gives {"first": "Who scanned my wrist?", "second": "What did the person who scanned my wrist find the week after the scan?"}
Example: "What did the blood test show, and what did the tablets a few weeks later do?"
gives {"first": "What did the blood test show?", "second": "What did the tablets a few weeks after the blood test do?"}
Reply with JSON only, with the keys "first" and "second", as in the example."""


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
