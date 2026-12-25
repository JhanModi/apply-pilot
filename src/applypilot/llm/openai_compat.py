"""Client for any server that speaks the OpenAI chat-completions format.

Free options: Ollama on your laptop (the default), or the free tiers of Groq, Google Gemini
and OpenRouter. It uses plain httpx on purpose, so you can see exactly what goes over the
wire: ``_to_wire``, ``_from_wire`` and ``chat`` below are all there is to "tool calling".
"""

from typing import Any

import httpx

from applypilot.config import LLMSettings
from applypilot.errors import ContextLengthError
from applypilot.llm.base import ChatMessage, LLMResponse, ToolCall, ToolSpec
from applypilot.llm.budget import check_budget, record_usage
from applypilot.llm.http import ModelServer


def _to_wire(message: ChatMessage) -> dict[str, Any]:
    wire: dict[str, Any] = {"role": message.role, "content": message.content}
    if message.tool_calls:
        wire["tool_calls"] = [
            {
                "id": call.id,
                "type": "function",
                "function": {"name": call.name, "arguments": call.arguments},
            }
            for call in message.tool_calls
        ]
    if message.tool_call_id is not None:
        wire["tool_call_id"] = message.tool_call_id
    return wire


class OpenAICompatClient:
    def __init__(self, settings: LLMSettings, transport: httpx.BaseTransport | None = None) -> None:
        self._server = ModelServer(
            settings.base_url, settings.model, settings.api_key, settings.timeout_s, transport
        )
        self.temperature = settings.temperature
        self.reasoning_effort = settings.reasoning_effort
        self.max_reply_tokens = settings.max_reply_tokens

    def chat(
        self,
        messages: list[ChatMessage],
        *,
        json_schema: dict[str, Any] | None = None,
        tools: list[ToolSpec] | None = None,
    ) -> LLMResponse:
        check_budget()
        payload: dict[str, Any] = {
            "messages": [_to_wire(m) for m in messages],
            "temperature": self.temperature,
        }
        if self.reasoning_effort is not None:
            payload["reasoning_effort"] = self.reasoning_effort
        if self.max_reply_tokens is not None:
            payload["max_tokens"] = self.max_reply_tokens
        if json_schema is not None:
            # Structured output: the server constrains the reply to this JSON schema.
            payload["response_format"] = {
                "type": "json_schema",
                "json_schema": {"name": "reply", "schema": json_schema},
            }
        if tools:
            payload["tools"] = [{"type": "function", "function": t.model_dump()} for t in tools]
        data = self._server.post("chat/completions", payload)
        try:
            reply = _from_wire(data, self._server.model)
            cut_off = data["choices"][0].get("finish_reason") == "length"
        except (LookupError, TypeError, AttributeError, ValueError) as exc:
            raise self._server.unexpected_reply() from exc
        record_usage(messages, reply)
        if cut_off:
            # Half an answer is worse than none: broken JSON, or a tool call with half its
            # arguments. The window was full, or the model kept repeating itself.
            raise ContextLengthError(
                f"The model's reply was cut off after {reply.output_tokens} tokens: there was no "
                "room for the rest. Use a shorter posting, or a model with a longer context length."
            )
        return reply

    def close(self) -> None:
        self._server.close()


def _from_wire(data: dict[str, Any], model: str) -> LLMResponse:
    usage = data.get("usage") or {}
    message = data["choices"][0]["message"]
    return LLMResponse(
        content=message.get("content") or "",
        model=data.get("model", model),
        tool_calls=[
            ToolCall(
                id=call["id"],
                name=call["function"]["name"],
                arguments=call["function"].get("arguments") or "{}",
            )
            for call in message.get("tool_calls") or []
        ],
        input_tokens=usage.get("prompt_tokens"),
        output_tokens=usage.get("completion_tokens"),
    )
