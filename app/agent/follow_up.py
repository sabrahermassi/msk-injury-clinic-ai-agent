"""A message that leans on the one before ("Did it work?") is rewritten as a full question before anything is searched."""

import logging
import re
from collections.abc import Mapping, Sequence

from pydantic import BaseModel, Field

from app.agent.agent import ASKS_TO_WRITE
from app.ask_notes.answer import content_stems
from app.core.data_label import PREVIOUS_LABEL
from app.core.links import passed_on_links
from app.core.llm import chat
from app.core.step_log import logged

logger = logging.getLogger(__name__)

LEANS = re.compile(r"(?:^\s*(?:and|but|so|then|what about|how about)\b)|(?:\b(?:it|its|that|this|those|these|them|they|there|one|ones)\b)",
                   re.IGNORECASE)
WHICH_ONE = re.compile(r"\b(first|second|third|other|last|same) ones?\b", re.IGNORECASE)  # the rewrite names it instead
POINTS = re.compile(r"\b(it|them|they)\b", re.IGNORECASE)
MAX_CHARS = 300
SHORT_WORDS = 8  # a longer question usually names its own subject
WHICH_DO_YOU_MEAN = "Which one do you mean? Ask again with its name, for example the medicine, injection or scan."
SYSTEM = """You rewrite a follow-up message as one question that makes sense on its own.
Use the previous question and answer only to find what words like "it", "that" or "the second one" mean.
Name the thing in full, with its side and body part. Keep every other word of the follow-up.
Do not answer it. Do not add facts it does not point to.
Example: previous question "Who scanned my right wrist?", follow-up "What did it show?"
gives {"question": "What did the scan of my right wrist show?"}
Example: previous question "What did the dentist give me in May?", follow-up "Why was the first one changed?"
gives {"question": "Why was the first thing the dentist gave me in May changed?"}
Return JSON: {"question": "..."}"""


class Rewrite(BaseModel):
    question: str = Field(min_length=5, max_length=MAX_CHARS)


def keeps_to(rewritten: str, message: str, before: str) -> bool:
    """One line that still asks what the message asked, asks for no save, and brings no number or link of its own."""
    return (
        "\n" not in rewritten
        and not ASKS_TO_WRITE.search(rewritten)
        and not passed_on_links(rewritten, message)  # a link from a note must not pass as one the user typed
        and content_stems(WHICH_ONE.sub("", message)) <= content_stems(rewritten)
        and set(re.findall(r"\d+", rewritten)) <= set(re.findall(r"\d+", f"{before} {message}"))
    )


@logged
def full_question(message: str, recent: Sequence[Mapping[str, str]]) -> str:
    """The message as a full question, from the last question and answer. The message itself when it stands alone,
    asks to save something, or the rewrite can't be trusted."""
    if len(recent) < 2 or not LEANS.search(message) or ASKS_TO_WRITE.search(message):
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
    if ASKS_TO_WRITE.search(message):
        return False
    unchanged = asked == message and message.rstrip().endswith("?") and len(message.split()) <= SHORT_WORDS
    return bool(WHICH_ONE.search(asked)) or (unchanged and bool(POINTS.search(message)))
