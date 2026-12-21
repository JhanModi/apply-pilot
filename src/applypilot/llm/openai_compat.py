"""Client for any server that speaks the OpenAI chat-completions format.

Free options: Ollama on your laptop (the default), or the free tiers of Groq, Google Gemini
and OpenRouter. It uses plain httpx on purpose: in Week 1 you add tool calling here yourself
and see exactly what goes over the wire.
"""

from typing import Any

import httpx

from applypilot.config import LLMSettings
from applypilot.llm.base import ChatMessage, LLMResponse
from applypilot.observability.tracing import add_to_current_span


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
        self, messages: list[ChatMessage], *, json_schema: dict[str, Any] | None = None
    ) -> LLMResponse:
        payload: dict[str, Any] = {
            "model": self.model,
            "messages": [m.model_dump() for m in messages],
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
        response = self._http.post("chat/completions", json=payload)
        response.raise_for_status()
        data = response.json()
        usage = data.get("usage") or {}
        reply = LLMResponse(
            content=data["choices"][0]["message"].get("content") or "",
            model=data.get("model", self.model),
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
