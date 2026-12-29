"""Finding the body parts in a long PDF's text takes time in step with its length, not with its square."""

import time

from app.semantic_search.extraction.check import all_parts


def test_the_body_parts_of_a_500_page_text_are_found_quickly() -> None:
    text = "The left knee was stiff in the morning and eased after walking for a while. " * 24_000  # 1.8 million characters
    started = time.monotonic()
    assert all_parts(text) == ["left knee"]
    assert time.monotonic() - started < 10  # it took minutes when each mention copied the text before it
