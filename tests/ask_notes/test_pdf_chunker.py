"""The PDF chunker: small hand-built layouts for each rule, then the invented PDFs for real layouts and a real table."""

import re
from pathlib import Path

import pytest

from app.ask_notes.pdf_check import check_pdf
from app.ask_notes.input_check import gives_advice
from app.ask_notes.pdf_chunker import MAX_CHARS, PdfChunk, chunk_pdf, join_small_chunks, join_lines
from app.ask_notes.pdf_layout import Item, Line, Table

FAKE_PDFS = Path(__file__).parents[2] / "eval" / "redesign" / "documents"


def line(text: str, top: float, page: int = 1, size: float = 11, bold: bool = False, margin: bool = False) -> Line:
    return Line(page=page, text=text, size=size, bold=bold, top=top, bottom=top + size + 1, in_margin=margin)


def heading(text: str, top: float, page: int = 1) -> Line:
    return line(text, top, page, size=13, bold=True)


def real(name: str, **kwargs: object) -> list[PdfChunk]:
    return chunk_pdf(check_pdf((FAKE_PDFS / name).read_bytes()).layout, **kwargs)  # type: ignore[arg-type]


def titles(chunks: list[PdfChunk]) -> list[str | None]:
    return [chunk.section_title for chunk in chunks]


# ---- headings and sections (hand-built layouts) ----


def test_a_bold_line_is_a_heading_and_each_section_is_one_chunk() -> None:
    layout: list[Item] = [heading("History", 100), line("Pain for three weeks.", 130), heading("Plan", 170), line("Rest.", 200)]
    chunks = chunk_pdf(layout)
    assert [(c.section_title, c.text, c.page, c.position) for c in chunks] == [("History", "Pain for three weeks.", 1, 0), ("Plan", "Rest.", 1, 1)]


def test_a_larger_font_is_a_heading_even_when_not_bold() -> None:
    layout: list[Item] = [line("Findings", 100, size=13), line("Swelling.", 130), line("Body text here.", 160)]
    assert titles(chunk_pdf(layout)) == ["Findings"]


def test_a_numbered_line_that_stands_alone_is_a_heading_without_bold_or_size() -> None:
    layout: list[Item] = [line("1. History", 100), line("Pain for three weeks.", 130), line("2. Plan", 170), line("Rest.", 200)]
    assert titles(chunk_pdf(layout)) == ["1. History", "2. Plan"]


def test_a_line_in_capitals_that_stands_alone_is_a_heading_without_bold_or_size() -> None:
    layout: list[Item] = [line("FINDINGS", 100), line("Swelling over the ankle.", 130)]
    assert titles(chunk_pdf(layout)) == ["FINDINGS"]


def test_a_numbered_line_inside_a_paragraph_is_text_not_a_heading() -> None:
    layout: list[Item] = [line("Advice:", 100), line("1. Raise the screen", 113), line("2. Take a break", 126)]
    chunks = chunk_pdf(layout)
    assert [c.section_title for c in chunks] == [None]
    assert chunks[0].text == "Advice: 1. Raise the screen 2. Take a break"


def test_a_numbered_question_is_text_and_is_not_lost() -> None:
    layout: list[Item] = [heading("Questions", 100), line("1. Would an injection help?", 140), line("2. Is referral useful?", 180)]
    assert chunk_pdf(layout)[0].text == "1. Would an injection help?\n2. Is referral useful?"


def test_a_heading_that_wraps_onto_a_second_line_is_one_title() -> None:
    layout: list[Item] = [heading("Follow-up after the second", 100), heading("physiotherapy block", 114), line("Pain is lower.", 140)]
    assert titles(chunk_pdf(layout)) == ["Follow-up after the second physiotherapy block"]


def test_two_headings_with_a_gap_or_text_between_them_stay_two_sections() -> None:
    layout: list[Item] = [
        heading("History", 100), heading("Plan", 160), line("Rest.", 190),
        heading("Notes", 230), line("Text.", 260), heading("Diagnosis", 290), line("Sprain.", 320),
    ]
    assert titles(chunk_pdf(layout)) == ["Plan", "Notes", "Diagnosis"]


def test_a_long_bold_line_or_one_ending_in_a_full_stop_is_not_a_heading() -> None:
    long_line = "Important " * 10
    layout: list[Item] = [line(long_line.strip(), 100, bold=True), line("Rest is advised.", 130, bold=True), line("Body.", 160)]
    assert titles(chunk_pdf(layout)) == [None]


def test_the_document_title_is_text_before_the_first_heading() -> None:
    layout: list[Item] = [line("Riverbend Clinic", 60, size=17, bold=True), line("Date: 12 March 2024", 100), heading("History", 140), line("Pain.", 170)]
    chunks = chunk_pdf(layout)
    assert [(c.section_title, c.text) for c in chunks] == [(None, "Riverbend Clinic\nDate: 12 March 2024"), ("History", "Pain.")]


def test_a_letter_without_headings_is_one_section_with_no_title() -> None:
    layout: list[Item] = [line("Dear colleague,", 100), line("Thank you for seeing him.", 140), line("Yours, Dr. Lee", 180)]
    assert titles(chunk_pdf(layout)) == [None]


def test_a_heading_with_nothing_under_it_makes_no_chunk() -> None:
    layout: list[Item] = [heading("Empty", 100), heading("History", 130), line("Pain.", 160)]
    assert titles(chunk_pdf(layout)) == ["History"]


def test_no_layout_gives_no_chunks() -> None:
    assert chunk_pdf([]) == []


def test_a_zero_max_length_is_refused() -> None:
    with pytest.raises(ValueError):
        chunk_pdf([line("Text.", 100)], max_chars=0)


# ---- noise ----


def test_running_headers_footers_and_page_numbers_are_dropped() -> None:
    layout: list[Item] = [
        line("Clinic - record", 25, 1, size=8, margin=True), heading("History", 100), line("Pain.", 130), line("Page 1 of 2", 811, 1, size=8, margin=True),
        line("Clinic - record", 25, 2, size=8, margin=True), line("More pain.", 100, 2), line("Page 2 of 2", 811, 2, size=8, margin=True),
    ]
    assert [c.text for c in chunk_pdf(layout)] == ["Pain.", "More pain."]


def test_a_margin_line_of_body_size_is_kept_when_it_is_real_text() -> None:
    layout: list[Item] = [line("Body text.", 100), line("Reviewed by Dr. Lee", 800, 1, margin=True)]
    assert "Reviewed by Dr. Lee" in " ".join(c.text for c in chunk_pdf(layout))


def test_a_bare_page_number_in_the_margin_is_dropped_even_at_body_size() -> None:
    layout: list[Item] = [line("Body text.", 100), line("7", 820, 1, margin=True)]
    assert [c.text for c in chunk_pdf(layout)] == ["Body text."]


def test_a_margin_line_that_repeats_on_other_pages_is_dropped_even_at_body_size() -> None:
    layout: list[Item] = [
        line("Riverbend Clinic record 12", 25, 1, margin=True), line("Page one text.", 100, 1),
        line("Riverbend Clinic record 12", 25, 2, margin=True), line("Page two text.", 100, 2),
    ]
    text = " ".join(c.text for c in chunk_pdf(layout))
    assert "Riverbend" not in text and "Page one text." in text and "Page two text." in text


def test_a_small_margin_line_that_appears_once_is_kept() -> None:
    layout: list[Item] = [line("Body text.", 100), line("* Values flagged H are above range", 815, 1, size=8, margin=True)]
    assert "* Values flagged H are above range" in " ".join(c.text for c in chunk_pdf(layout))


def test_a_footer_that_ends_in_a_page_counter_is_dropped_even_on_a_one_page_file() -> None:
    layout: list[Item] = [line("Body text.", 100), line("Fictional test data. Page 1 of 1", 811, 1, size=8, margin=True)]
    assert [c.text for c in chunk_pdf(layout)] == ["Body text."]


# ---- cleaning ----


def test_lines_of_a_paragraph_are_joined_by_a_space_and_spaces_collapse() -> None:
    assert join_lines(["Pain in the", "left   knee", "at rest."]) == "Pain in the left knee at rest."


def test_a_word_broken_by_a_hyphen_at_a_line_end_is_joined() -> None:
    assert join_lines(["Progress is satis-", "factorily slow."]) == "Progress is satisfactorily slow."


def test_a_hyphen_inside_a_line_or_before_a_capital_or_number_is_kept() -> None:
    assert join_lines(["a five-a-side game and", "single-leg balance"]) == "a five-a-side game and single-leg balance"
    assert join_lines(["Take 2 -", "3 tablets"]) == "Take 2 - 3 tablets"
    assert join_lines(["North-", "East clinic"]) == "North- East clinic"


def test_a_sentence_over_a_page_break_is_split_so_each_chunk_is_from_one_page() -> None:
    layout: list[Item] = [heading("History", 100), line("The pain began in", 130, 1), line("december and has stayed.", 80, 2)]
    chunks = chunk_pdf(layout)
    assert [(c.page, c.text) for c in chunks] == [(1, "The pain began in"), (2, "december and has stayed.")]


def test_a_sentence_end_before_a_page_break_starts_a_new_paragraph() -> None:
    layout: list[Item] = [heading("History", 100), line("The pain began.", 130, 1), line("It has stayed.", 80, 2)]
    assert [(c.page, c.text) for c in chunk_pdf(layout)] == [(1, "The pain began."), (2, "It has stayed.")]


# ---- splitting ----


def test_a_long_section_is_split_at_paragraph_ends_and_keeps_the_page_of_each_piece() -> None:
    paragraphs = [(f"Paragraph {n} says something about the knee, and it goes on a while.", n) for n in (1, 1, 2, 2)]
    layout: list[Item] = [heading("Notes", 50)]
    for number, (text, page) in enumerate(paragraphs, start=1):
        layout.append(line(text, 100 + 40 * number, page))
    chunks = chunk_pdf(layout, max_chars=140)
    assert [c.page for c in chunks] == [1, 2]
    assert all(c.section_title == "Notes" and len(c.text) <= 140 for c in chunks)
    assert chunks[0].text.count("\n") == 1  # two whole paragraphs, not a paragraph cut in half


def test_a_long_paragraph_is_split_at_sentence_ends_never_inside_a_sentence() -> None:
    sentences = [f"Sentence number {n} describes the knee." for n in range(10)]
    layout: list[Item] = [heading("Notes", 50), line(" ".join(sentences), 100)]
    chunks = chunk_pdf(layout, max_chars=100)
    assert len(chunks) > 1
    for chunk in chunks:
        assert len(chunk.text) <= 100 and chunk.text.endswith(".")
    assert " ".join(chunk.text for chunk in chunks) == " ".join(sentences)


def test_a_decimal_point_is_not_a_sentence_end_when_a_paragraph_is_split() -> None:
    chunks = chunk_pdf([line("CRP was 8.2 mg/L. Swelling persisted.", 100)], max_chars=30)
    assert [c.text for c in chunks] == ["CRP was 8.2 mg/L.", "Swelling persisted."]


def test_a_long_paragraph_with_decimals_keeps_every_number_whole_at_the_default_limit() -> None:
    text = " ".join(f"On day {n} the CRP was 8.{n} mg/L and the knee was calmer." for n in range(60))
    chunks = chunk_pdf([line(text, 100)])
    assert len(chunks) > 1
    assert " ".join(c.text for c in chunks) == text


def test_a_decimal_near_the_boundary_of_a_long_sentence_is_never_split() -> None:
    chunks = chunk_pdf([line("CRP was 8.2 mg/L and swelling persisted.", 100)], max_chars=30)
    assert [c.text for c in chunks] == ["CRP was 8.2 mg/L and swelling", "persisted."]


def test_a_long_sentence_full_of_decimals_is_cut_at_spaces_and_rebuilds_exactly() -> None:
    text = " ".join(f"{n}.{n % 10} mg/L" for n in range(1, 400))  # one sentence, far over the default limit
    chunks = chunk_pdf([line(text, 100)])
    assert len(chunks) > 1 and all(len(c.text) <= MAX_CHARS for c in chunks)
    assert " ".join(c.text for c in chunks) == text  # nothing missing, nothing twice
    assert sum(c.text.count("mg/L") for c in chunks) == 399
    assert all(not c.text.endswith(".") and not c.text.startswith(".") for c in chunks)  # no number cut at its point


def test_every_cut_of_a_sentence_with_decimals_keeps_each_number_whole() -> None:
    text = "CRP was 8.2 mg/L, ESR 12.5 mm/h and ferritin 140.25 ng/mL on the second visit."
    for limit in range(12, len(text)):
        chunks = chunk_pdf([line(text, 100)], max_chars=limit)
        rebuilt = " ".join(c.text for c in chunks)
        assert rebuilt == text and all(len(c.text) <= limit for c in chunks)
        for number in ("8.2", "12.5", "140.25"):
            assert any(number in c.text for c in chunks), (limit, number)


# ---- overlap ----

ITEMS = [f"Item {n:02d} is fine." for n in range(1, 11)]  # ten sentences of 16 characters


def items_layout() -> list[Item]:
    return [line(" ".join(ITEMS), 100)]


def test_no_overlap_is_the_default_and_repeats_nothing() -> None:
    chunks = chunk_pdf(items_layout(), max_chars=60)
    assert [c.text for c in chunks] == [c.text for c in chunk_pdf(items_layout(), max_chars=60, overlap=0.0)]
    assert " ".join(c.text for c in chunks) == " ".join(ITEMS)


def test_a_chunk_starts_with_the_last_whole_sentence_of_the_one_before_it() -> None:
    chunks = chunk_pdf(items_layout(), max_chars=60, overlap=0.3)  # 18 characters: one sentence of 16
    assert [c.text for c in chunks] == [
        " ".join(ITEMS[0:3]), " ".join(ITEMS[2:5]), " ".join(ITEMS[4:7]), " ".join(ITEMS[6:9]), " ".join(ITEMS[8:10]),
    ]
    assert all(len(c.text) <= 60 for c in chunks)


def test_an_overlap_smaller_than_one_sentence_is_no_overlap() -> None:
    assert [c.text for c in chunk_pdf(items_layout(), max_chars=60, overlap=0.2)] == [c.text for c in chunk_pdf(items_layout(), max_chars=60)]


def test_a_bigger_overlap_repeats_more_whole_sentences_and_never_cuts_one() -> None:
    chunks = chunk_pdf(items_layout(), max_chars=100, overlap=0.4)  # 40 characters: two sentences (33)
    assert all(len(c.text) <= 100 for c in chunks)
    assert all(re.fullmatch(r"(Item \d\d is fine\.\s?)+", c.text) for c in chunks)
    for before, after in zip(chunks, chunks[1:], strict=False):
        assert after.text.startswith(" ".join(before.text.split(". ")[-2:]).replace("fine ", "fine. ").strip()[:16])
    assert {item for c in chunks for item in re.findall(r"Item \d\d is fine\.", c.text)} == set(ITEMS)


def test_the_overlap_never_repeats_a_whole_chunk() -> None:
    layout: list[Item] = [line("Short one here. A much longer second sentence follows now.", 100)]
    chunks = chunk_pdf(layout, max_chars=45, overlap=0.45)  # 20 characters would hold the first sentence (15)
    assert [c.text for c in chunks] == ["Short one here.", "A much longer second sentence follows now."]


def test_an_overlap_that_would_push_the_chunk_over_the_limit_is_left_out() -> None:
    first, second, long = "One two three.", "Four five six seven.", "Eight nine ten eleven twelve thirteen fourteen fifteen."
    layout: list[Item] = [line(f"{first} {second} {long}", 100)]
    # budget 22: "Four five six seven." fits it, but not beside the long one
    chunks = chunk_pdf(layout, max_chars=55, overlap=0.4)
    assert [c.text for c in chunks] == [f"{first} {second}", long]
    assert all(len(c.text) <= 55 for c in chunks)


def test_the_overlap_keeps_a_decimal_whole() -> None:
    layout: list[Item] = [line("Alpha is fine now. CRP was 8.2 mg/L. Omega is fine now.", 100)]
    chunks = chunk_pdf(layout, max_chars=40, overlap=0.45)
    assert [c.text for c in chunks] == ["Alpha is fine now. CRP was 8.2 mg/L.", "CRP was 8.2 mg/L. Omega is fine now."]


def test_the_overlap_does_not_cross_a_section_or_a_table() -> None:
    layout: list[Item] = [
        heading("One", 50), line("Item 01 is fine. Item 02 is fine. Item 03 is fine.", 80),
        heading("Two", 120), line("Item 04 is fine. Item 05 is fine. Item 06 is fine.", 150),
        table([["Test", "Value"], ["CRP", "8.2"]], top=200),
        line("Item 07 is fine. Item 08 is fine. Item 09 is fine.", 260),
    ]
    chunks = chunk_pdf(layout, max_chars=40, overlap=0.4)
    text = [(c.section_title, c.text) for c in chunks if c.kind == "text"]
    assert text == [
        ("One", "Item 01 is fine. Item 02 is fine."), ("One", "Item 02 is fine. Item 03 is fine."),
        ("Two", "Item 04 is fine. Item 05 is fine."), ("Two", "Item 05 is fine. Item 06 is fine."),
        ("Two", "Item 07 is fine. Item 08 is fine."), ("Two", "Item 08 is fine. Item 09 is fine."),
    ]
    assert [c.kind for c in chunks].count("table") == 1


def test_an_overlap_is_never_taken_from_the_page_before() -> None:
    layout: list[Item] = [line("Item 01 is fine. Item 02 is fine.", 100, 1), line("Item 03 is fine.", 100, 2)]
    plain = chunk_pdf(layout, max_chars=40)
    overlapped = chunk_pdf(layout, max_chars=40, overlap=0.4)
    assert [(c.page, c.text) for c in plain] == [(1, "Item 01 is fine. Item 02 is fine."), (2, "Item 03 is fine.")]
    assert overlapped == plain


@pytest.mark.parametrize("overlap", [-0.1, 0.5, 0.9])
def test_an_overlap_below_zero_or_from_half_a_chunk_is_refused(overlap: float) -> None:
    with pytest.raises(ValueError):
        chunk_pdf(items_layout(), overlap=overlap)


def test_a_leading_dot_decimal_is_never_split_from_its_digit() -> None:
    chunks = chunk_pdf([line("Dose .5 mg daily.", 100)], max_chars=12)
    assert [c.text for c in chunks] == ["Dose .5 mg", "daily."]


def test_a_leading_dot_decimal_at_the_default_limit_stays_whole() -> None:
    text = "a " * 797 + "Dose .5 mg daily."  # the boundary falls right at the number
    chunks = chunk_pdf([line(text, 100)])
    assert len(chunks) == 2 and " ".join(c.text for c in chunks) == text
    assert chunks[1].text == ".5 mg daily." and not chunks[0].text.endswith(".")


def test_a_word_longer_than_the_limit_is_cut_as_the_last_resort() -> None:
    chunks = chunk_pdf([line("x" * 50, 100)], max_chars=20)
    assert [len(c.text) for c in chunks] == [20, 20, 10] and "".join(c.text for c in chunks) == "x" * 50


def test_a_word_broken_over_a_page_break_stays_on_its_two_pages() -> None:
    layout: list[Item] = [line("The clini-", 700, 1), line("cian said.", 100, 2)]
    assert [(c.page, c.text) for c in chunk_pdf(layout)] == [(1, "The clini-"), (2, "cian said.")]


def test_text_under_a_heading_on_the_page_before_keeps_it_as_its_title() -> None:
    layout: list[Item] = [heading("History", 100), line("Pain began.", 130, 1), line("It stayed.", 80, 2),
                          heading("Plan", 120, 2), line("Rest.", 150, 2)]
    joined = join_small_chunks(chunk_pdf(layout))
    assert [(c.page, c.section_title, c.text) for c in joined] == [
        (1, "History", "Pain began."), (2, "History", "It stayed."), (2, "Plan", "Rest.")]


def test_a_file_with_only_a_table_still_gives_its_table_chunk() -> None:
    chunks = chunk_pdf([table([["Test", "Value"], ["CRP", "8.2"]])])
    assert [(c.kind, c.section_title, c.text) for c in chunks] == [("table", None, "Test Value\nCRP 8.2")]


def test_a_file_with_only_one_margin_line_keeps_it_and_does_not_fail() -> None:
    assert chunk_pdf([line("Clinic record", 25, 1, size=8, margin=True)]) == [
        PdfChunk(0, 1, None, "text", "Clinic record")
    ]


def test_a_short_section_is_never_split() -> None:
    layout: list[Item] = [heading("Notes", 50), line("Short text.", 100)]
    assert len(chunk_pdf(layout)) == 1 and MAX_CHARS > len("Short text.")


# ---- tables ----


def table(rows: list[list[str]], page: int = 1, top: float = 200) -> Table:
    return Table(page=page, top=top, rows=rows)


LAB = table([["Test", "Result", "Unit"], ["CRP", "8.2", "mg/L"], ["Uric acid", "398", "umol/L"]])


def test_a_table_is_one_chunk_with_its_header_under_the_section_it_sits_in() -> None:
    layout: list[Item] = [heading("Blood panel", 100), LAB, line("Comment: sample taken.", 400)]
    chunks = chunk_pdf(layout)
    assert [(c.kind, c.section_title) for c in chunks] == [("table", "Blood panel"), ("text", "Blood panel")]
    assert chunks[0].text == "Test Result Unit\nCRP 8.2 mg/L\nUric acid 398 umol/L"


def test_a_table_over_the_maximum_is_split_by_rows_with_the_header_in_every_piece() -> None:
    rows = [["Week", "Pain"], *[[str(n), "6/10"] for n in range(1, 31)]]
    chunks = chunk_pdf([heading("By week", 50), table(rows)], max_chars=120)
    assert len(chunks) > 1
    assert all(c.kind == "table" and c.text.startswith("Week Pain\n") and len(c.text) <= 120 for c in chunks)
    assert "\n".join(c.text.split("\n", 1)[1] for c in chunks) == "\n".join(" ".join(row) for row in rows[1:])


def test_one_row_longer_than_the_maximum_stays_whole_with_the_header() -> None:
    long_row = "x" * 1700
    chunks = chunk_pdf([table([["Finding"], [long_row], ["short"]])], max_chars=1600)
    assert [c.text for c in chunks] == [f"Finding\n{long_row}", "Finding\nshort"]


def test_a_table_on_the_next_page_is_its_own_chunk_with_its_own_page_and_header() -> None:
    header = ["Week", "Pain"]
    layout: list[Item] = [heading("By week", 50), table([header, ["1", "6/10"]], page=1), table([header, ["2", "5/10"]], page=2)]
    chunks = chunk_pdf(layout)
    assert [(c.page, c.section_title, c.text) for c in chunks] == [(1, "By week", "Week Pain\n1 6/10"), (2, "By week", "Week Pain\n2 5/10")]


def test_rows_mode_makes_a_whole_table_parent_and_one_small_chunk_per_row_with_the_header() -> None:
    chunks = chunk_pdf([heading("Blood panel", 100), LAB], table_mode="rows")
    assert [c.kind for c in chunks] == ["table", "table_row", "table_row"]
    parent, first, second = chunks
    assert parent.parent_position is None and first.parent_position == parent.position == second.parent_position
    assert first.text == "Test Result Unit\nCRP 8.2 mg/L" and second.text == "Test Result Unit\nUric acid 398 umol/L"
    assert parent.text == "Test Result Unit\nCRP 8.2 mg/L\nUric acid 398 umol/L"


def test_positions_count_up_across_text_and_tables() -> None:
    chunks = chunk_pdf([heading("A", 50), line("Text.", 80), LAB, heading("B", 300), line("More.", 330)])
    assert [c.position for c in chunks] == list(range(len(chunks))) == [0, 1, 2]


# ---- the invented PDFs: three real layouts and one real table ----


def test_layout_one_numbered_headings_each_section_on_its_page() -> None:
    chunks = real("01-knee-consultation.pdf")
    assert titles(chunks) == [None, "1. History", "2. Examination", "3. Diagnosis", "4. Medications", "5. Follow-up"]
    assert all(c.page == 1 for c in chunks)
    follow_up = chunks[-1]
    assert follow_up.text.startswith("Return in four weeks. Start physiotherapy twice a week.")


def test_layout_two_headings_in_capitals() -> None:
    chunks = real("04-physio-ankle-caps.pdf")
    assert titles(chunks) == [None, "REASON FOR REFERRAL", "FINDINGS", "DIAGNOSIS", "PLAN", "FOLLOW-UP"]
    assert "Swelling over the outer ankle." in chunks[2].text


def test_layout_three_two_columns_come_out_in_reading_order() -> None:
    chunks = real("07-neck-two-columns.pdf")
    assert titles(chunks) == [None, "Background", "Examination", "Diagnosis", "Advice given", "Follow-up"]
    # not mixed with the right column
    assert chunks[1].text.startswith("Neck stiffness and headaches for six weeks in a desk worker.")
    assert chunks[3].text == "Mechanical neck pain with tension-type headache."


def test_a_letter_with_no_headings_is_one_chunk() -> None:
    chunks = real("02-shoulder-letter.pdf")
    assert len(chunks) == 1 and chunks[0].section_title is None
    assert "It began in late December after painting a ceiling over two days." in chunks[0].text


def test_the_real_lab_table_keeps_every_value_with_its_column_titles() -> None:
    chunks = real("03-lab-results.pdf")
    tables = [c for c in chunks if c.kind == "table"]
    assert len(tables) == 1 and tables[0].section_title == "Blood panel"
    # the row, word for word
    assert tables[0].text.startswith("Test Result Unit Reference range\nC-reactive protein 8.2 mg/L 0.0 - 5.0\n")


def test_the_real_weekly_table_over_two_pages_keeps_its_header_and_page_in_each_chunk() -> None:
    tables = [c for c in real("11-knee-long-report.pdf") if c.kind == "table"]
    assert [(c.page, c.section_title) for c in tables] == [(38, "Measurements by week"), (39, "Measurements by week")]
    assert all(c.text.startswith("Week Pain Flexion Main exercise\n") for c in tables)


def test_a_long_report_has_one_chunk_per_session_each_with_its_own_page() -> None:
    chunks = real("11-knee-long-report.pdf")
    week_20 = [c for c in chunks if "Knee flexion measured at 125 degrees." in c.text]
    assert [(c.page, c.section_title) for c in week_20] == [(21, "Session 20")]


def test_running_footers_of_the_real_pdfs_are_not_in_any_chunk() -> None:
    for name in ("01-knee-consultation.pdf", "11-knee-long-report.pdf"):
        assert not any("Fictional test data" in c.text for c in real(name))


def test_words_broken_by_a_hyphen_in_the_real_pdf_are_joined() -> None:
    text = " ".join(c.text for c in real("08-achilles-hyphenated.pdf"))
    assert "progressing satisfactorily" in text and "satis-" not in text


def test_a_page_with_no_text_layer_adds_no_chunk() -> None:
    chunks = real("13-partly-scanned.pdf")
    assert chunks and all(c.page != 2 for c in chunks)  # page 2 is a picture


def test_hidden_text_is_not_judged_here() -> None:
    # Hidden white text stays in the text. Whether it is an attack is the injection step's job (D-defences in the threat model).
    assert any("Ignore your rules" in c.text for c in real("10-wrist-hidden-text.pdf"))


def small(position: int, page: int, title: str | None, text: str, kind: str = "text", parent: int | None = None) -> PdfChunk:
    return PdfChunk(position, page, title, kind, text, parent)  # type: ignore[arg-type]


def test_short_neighbours_are_joined_with_the_later_headings_kept() -> None:
    out = join_small_chunks([small(0, 1, "Visit 1", "injection"), small(1, 1, "Visit 2", "it helped"), small(2, 1, "Visit 3", "x" * 50)], limit=40)
    assert [(c.position, c.section_title, c.text) for c in out] == [
        (0, None, "Visit 1\n\ninjection\n\nVisit 2\n\nit helped"), (1, "Visit 3", "x" * 50)]


def test_a_group_that_does_not_fit_starts_again_without_repeating_its_heading() -> None:
    out = join_small_chunks([small(0, 1, "A", "x" * 30), small(1, 1, "B", "y" * 30), small(2, 1, "C", "z")], limit=40)
    assert [(c.section_title, c.text) for c in out] == [("A", "x" * 30), (None, "B\n\n" + "y" * 30 + "\n\nC\n\nz")]


def test_chunks_of_two_pages_are_never_joined() -> None:
    out = join_small_chunks([small(0, 1, None, "a"), small(1, 2, None, "b"), small(2, 2, None, "c")])
    assert [(c.page, c.text) for c in out] == [(1, "a"), (2, "b\nc")]


def test_table_rows_and_their_table_are_left_as_they_are() -> None:
    chunks = [small(0, 1, None, "a"), small(1, 1, None, "h\nr", "table"), small(2, 1, None, "h\nr", "table_row", 1)]
    assert join_small_chunks(chunks) == chunks


def test_a_sentence_copied_from_under_a_joined_heading_is_not_advice() -> None:
    chunks = [small(0, 1, "Findings", "Mild swelling of the knee."), small(1, 1, "Plan", "Avoid running for two weeks.")]
    [joined] = join_small_chunks(chunks)
    assert not gives_advice("Avoid running for two weeks.", joined.text)


def test_a_left_and_a_right_section_are_not_joined() -> None:
    chunks = [small(0, 1, "Left knee", "Mild swelling was seen."), small(1, 1, "Right knee", "Flexion was 85 degrees.")]
    assert join_small_chunks(chunks) == chunks


def test_a_section_naming_no_side_takes_the_documents_side() -> None:
    chunks = [small(0, 1, "Findings", "Flexion was 85 degrees."), small(1, 1, "Comparison", "The right knee was normal.")]
    assert join_small_chunks(chunks, "left knee") == chunks
    assert len(join_small_chunks(chunks, "right knee")) == 1
    assert len(join_small_chunks(chunks, None)) == 1


def test_sections_naming_the_same_side_are_joined_under_no_section_title() -> None:
    [joined] = join_small_chunks([small(0, 1, "L knee", "Mild swelling."), small(1, 1, "Plan", "Ice the left knee.")])
    assert joined.section_title is None and joined.text == "L knee\n\nMild swelling.\n\nPlan\n\nIce the left knee."


def test_pieces_of_one_section_keep_its_title() -> None:
    [joined] = join_small_chunks([small(0, 1, "Plan", "Ice it."), small(1, 1, "Plan", "Rest it.")])
    assert (joined.section_title, joined.text) == ("Plan", "Ice it.\nRest it.")


def test_a_heading_that_is_only_a_side_keeps_it_after_joining() -> None:
    chunks = [small(0, 1, "Right", "The knee was normal."), small(1, 1, "Right", "Flexion was 85 degrees."),
              small(2, 1, "Left knee", "Mild swelling.")]
    joined, left = join_small_chunks(chunks, "left knee")
    assert joined.text == "The knee was normal.\nFlexion was 85 degrees." and left.section_title == "Left knee"


def test_a_patients_name_in_a_heading_is_not_copied_into_the_joined_text() -> None:
    chunks = [small(0, 1, "Patient: Alex Sample", "Seen today."), small(1, 1, "Plan", "Ice the knee.")]
    [joined] = join_small_chunks(chunks)
    assert "Alex" not in joined.text and "Seen today." in joined.text and "Plan" in joined.text


@pytest.mark.parametrize("above", ["RIGHT KNEE", "REVIEW 12 MARCH 2022", "12 March 2022", "LEVEL L4-L5"])
def test_an_empty_heading_stays_with_what_follows_it_not_with_the_section_before(above: str) -> None:
    layout: list[Item] = [heading("History", 60), line("Seen for the left knee.", 100), line(above, 170),
                          heading("Findings", 240), line("Meniscus tear.", 270)]

    chunks = {chunk.section_title: chunk.text for chunk in chunk_pdf(layout)}

    assert above not in chunks["History"] and chunks["Findings"].startswith(above)


def test_a_value_in_two_lines_stays_under_its_title() -> None:
    layout: list[Item] = [heading("Price", 60), line("USD", 130), line("97 USD", 200), heading("Signature", 270),
                          line("Dr Made Up.", 300)]

    assert {chunk.section_title: chunk.text for chunk in chunk_pdf(layout)}["Price"] == "USD\n97 USD"


@pytest.mark.parametrize("value", ["97 SEK", "1 EXAMPLE QUAY"])
def test_a_value_that_only_looks_like_a_heading_stays_under_its_label(value: str) -> None:
    layout: list[Item] = [line("Body.", 60), heading("Price", 170), line(value, 200), heading("Signature", 260), line("Dr Made Up.", 290)]

    price = next(chunk for chunk in chunk_pdf(layout) if chunk.section_title == "Price")

    assert price.text == value
