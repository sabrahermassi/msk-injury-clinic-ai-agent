"""Stop a run whose page has left (Stop, or a lost connection) before its next step.

The router sets the event and the run checks it between steps, also in the tool threads, which copy the context.
"""

import threading
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar


class RunStopped(BaseException):
    """Not an Exception: the run's "a failed step goes on another way" handlers must not catch it."""


_event: ContextVar[threading.Event | None] = ContextVar("run_stopped", default=None)


@contextmanager
def stoppable(event: threading.Event | None) -> Iterator[None]:
    """check() inside raises once this event is set. With no event it never raises."""
    token = _event.set(event)
    try:
        yield
    finally:
        _event.reset(token)


def check() -> None:
    event = _event.get()
    if event is not None and event.is_set():
        raise RunStopped
