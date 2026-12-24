"""The provider-neutral LLM contract: messages in, text and/or tool calls out."""

from typing import Any, Literal, Protocol

from pydantic import BaseModel, Field

Role = Literal["system", "user", "assistant", "tool"]


class ToolSpec(BaseModel):
    """What the model is told about a tool: its name, what it does, its arguments."""

    name: str
    description: str
    parameters: dict[str, Any]  # JSON schema


class ToolCall(BaseModel):
    """The model asking for a tool. It only asks: your code decides whether and how to run it."""

    id: str
    name: str
    arguments: str  # JSON text exactly as the model wrote it, so it may be invalid


class ChatMessage(BaseModel):
    role: Role
    content: str
    tool_calls: list[ToolCall] = Field(default_factory=list)  # assistant messages
    tool_call_id: str | None = None  # tool messages: the call this is the result of


class LLMResponse(BaseModel):
    content: str
    model: str
    tool_calls: list[ToolCall] = Field(default_factory=list)
    input_tokens: int | None = None
    output_tokens: int | None = None


class LLMClient(Protocol):
    def chat(
        self,
        messages: list[ChatMessage],
        *,
        json_schema: dict[str, Any] | None = None,
        tools: list[ToolSpec] | None = None,
    ) -> LLMResponse:
        """One completion. With ``json_schema`` the server is asked to reply in that shape;
        with ``tools`` the reply may contain tool calls instead of text."""
        ...
