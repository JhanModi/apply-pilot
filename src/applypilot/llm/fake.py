"""A scripted LLM, so tests and CI can exercise LLM code paths offline and for free."""

from typing import Any

from applypilot.llm.base import ChatMessage, LLMResponse


class FakeLLM:
    """Returns the scripted replies in order, then repeats the last one."""

    def __init__(self, replies: list[str] | None = None) -> None:
        self.replies = list(replies or ["OK"])
        self.calls: list[list[ChatMessage]] = []

    def chat(
        self, messages: list[ChatMessage], *, json_schema: dict[str, Any] | None = None
    ) -> LLMResponse:
        self.calls.append(list(messages))
        content = self.replies.pop(0) if len(self.replies) > 1 else self.replies[0]
        return LLMResponse(content=content, model="fake")
