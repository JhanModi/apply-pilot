"""The provider-neutral LLM contract.

Week 1 extends this with tool definitions and tool calls when you write the agent loop.
"""

from typing import Any, Literal, Protocol

from pydantic import BaseModel

Role = Literal["system", "user", "assistant", "tool"]


class ChatMessage(BaseModel):
    role: Role
    content: str


class LLMResponse(BaseModel):
    content: str
    model: str
    input_tokens: int | None = None
    output_tokens: int | None = None


class LLMClient(Protocol):
    def chat(
        self, messages: list[ChatMessage], *, json_schema: dict[str, Any] | None = None
    ) -> LLMResponse:
        """One completion. With ``json_schema`` the server is asked to reply in that shape."""
        ...
