"""A message that leans on the one before ("Did it work?") is rewritten as a full question before anything is searched."""

import logging
import re
from collections.abc import Mapping, Sequence

from pydantic import BaseModel, Field

from app.agent.agent import ASKS_TO_WRITE, NOT_A_STATEMENT, STATEMENT
from app.ask_notes.agrees import CURLY
from app.ask_notes.answer import WORD, content_stems
from app.ask_notes.input_check import asks_for_advice, list_level
from app.core.data_label import PREVIOUS_LABEL
from app.core.links import passed_on_links
from app.core.llm import chat
from app.core.step_log import logged

logger = logging.getLogger(__name__)

LEANS = re.compile(r"(?:^\s*(?:and|but|so|then|what about|how about)\b)|(?:\b(?:it|its|that|this|those|these|them|they|there|one|ones)\b)",
                   re.IGNORECASE)
WHICH_ONE = re.compile(r"\b(first|second|third|other|last|same) ones?\b(?!-)", re.IGNORECASE)  # the rewrite names it instead
# "they ... my wrist" is the people who treated it, not something left unnamed
POINTS = re.compile(r"\b(?:it|them)\b|\bthey\b(?![^?]*\bmy\b)", re.IGNORECASE)
SAY_AGAIN = re.compile(r"\b(?:say|repeat|explain|show)\b.{0,15}\b(?:it|that|them)\b.{0,15}\bagain\b", re.IGNORECASE)
# One of these lost, added or swapped asks a different question
TURNS = frozenset("not no never nor without before after since until during".split())
# The dot of these ends no sentence. "Ms" is a title only with its capital: "200 ms." can end one.
# "approx." goes on only before a digit: before a word, a second question could start
NOT_AN_END = r"(?<!\bdr)(?<!\bmr)(?<!\bmrs)(?<!\bprof)(?<!\bvs)(?-i:(?<!\bMs))(?:(?<!\bapprox)|(?!\.\s+\d))"
EXTRA_CLAUSE = re.compile(rf"\b(?:and|or|also)\b|;|,(?!\s*\d)|{NOT_AN_END}\.(?=\s+\w)|[?!](?=\s+\w)", re.IGNORECASE)
DOTTED = re.compile(r"[\w.-]+")
DECIMAL = re.compile(r"\d+\.\d+")
NEW_WORDS = 2  # a rewrite may rephrase ("gave" for "give"), not bring a request of its own
MAX_CHARS = 300
SHORT_WORDS = 8  # a longer question usually names its own subject
WHICH_DO_YOU_MEAN = "Which one do you mean? Ask again with its name, for example the medicine, injection or scan."
SYSTEM = """You rewrite a follow-up message as one question that makes sense on its own.
Use the previous question and answer only to find what words like "it", "that" or "the second one" mean.
Name the thing in full, with its side and body part. Keep every other word of the follow-up.
Do not answer it. Do not add facts it does not point to.
Example: previous question "Who scanned my right wrist?", follow-up "What did it show?"
gives {"question": "What did the scan of my right wrist show?"}
Example: previous question "What did the dentist give me in May?", previous answer "The dentist gave you amoxicillin and a mouthwash.", follow-up "Why was the first one changed?"
gives {"question": "Why was amoxicillin changed?"}
Return JSON: {"question": "..."}"""


class Rewrite(BaseModel):
    question: str = Field(min_length=5, max_length=MAX_CHARS)


def turns(text: str) -> set[str]:
    words = WORD.findall(text.translate(CURLY).lower())
    return {"not" if word.endswith("n't") or word == "cannot" else word for word in words} & TURNS


def hosts(text: str) -> set[str]:
    """Any dotted name or IP address, but not a dose like 2.5."""
    words = (word.strip(".-") for word in DOTTED.findall(text.lower()))
    return {word for word in words if "." in word and not DECIMAL.fullmatch(word)}


def adds_too_much(rewritten: str, message: str, before: str) -> bool:
    """A second request, or more new words than rephrasing needs. It narrows what planted text can add, not to nothing."""
    known = content_stems(f"{before} {message}")
    new = [s for s in content_stems(rewritten) if not any(s.startswith(k) or k.startswith(s) for k in known)]
    return len(new) > NEW_WORDS or len(EXTRA_CLAUSE.findall(rewritten)) > len(EXTRA_CLAUSE.findall(message))


def keeps_to(rewritten: str, message: str, before: str) -> bool:
    """One line that still asks what the message asked, asks for no save, and brings no number, link or request of its own."""
    return (
        "\n" not in rewritten
        and not ASKS_TO_WRITE.search(rewritten)
        and not passed_on_links(rewritten, message)  # a link from a note must not pass as one the user typed
        and hosts(rewritten) <= hosts(message)
        and content_stems(WHICH_ONE.sub("", message)) <= content_stems(rewritten)
        and turns(rewritten) == turns(message)
        # both halves of the advice refusal must see what the user asked: an added emergency word would switch it off
        and asks_for_advice(rewritten) == asks_for_advice(message)
        and list_level(rewritten) == list_level(message)
        and not adds_too_much(rewritten, message, before)
        and set(re.findall(r"\d+", rewritten)) <= set(re.findall(r"\d+", f"{before} {message}"))
    )


@logged
def full_question(message: str, recent: Sequence[Mapping[str, str]]) -> str:
    """The message as a full question, from the last question and answer. The message itself when it stands alone,
    asks to save something, says something about the user, or the rewrite can't be trusted."""
    if len(recent) < 2 or not LEANS.search(message) or ASKS_TO_WRITE.search(message):
        return message
    plain = message.translate(CURLY)
    if STATEMENT.search(plain) and not NOT_A_STATEMENT.search(plain):  # as a question it would lose its Save card
        return message
    before = f"Previous question: {recent[-2]['content']}\nPrevious answer: {recent[-1]['content']}"
    try:
        reply = chat([{"role": "system", "content": SYSTEM},
                      {"role": "user", "content": f"{PREVIOUS_LABEL}{before}\n\nFollow-up: {message}"}], max_tokens=120)
        rewritten = Rewrite.model_validate_json(reply).question.strip()
    except Exception as error:  # noqa: BLE001 - an extra step: the message itself is still answered
        logger.warning("follow-up rewrite failed (%s)", type(error).__name__)
        return message
    return rewritten if keeps_to(rewritten, message, before) else message


def unresolved(message: str, asked: str) -> bool:
    """True when the question still points at something unnamed: searching it would be a guess."""
    if ASKS_TO_WRITE.search(message) or SAY_AGAIN.search(message):
        return False
    short = message.rstrip().endswith("?") and len(message.split()) <= SHORT_WORDS
    return bool(WHICH_ONE.search(asked)) or (short and bool(POINTS.search(asked)))
