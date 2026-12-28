"""A question that needs a sum: the model only picks the values, and the agent's calculator works them out."""

import re
from collections import Counter
from datetime import date
from typing import Literal

from pydantic import BaseModel, Field, ValidationError

from app.ask_notes.agrees import CURLY, NUMBER, OUT_OF_TEN, SPELLED_NUMBER, date_mentions, spelled_numbers
from app.core.data_label import DATA_LABEL
from app.core.llm import chat

# Totals, differences and days between only. A bare "how many" is often a count of things, which adding values gets wrong
ASKS_FOR_SUM = re.compile(
    r"\b(?:in total|altogether|in all|combined|across all|add up|sum of|difference|days between"
    r"|how (?:many|much) (?:more|less|fewer)|how (?:many|much|long)\b[^?.]*\bbetween)\b",
    re.IGNORECASE,
)
PICK = """Pick the values needed to answer the question. Do not calculate anything.
Return JSON only: {"op": "add" or "subtract" or "days_between", "values": ["...", "..."]}
Each value is one number or one full date, copied from the lines.
If the question counts things, or none of these sums answers it, return {"op": "none", "values": []}."""
# "one hundred" would be read as 1: nothing is taken from text that holds one of these
MULTIPLIER = re.compile(r"\b(?:hundred|thousand|million)s?\b", re.IGNORECASE)


class Calc(BaseModel):
    """The sum to work out, each value as a quoted line writes it."""

    op: Literal["add", "subtract", "days_between"]
    values: list[str] = Field(min_length=2, max_length=12)


def plain_numbers(text: str) -> list[float]:
    """Every number that is a quantity, as often as it is written: a date's parts and the 10 of "6/10" are not."""
    if MULTIPLIER.search(text):
        return []
    rest = date_mentions(OUT_OF_TEN.sub("", text.translate(CURLY)))[1]
    digits = [float(n.replace(",", "")) for n in NUMBER.findall(rest)]
    return digits + [n for m in SPELLED_NUMBER.finditer(rest) for n in spelled_numbers(m[0])]


def full_dates(text: str) -> list[date]:
    """The dates that have a day, a month and a year, and can be read only one way."""
    found = []
    for _, readings in date_mentions(text)[0]:
        if len(readings) != 1:
            continue
        year, month, day = next(iter(readings))
        if year and day:
            try:
                found.append(date(year, month, day))
            except ValueError:  # "31 June 2024" is not a day
                continue
    return found


def proven(calc: Calc, quotes: list[str], passage_dates: list[str]) -> bool:
    """Every value is written in a quoted line, as often as it is used.

    passage_dates: the dates of the quoted notes, which a quoted line often doesn't repeat.
    """
    lines = list(dict.fromkeys(quotes))  # the same line quoted twice still holds its numbers once
    if calc.op == "days_between":
        picked = [full_dates(value) for value in calc.values]
        known = {d for text in [*lines, *passage_dates] for d in full_dates(text)}
        if len(picked) != 2 or any(len(found) != 1 or found[0] not in known for found in picked):
            return False
        return picked[0] != picked[1]  # one date used twice makes up an interval of 0 days
    values = [plain_numbers(value) for value in calc.values]
    if any(len(found) != 1 for found in values) or (calc.op == "subtract" and len(values) != 2):
        return False
    return not Counter(found[0] for found in values) - Counter(n for line in lines for n in plain_numbers(line))


def pick_values(question: str, quotes: list[str], passage_dates: list[str], model: str | None = None) -> Calc | None:
    """Ask the model only which values the sum needs. None when it gives no usable or proven values.

    passage_dates: one for each quote, in the same order.
    """
    lines = "\n".join(dict.fromkeys(f"{quote} (note dated {day})" for quote, day in zip(quotes, passage_dates, strict=True)))
    raw = chat([{"role": "system", "content": PICK},
                {"role": "user", "content": f"{DATA_LABEL}Lines:\n{lines}\n\nQuestion: {question}"}], model=model)
    try:
        calc = Calc.model_validate_json(raw)
    except ValidationError:
        return None
    return rewritten(calc) if proven(calc, quotes, passage_dates) else None


def rewritten(calc: Calc) -> Calc:
    """Each value written again from what was read in it: words a note put beside a number never reach the agent."""
    if calc.op == "days_between":
        dates = [full_dates(value)[0] for value in calc.values]
        return Calc(op=calc.op, values=[f"{d.day} {d:%B %Y}" for d in dates])
    numbers = [plain_numbers(value)[0] for value in calc.values]
    return Calc(op=calc.op, values=[str(int(n)) if n.is_integer() else str(n) for n in numbers])
