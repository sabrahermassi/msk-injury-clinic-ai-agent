"""The quote-support pairs: only a model can catch the wrong ones, and the count keeps right and wrong apart. No model is called."""

from collections import Counter
from collections.abc import Callable

import pytest

from app.ask_notes.agrees import other_side_only, unsupported
from app.ask_notes.evaluation import quote_support as support
from app.ask_notes.input_check import gives_advice
from app.ask_notes.retrieve import RetrievedChunk
from app.rag_evals.judge import Verdict


def test_half_of_the_30_pairs_are_wrong() -> None:
    pairs = support.load_pairs()
    assert len({p.id for p in pairs}) == 30
    assert Counter(p.kind for p in pairs) == {"right": 15, "negation": 8, "words": 7}


@pytest.mark.parametrize("pair", support.load_pairs(), ids=lambda p: p.id)
def test_the_code_checks_pass_every_pair(pair: support.Pair) -> None:
    assert unsupported(pair.answer, pair.quote) == []
    assert other_side_only(pair.question, pair.quote) == []
    assert not gives_advice(pair.answer, pair.quote)


def test_the_judge_sees_only_the_quote(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[list[str]] = []

    def judged(question: str, chunks: list[RetrievedChunk], answer: str, model: str | None = None,
               on_invalid: Callable[[str], None] | None = None) -> Verdict:
        seen.append([c.text for c in chunks])
        return Verdict(faithful=False, relevant=True)

    monkeypatch.setattr(support, "judge", judged)
    pair = support.load_pairs()[0]
    row = support.check(pair, "judge-model")
    assert seen == [[pair.quote]]
    assert row.faithful is False


def test_an_invalid_reply_is_neither_caught_nor_stopped() -> None:
    def row(kind: str, faithful: bool | None, seconds: float) -> support.Row:
        return support.Row(id="x", kind=kind, faithful=faithful, seconds=seconds)

    summary = support.summarise([row("right", False, 1), row("right", None, 2), row("negation", False, 3),
                                 row("words", True, 4), row("words", None, 9)], "judge-model")
    assert (summary.caught, summary.wrong, summary.wrongly_stopped, summary.right) == (1, 3, 1, 2)
    assert (summary.invalid_wrong, summary.invalid_right) == (1, 1)
    assert (summary.caught_negation, summary.caught_words) == ("1/1", "0/2")
    assert (summary.median_seconds, summary.slowest_seconds) == (3, 9)
