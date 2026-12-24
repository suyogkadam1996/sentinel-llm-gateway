"""Tracing: writes down each step of a request and how long it took.

HOW TO USE IT
    with step("find saved answer") as note:
        ...
        note("hit")

The steps of one request are kept together by a ContextVar: a variable that has a separate
value for each request, even when many requests run at the same time.
"""

import time
from contextlib import contextmanager
from contextvars import ContextVar

AI = "ask "  # names of steps that wait for an AI's answer start with this


class Trace:
    def __init__(self, clock=time.perf_counter):
        self._clock = clock
        self._start = clock()
        self.steps: list[dict] = []

    def now(self) -> float:
        """Milliseconds since the request arrived."""
        return round((self._clock() - self._start) * 1000, 1)

    def overhead(self, total: float) -> float:
        """The time Sentinel itself added: everything except waiting for the AI's answer."""
        waiting = sum(s["ms"] for s in self.steps if s["name"].startswith(AI))
        return round(max(total - waiting, 0), 1)


_current: ContextVar[Trace | None] = ContextVar("trace", default=None)


def begin() -> Trace:
    """Start a new trace for this request."""
    trace = Trace()
    _current.set(trace)
    return trace


@contextmanager
def step(name: str):
    """Measure one step. Does nothing when no trace was started (in tests of single parts)."""
    trace = _current.get()
    record = {"name": name, "start": trace.now() if trace else 0, "ms": 0, "note": ""}
    if trace:
        trace.steps.append(record)  # added at the start, so steps stay in order

    def note(text):
        record["note"] = str(text)

    try:
        yield note
    except BaseException as problem:
        record["note"] = record["note"] or type(problem).__name__
        raise
    finally:
        if trace:
            record["ms"] = round(trace.now() - record["start"], 1)
