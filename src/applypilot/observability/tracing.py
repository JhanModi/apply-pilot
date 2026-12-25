"""A minimal tracer: records each step's name, duration and a few attributes.

It's a plain in-process recorder so the skeleton needs no extra services. Because the
pipeline only ever calls ``tracer.span(...)``, you can later send the same spans to
OpenTelemetry and a free self-hosted backend (Arize Phoenix or Langfuse) without touching
the pipeline code.
"""

import logging
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Any, Literal

from pydantic import BaseModel, Field

logger = logging.getLogger(__name__)


class SpanRecord(BaseModel):
    name: str
    duration_ms: float
    status: Literal["ok", "error"] = "ok"
    attributes: dict[str, Any] = Field(default_factory=dict)


# Called when a span starts, when it counts something, and when it ends (``ended=True``).
Watcher = Callable[[SpanRecord, bool], None]

# The span that is running right now (its name and attributes), so code deep inside a stage
# (the LLM client, say) can add token counts to it without being handed the tracer.
_current_span: ContextVar[tuple[str, dict[str, Any]] | None] = ContextVar(
    "current_span", default=None
)
_watcher: ContextVar[Watcher | None] = ContextVar("span_watcher", default=None)


@contextmanager
def watch_spans(watcher: Watcher) -> Iterator[None]:
    """Follow a run while it happens: every span inside this block is reported to ``watcher``.

    The web app shows progress this way. The watcher may raise to stop the run, except when a
    span ends: by then the work is done, and an error of its own may be on its way up.
    """
    token = _watcher.set(watcher)
    try:
        yield
    finally:
        _watcher.reset(token)


def _tell_watcher(
    name: str,
    attrs: dict[str, Any],
    duration_ms: float = 0,
    status: Literal["ok", "error"] = "ok",
    ended: bool = False,
) -> None:
    watcher = _watcher.get()
    if watcher is not None:
        span = SpanRecord(name=name, duration_ms=duration_ms, status=status, attributes=dict(attrs))
        watcher(span, ended)


def add_to_current_span(**counts: int) -> None:
    """Add counts to the running span, e.g. ``add_to_current_span(output_tokens=42)``."""
    current = _current_span.get()
    if current is None:
        return
    name, attrs = current
    for key, value in counts.items():
        attrs[key] = attrs.get(key, 0) + value
    _tell_watcher(name, attrs)


class Tracer:
    def __init__(self) -> None:
        self.spans: list[SpanRecord] = []

    @contextmanager
    def span(self, name: str, **attributes: Any) -> Iterator[dict[str, Any]]:
        """Time a block. Yields a dict you can add attributes to (counts, tokens, cost)."""
        attrs = dict(attributes)
        status: Literal["ok", "error"] = "ok"
        token = _current_span.set((name, attrs))
        start = time.perf_counter()
        try:
            _tell_watcher(name, attrs)
            yield attrs
        except Exception:
            status = "error"
            raise
        finally:
            _current_span.reset(token)
            duration_ms = round((time.perf_counter() - start) * 1000, 2)
            self.spans.append(
                SpanRecord(name=name, duration_ms=duration_ms, status=status, attributes=attrs)
            )
            logger.debug("span %-8s %8.2f ms %s", name, duration_ms, attrs)
            _tell_watcher(name, attrs, duration_ms, status, ended=True)
