"""Client for any server that speaks the OpenAI chat-completions format.

Free options: Ollama on your laptop (the default), or the free tiers of Groq, Google Gemini
and OpenRouter. It uses plain httpx on purpose, so you can see exactly what goes over the
wire: ``_to_wire`` and ``chat`` below are all there is to "tool calling".
"""

from typing import Any

import httpx

from applypilot.config import LLMSettings
from applypilot.llm.base import ChatMessage, LLMResponse, ToolCall, ToolSpec
from applypilot.observability.tracing import add_to_current_span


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
        headers = {}
        if settings.api_key is not None:
            headers["Authorization"] = f"Bearer {settings.api_key.get_secret_value()}"
        self._http = httpx.Client(
            base_url=settings.base_url,
            headers=headers,
            timeout=settings.timeout_s,
            transport=transport,  # tests pass httpx.MockTransport; None means real network
        )
        self.model = settings.model
        self.temperature = settings.temperature
        self.reasoning_effort = settings.reasoning_effort

    def chat(
        self,
        messages: list[ChatMessage],
        *,
        json_schema: dict[str, Any] | None = None,
        tools: list[ToolSpec] | None = None,
    ) -> LLMResponse:
        payload: dict[str, Any] = {
            "model": self.model,
            "messages": [_to_wire(m) for m in messages],
            "temperature": self.temperature,
        }
        if self.reasoning_effort is not None:
            payload["reasoning_effort"] = self.reasoning_effort
        if json_schema is not None:
            # Structured output: the server constrains the reply to this JSON schema.
            payload["response_format"] = {
                "type": "json_schema",
                "json_schema": {"name": "reply", "schema": json_schema},
            }
        if tools:
            payload["tools"] = [{"type": "function", "function": t.model_dump()} for t in tools]
        response = self._http.post("chat/completions", json=payload)
        response.raise_for_status()
        data = response.json()
        usage = data.get("usage") or {}
        message = data["choices"][0]["message"]
        reply = LLMResponse(
            content=message.get("content") or "",
            model=data.get("model", self.model),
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
        add_to_current_span(
            llm_calls=1,
            input_tokens=reply.input_tokens or 0,
            output_tokens=reply.output_tokens or 0,
        )
        return reply

    def close(self) -> None:
        self._http.close()
