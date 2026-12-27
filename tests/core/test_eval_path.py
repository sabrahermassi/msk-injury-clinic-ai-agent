import argparse
from pathlib import Path

import pytest

from app.core.eval_path import in_eval


def test_a_file_in_eval_is_taken() -> None:
    assert in_eval("eval/truth/questions.json") == Path("eval/truth/questions.json")


@pytest.mark.parametrize("value", ["README.md", "eval/../README.md", "/etc/hosts", "eval-other/questions.json"])
def test_a_file_outside_eval_is_refused(value: str) -> None:
    with pytest.raises(argparse.ArgumentTypeError):
        in_eval(value)
