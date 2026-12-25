"""A hard limit on what one run may spend.

A step limit counts turns, but one turn can cost 100 tokens or 4,000. Tokens are what a paid
model bills and what makes a local one slow, so this is the limit that protects you: from a
page with a hundred skills, or an agent going round in circles.

Every model call in a run counts, whichever stage makes it. The limit is checked before each
call, so a run can go over by the size of its last call, never by more.
"""

from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar

from applypilot.errors import TokenLimitError
from applypilot.llm.base import ChatMessage, LLMResponse
from applypilot.observability.tracing import add_to_current_span

CHARS_PER_TOKEN = 4  # a rough average for English


class _Budget:
    def __init__(self, limit: int) -> None:
        self.limit = limit
        self.used = 0


# A context variable, not a field on the client: the API shares one client between requests
# that run at the same time, and each of them has its own budget.
_budget: ContextVar[_Budget | None] = ContextVar("token_budget", default=None)


@contextmanager
def token_limit(limit: int) -> Iterator[None]:
    """Everything the model does inside this block counts towards one limit."""
    token = _budget.set(_Budget(limit))
    try:
        yield
    finally:
        _budget.reset(token)


def check_budget() -> None:
    """LLM clients call this before every request."""
    budget = _budget.get()
    if budget is not None and budget.used >= budget.limit:
        raise TokenLimitError(
            f"Stopped: this posting has used {budget.used:,} tokens, and the limit is "
            f"{budget.limit:,}. Is it a single posting? If so, raise the max_tokens setting."
        )


def record_usage(messages: list[ChatMessage], reply: LLMResponse) -> None:
    """LLM clients call this after every reply, for the trace and for the limit."""
    add_to_current_span(
        llm_calls=1,
        input_tokens=reply.input_tokens or 0,
        output_tokens=reply.output_tokens or 0,
    )
    budget = _budget.get()
    if budget is None:
        return
    # Some servers don't report usage. Guess then, or the limit would silently be off.
    sent, received = reply.input_tokens, reply.output_tokens
    if sent is None:
        sent = sum(len(m.content) for m in messages) // CHARS_PER_TOKEN
    if received is None:
        written = len(reply.content) + sum(len(call.arguments) for call in reply.tool_calls)
        received = written // CHARS_PER_TOKEN
    budget.used += sent + received
