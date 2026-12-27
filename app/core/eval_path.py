import argparse
import os
from pathlib import Path


def in_eval(value: str) -> Path:
    """A command-line file, only if it is under eval/: eval tools read made-up data only."""
    real = os.path.realpath(value)
    if not real.startswith(os.path.realpath("eval") + os.sep):
        raise argparse.ArgumentTypeError(f"{value} is not in eval/")
    return Path(os.path.relpath(real))
