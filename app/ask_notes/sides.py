"""Which side of the body a text writes about. The answer checks and the PDF chunker both read it."""

import re

from app.semantic_search.extraction.check import PART

PLACE = rf"{PART}|arm|forearm|leg|feet|chest|rib|jaw|eye|ear|side|buttock|collarbone|calves"
SIDE_WORDS = r"(?:-sided)?\s+(?:(?:lower|upper|inner|outer|front|medial|lateral)\s+)?"
# How clinicians shorten a side: "L knee", "Rt. shoulder", "(L) knee", "L-knee", and "Knee (L)"
SHORT_SIDE = re.compile(rf"(?:\(([LR])t?\.?\)|\b([LR])t?\b\.?)[\s-]{{1,3}}(?=(?:{PLACE})(?:s|es)?\b)")
SIDE_AFTER = re.compile(rf"\b((?:{PLACE})(?:s|es)?)\s{{0,3}}\((L|R|left|right)\)", re.IGNORECASE)
TWO_SIDES = re.compile(rf"\b(left|right)(\s+(?:and|or)\s+(?:the\s+|your\s+|my\s+)?)(?=(?:left|right){SIDE_WORDS}({PLACE})(?:s|es)?\b)", re.IGNORECASE)
WHOLE_SIDE = {"L": "left", "R": "right"}
SIDE_IN_SOURCE = re.compile(r"\b(left|right|both|bilateral)\b(?!\s+(?:now|away|after|before|the|it|at|early|work|home|for|to|me|my)\b)", re.IGNORECASE)


def whole_sides(text: str) -> str:
    """"L knee" and "Knee (L)" become "left knee", and "left and right knee" becomes "left knee and right knee"."""
    text = SHORT_SIDE.sub(lambda m: f"{WHOLE_SIDE[m[1] or m[2]]} ", text)
    text = SIDE_AFTER.sub(lambda m: f"{WHOLE_SIDE.get(m[2].upper(), m[2])} {m[1]}", text)
    return TWO_SIDES.sub(lambda m: f"{m[1]} {m[3]}{m[2]}", text)


def sides_written(text: str) -> set[str]:
    """"left", "right" and "both" as the text writes them. "both" counts as left and right too."""
    written = {m[1].lower() for m in SIDE_IN_SOURCE.finditer(whole_sides(text))}
    if written & {"both", "bilateral"}:
        written |= {"left", "right"}
    return written
