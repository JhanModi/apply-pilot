"""LLM access: one small client for any OpenAI-compatible server, plus a fake for tests."""

from applypilot.config import LLMSettings
from applypilot.llm.base import LLMClient
from applypilot.llm.fake import FakeLLM
from applypilot.llm.openai_compat import OpenAICompatClient


def build_llm(settings: LLMSettings) -> LLMClient:
    if settings.provider == "fake":
        return FakeLLM()
    return OpenAICompatClient(settings)


__all__ = ["LLMClient", "build_llm"]
