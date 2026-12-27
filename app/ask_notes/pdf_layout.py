"""What a PDF page looks like, not only what it says: lines with their font and position, and tables with their rows.

The chunker (pdf_chunker.py) finds headings from this: a heading is a short line in bold or in a larger font. It is read
in the same pass as the text check, inside the same child process (pdf_check.py), so the time limit and the parser
defence cover it too. This file only reads; it makes no decision about sections. Nothing here logs the text.
"""

from collections import Counter
from dataclasses import dataclass
from typing import Any

from app.ask_notes.sides import sides_written

MARGIN = 0.07  # the top and bottom 7% of a page hold running headers, footers and page numbers
MIN_GAP = 8.0  # points of empty space between two columns of text
WORD_GAP = 0.15  # a space between two words is wider than this share of the font size
COLUMN_BAND = (0.35, 0.65)  # the gap between two columns sits in the middle of the page
MIN_SIDE = 0.15  # each side of the gap holds at least this share of the page's characters
# Beside full-width lines, columns are prose: a form's short values are not a second column, and must stay on their label's row.
MIN_COLUMN_LINE = 0.25  # a column's usual line is at least this share of the page's width
MAX_ACROSS = 0.3  # full-width lines hold at most this share of the page's characters
# "Patient: ... Date: ..." on one row is one line. A longer value is a sentence in a column, so it is left in its column.
VALUE_WORDS = 5
ALIGNED_X = 2.0  # points: two lines that start this close start in the same column
# Prose wraps onto a line starting in lower case; a table's cells don't. Each column needs this share of such line ends.
WRAPPED = 0.3
# A table's cells can wrap too, but they start on the same rows on both sides: this many, and this share of all the starts.
ALIGNED_ROWS = 2
ALIGNED_SHARE = 0.6


@dataclass(frozen=True)
class Line:
    page: int  # from 1
    text: str
    size: float  # the font size in points
    bold: bool  # every character of the line is in a bold font
    top: float
    bottom: float
    in_margin: bool  # in the top or bottom margin of the page


@dataclass(frozen=True)
class Table:
    page: int
    top: float
    rows: list[list[str]]  # row 0 is the header row; an empty cell is ""


Item = Line | Table


def column_gap(chars: list[dict[str, Any]], width: float) -> float | None:
    """The x position of the gap between two columns of text, or None when the page has one column.

    A gap counts when no character on the page covers a band of at least MIN_GAP points in the middle of the page,
    and both sides hold real text. A line that crosses the middle (a title across the page) means no gap.
    """
    if not chars:
        return None
    covered = sorted((char["x0"], char["x1"]) for char in chars)
    low, high = width * COLUMN_BAND[0], width * COLUMN_BAND[1]
    edge = low
    for start, end in covered:
        if start - edge >= MIN_GAP and start <= high:
            middle = float((edge + start) / 2)
            left = sum(1 for char in chars if char["x1"] <= middle)
            right = sum(1 for char in chars if char["x0"] >= middle)
            if min(left, right) >= MIN_SIDE * len(chars):
                return middle
        edge = max(edge, end)
        if edge > high:
            break
    return None


def rows_of(chars: list[dict[str, Any]]) -> list[list[dict[str, Any]]]:
    """The characters grouped into rows, top to bottom, each row left to right."""
    rows: list[list[dict[str, Any]]] = []
    for char in sorted(chars, key=lambda char: char["top"]):
        if rows and char["top"] - rows[-1][0]["top"] < char["size"] / 2:
            rows[-1].append(char)
        else:
            rows.append([char])
    return [sorted(row, key=lambda char: char["x0"]) for row in rows]


def runs_of(row: list[dict[str, Any]]) -> list[list[dict[str, Any]]]:
    """A row cut at every space wide enough to be the gap between two columns."""
    runs = [[row[0]]]
    for char in row[1:]:
        if char["x0"] - runs[-1][-1]["x1"] >= MIN_GAP:
            runs.append([char])
        else:
            runs[-1].append(char)
    return runs


def text_of(run: list[dict[str, Any]]) -> str:
    """A run's words. The space characters are already dropped, so a space is put back where two letters stand apart."""
    text = run[0]["text"]
    for before, char in zip(run, run[1:], strict=False):
        text += (" " if char["x0"] - before["x1"] > char["size"] * WORD_GAP else "") + char["text"]
    return str(text)


def label_of(run: list[dict[str, Any]]) -> str | None:
    """The label of a short "Label: value" field, or None when the run is not one. "Left knee:" is a column's heading."""
    label, colon, value = text_of(run).partition(":")
    return label.casefold() if colon and 2 <= len(label) <= 30 and 1 <= len(value.split()) <= VALUE_WORDS else None


def crosses_middle(row: list[dict[str, Any]], width: float) -> bool:
    return any(run[0]["x0"] < width / 2 < run[-1]["x1"] for run in runs_of(row))


def header_fields(rows: list[list[dict[str, Any]]], width: float) -> list[list[dict[str, Any]]]:
    """The rows of two or more labelled fields above the column text, like a page header: they are read across. The column
    text starts at the first other row on one side of the middle that has two parts, follows a field row or names a side
    (a column's heading, "Left knee"). A letterhead above the fields is neither. None when a row holds one label twice, or
    when a line above the fields starts where their second field does: that is the right column's heading."""
    found: list[list[dict[str, Any]]] = []
    above: list[float] = []
    for row in rows:
        runs = runs_of(row)
        labels = [label_of(run) for run in runs]
        if len(labels) > 1 and None not in labels:
            if len(set(labels)) < len(labels) or any(abs(run[0]["x0"] - x) <= ALIGNED_X for run in runs[1:] for x in above):
                return []
            found.append(row)
        elif None in labels and not crosses_middle(row, width) and (
            len(labels) > 1 or found or sides_written(" ".join(text_of(run) for run in runs))
        ):
            break
        elif labels == [None] and not found:
            above.append(row[0]["x0"])
    return found


def is_prose(lines: list[str]) -> bool:
    """Whether one side of a page reads as running text, not as the cells of a table."""
    wraps = sum(not line.endswith((".", "?", "!", ":")) and after[:1].islower() for line, after in zip(lines, lines[1:], strict=False))
    return wraps > 0 and wraps >= WRAPPED * (len(lines) - 1)


def starts_together(pairs: list[tuple[str, str]]) -> bool:
    """Whether new entries keep starting on the same rows on both sides, as a table's rows do."""
    starts = [(bool(left) and not left[0].islower(), bool(right) and not right[0].islower()) for left, right in pairs]
    both = sum(left and right for left, right in starts)
    return both >= ALIGNED_ROWS and both >= ALIGNED_SHARE * max(sum(left for left, _ in starts), sum(right for _, right in starts))


def split_around_full_width(chars: list[dict[str, Any]], width: float) -> tuple[float, list[list[dict[str, Any]]]] | None:
    """For a page where column_gap found nothing: the gap between two columns and the rows that run across it (a signature,
    a title, a row of labelled fields). None when what is left is not two columns of prose."""
    across: list[list[dict[str, Any]]] = []
    beside: list[list[dict[str, Any]]] = []
    rows = rows_of(chars)
    fields = header_fields(rows, width)
    for row in rows:
        (across if crosses_middle(row, width) or row in fields else beside).append(row)
    rest = [char for row in beside for char in row]
    split = column_gap(rest, width)
    if split is None or sum(len(row) for row in across) > MAX_ACROSS * len(chars):
        return None
    sides = [
        [[char for char in row if (char["x1"] <= split if left_side else char["x0"] >= split)] for row in beside] for left_side in (True, False)
    ]
    for parts in sides:
        lengths = sorted(part[-1]["x1"] - part[0]["x0"] for part in parts if part)
        if not lengths or lengths[len(lengths) // 2] < MIN_COLUMN_LINE * width:
            return None
        if not is_prose([text_of(part) for part in parts if part]):
            return None
    pairs = [(text_of(left) if left else "", text_of(right) if right else "") for left, right in zip(*sides, strict=True)]
    return None if starts_together(pairs) else (split, across)


def lines_of(page: Any, number: int, height: float) -> list[Line]:
    """The text lines of a page (or of part of it), top to bottom."""
    lines = []
    for raw in page.extract_text_lines(return_chars=True):
        text = raw["text"].strip()
        letters = [char for char in raw["chars"] if char["text"].strip()]
        if not text or not letters:
            continue
        sizes = Counter(round(char["size"], 1) for char in letters)
        lines.append(
            Line(
                page=number,
                text=text,
                size=sizes.most_common(1)[0][0],
                bold=all("bold" in char["fontname"].lower() for char in letters),
                top=float(raw["top"]),
                bottom=float(raw["bottom"]),
                in_margin=raw["top"] < height * MARGIN or raw["bottom"] > height * (1 - MARGIN),
            )
        )
    return lines


def clean_cell(cell: str | None) -> str:
    return " ".join((cell or "").split())


def read_page(page: Any, number: int) -> list[Item]:
    """The lines and tables of one page in reading order: two columns are read left, then right."""
    height = float(page.height)
    tables = []
    for found in page.find_tables():
        rows = [[clean_cell(cell) for cell in row] for row in found.extract()]
        rows = [row for row in rows if any(row)]
        if rows:
            tables.append((found.bbox, Table(page=number, top=float(found.bbox[1]), rows=rows)))

    def outside_tables(obj: dict[str, Any]) -> bool:  # a table's text is its rows, not lines
        if obj.get("object_type") != "char":
            return True
        centre_x, centre_y = (obj["x0"] + obj["x1"]) / 2, (obj["top"] + obj["bottom"]) / 2
        return not any(box[0] <= centre_x <= box[2] and box[1] <= centre_y <= box[3] for box, _ in tables)

    body = page.filter(outside_tables)
    body_chars = [
        char for char in body.chars if char["text"].strip() and height * MARGIN <= char["top"] and char["bottom"] <= height * (1 - MARGIN)
    ]
    split = column_gap(body_chars, float(page.width))
    full_width: list[list[dict[str, Any]]] = []
    if split is None:
        found_around = split_around_full_width(body_chars, float(page.width))
        if found_around is not None:
            split, full_width = found_around
    else:
        full_width = header_fields(rows_of(body_chars), float(page.width))
    items: list[Item]
    if split is None:
        items = [*lines_of(body, number, height), *(table for _, table in tables)]
        items.sort(key=lambda item: item.top)
        return items

    def in_margin(obj: dict[str, Any]) -> bool:
        return bool(obj["top"] < height * MARGIN or obj["bottom"] > height * (1 - MARGIN))

    # A table or a line across both columns ends a band: a band is read left, then right, then what ended it.
    # Text beside a table falls in the band that starts at the table's top, so it is read after the table and never lost.
    across = [entry for entry in tables if entry[0][0] < split < entry[0][2]]
    taken = {char["top"] for row in full_width for char in row}
    breaks: list[tuple[float, list[Item]]] = [(box[1], [table]) for box, table in across]
    # Each side of the page is read once and its lines dealt into the bands: reading it again per band passed the time limit.
    def rows_across(obj: dict[str, Any]) -> bool:
        return obj.get("object_type") != "char" or obj["top"] in taken

    breaks += [(line.top, [line]) for line in (lines_of(body.filter(rows_across), number, height) if taken else [])]

    def on_left(obj: dict[str, Any]) -> bool:  # header and footer lines span the page: the left column reads them whole
        return obj.get("object_type") != "char" or (obj["top"] not in taken and (in_margin(obj) or obj["x1"] <= split + 0.5))

    def on_right(obj: dict[str, Any]) -> bool:
        return obj.get("object_type") != "char" or (obj["top"] not in taken and not in_margin(obj) and obj["x0"] >= split - 0.5)

    left_lines = lines_of(body.filter(on_left), number, height)
    right_lines = lines_of(body.filter(on_right), number, height)
    bands: list[tuple[float, float, list[Item]]] = []
    low = -1.0
    for top, after in sorted(breaks, key=lambda entry: entry[0]):
        bands.append((low, top, after))
        low = top
    bands.append((low, height + 1, []))
    items = []
    for low, high, after in bands:

        # A table in one column is read with that column, at its place among the column's lines.
        inside = [(box, table) for box, table in tables if (box, table) not in across and low - 0.5 <= box[1] < high - 0.5]
        left_tables = [table for box, table in inside if (box[0] + box[2]) / 2 < split]
        right_tables = [table for box, table in inside if (box[0] + box[2]) / 2 >= split]
        left_items: list[Item] = [*(line for line in left_lines if low - 0.5 <= line.top < high - 0.5), *left_tables]
        right_items: list[Item] = [*(line for line in right_lines if low - 0.5 <= line.top < high - 0.5), *right_tables]
        left_items.sort(key=lambda item: item.top)
        right_items.sort(key=lambda item: item.top)
        items += [*left_items, *right_items]
        items += after
    return items
