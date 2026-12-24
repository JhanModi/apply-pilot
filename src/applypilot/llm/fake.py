"""A scripted LLM, so tests and CI can exercise LLM code paths offline and for free."""

from collections.abc import Sequence
from typing import Any

from applypilot.llm.base import ChatMessage, LLMResponse, ToolCall, ToolSpec


class FakeLLM:
    """Returns the scripted replies in order, then repeats the last one.

    A reply is a string, or a list of tool calls for testing agents.
    """

    def __init__(self, replies: Sequence[str | list[ToolCall]] | None = None) -> None:
        self.replies = list(replies or ["OK"])
        self.calls: list[list[ChatMessage]] = []

    def chat(
        self,
        messages: list[ChatMessage],
        *,
        json_schema: dict[str, Any] | None = None,
        tools: list[ToolSpec] | None = None,
    ) -> LLMResponse:
        self.calls.append(list(messages))
        reply = self.replies.pop(0) if len(self.replies) > 1 else self.replies[0]
        if isinstance(reply, str):
            return LLMResponse(content=reply, model="fake")
        return LLMResponse(content="", model="fake", tool_calls=reply)
