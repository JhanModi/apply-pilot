"""A minimal tracer: records each step's name, duration and a few attributes.

It's a plain in-process recorder so the skeleton needs no extra services. Because the
pipeline only ever calls ``tracer.span(...)``, you can later send the same spans to
OpenTelemetry and a free self-hosted backend (Arize Phoenix or Langfuse) without touching
the pipeline code.
"""

import logging
import time
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Any, Literal

from pydantic import BaseModel, Field

logger = logging.getLogger(__name__)

# The attributes of the span that is running right now, so code deep inside a stage (the LLM
# client, say) can add token counts to it without being handed the tracer.
_current_span: ContextVar[dict[str, Any] | None] = ContextVar("current_span", default=None)


def add_to_current_span(**counts: int) -> None:
    """Add counts to the running span, e.g. ``add_to_current_span(output_tokens=42)``."""
    attrs = _current_span.get()
    if attrs is None:
        return
    for key, value in counts.items():
        attrs[key] = attrs.get(key, 0) + value


class SpanRecord(BaseModel):
    name: str
    duration_ms: float
    status: Literal["ok", "error"] = "ok"
    attributes: dict[str, Any] = Field(default_factory=dict)


class Tracer:
    def __init__(self) -> None:
        self.spans: list[SpanRecord] = []

    @contextmanager
    def span(self, name: str, **attributes: Any) -> Iterator[dict[str, Any]]:
        """Time a block. Yields a dict you can add attributes to (counts, tokens, cost)."""
        attrs = dict(attributes)
        status: Literal["ok", "error"] = "ok"
        token = _current_span.set(attrs)
        start = time.perf_counter()
        try:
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
