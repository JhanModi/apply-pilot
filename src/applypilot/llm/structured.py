"""Structured output: ask for JSON in a given shape, validate it, and retry once if it's off.

Small local models sometimes return broken or incomplete JSON even when the server enforces
a schema. Validating with pydantic and sending the error back is the standard fix.
"""

from pydantic import BaseModel, ValidationError

from applypilot.errors import LLMOutputError
from applypilot.llm.base import ChatMessage, LLMClient


def chat_json[M: BaseModel](
    llm: LLMClient, messages: list[ChatMessage], model: type[M], retries: int = 1
) -> M:
    history = list(messages)
    schema = model.model_json_schema()
    for attempt in range(retries + 1):
        reply = llm.chat(history, json_schema=schema)
        try:
            return model.model_validate_json(_strip_code_fence(reply.content))
        except ValidationError as exc:
            error = exc.errors()[0]
            if attempt == retries:
                raise LLMOutputError(
                    f"The model gave no usable answer after {retries + 1} tries "
                    f"({model.__name__.strip('_')}: {error['msg']}). Try again, or use another "
                    "model."
                ) from exc
            history += [
                ChatMessage(role="assistant", content=reply.content),
                ChatMessage(
                    role="user",
                    content=f"That JSON is invalid ({error['msg']} at {error['loc']}). "
                    "Reply again with only the corrected JSON.",
                ),
            ]
    raise AssertionError("unreachable")


def _strip_code_fence(text: str) -> str:
    """Models often wrap JSON in ```json fences even when told not to."""
    text = text.strip()
    if text.startswith("```"):
        text = text.split("\n", 1)[1] if "\n" in text else ""
        text = text.removesuffix("```").strip()
    return text
