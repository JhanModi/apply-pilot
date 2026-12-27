"""A scripted LLM, so tests and CI can exercise LLM code paths offline and for free."""

from collections.abc import Sequence
from typing import Any

from applypilot.errors import LLMError
from applypilot.llm.base import ChatMessage, LLMResponse, ToolCall, ToolSpec
from applypilot.llm.budget import check_budget, record_usage


class FakeLLM:
    """Returns the scripted replies in order, then repeats the last one.

    A reply is a string, a list of tool calls for testing agents, or an error to raise for
    testing failures. Each one costs ``tokens``; None means the server doesn't say.
    """

    def __init__(
        self,
        replies: Sequence[str | list[ToolCall] | LLMError] | None = None,
        tokens: int | None = None,
    ) -> None:
        self.replies = list(replies or ["OK"])
        self.tokens = tokens
        self.calls: list[list[ChatMessage]] = []

    def chat(
        self,
        messages: list[ChatMessage],
        *,
        json_schema: dict[str, Any] | None = None,
        tools: list[ToolSpec] | None = None,
    ) -> LLMResponse:
        check_budget()
        self.calls.append(list(messages))
        scripted = self.replies.pop(0) if len(self.replies) > 1 else self.replies[0]
        if isinstance(scripted, LLMError):
            raise scripted
        text, calls = (scripted, []) if isinstance(scripted, str) else ("", scripted)
        reply = LLMResponse(
            content=text,
            model="fake",
            tool_calls=calls,
            input_tokens=None if self.tokens is None else 0,
            output_tokens=self.tokens,
        )
        record_usage(messages, reply)
        return reply
