"""Time the stages of one request, for its log line.

`timed_stages()` starts collecting; `stage(name)` adds the time spent in its block.
They meet through a context variable, so the retrievers can time their own steps
without a timer passed through every call. asyncio copies the context into each
task, so concurrent requests never share timings. Outside `timed_stages()`, as in
evaluation/, `stage` only runs its block.
"""

from collections.abc import Generator
from contextlib import contextmanager
from contextvars import ContextVar
from time import perf_counter

_current: ContextVar[dict[str, float] | None] = ContextVar("stage_timings", default=None)


@contextmanager
def timed_stages() -> Generator[dict[str, float]]:
    """Yields each stage's milliseconds, filled in as the stages run."""
    timings: dict[str, float] = {}
    token = _current.set(timings)
    try:
        yield timings
    finally:
        _current.reset(token)


@contextmanager
def stage(name: str) -> Generator[None]:
    start = perf_counter()
    try:
        yield
    finally:
        timings = _current.get()
        if timings is not None:
            timings[name] = timings.get(name, 0.0) + (perf_counter() - start) * 1000
