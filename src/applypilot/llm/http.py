"""Talking to a model server over HTTP. The chat client and the embedder share this, so both
retry the same way and fail with the same clear messages."""

from typing import Any

import httpx
from pydantic import SecretStr

from applypilot.config import LLMSettings
from applypilot.errors import ContextLengthError, LLMError, LLMUnavailableError
from applypilot.retry import with_retry

# How Ollama, Groq, OpenRouter and Gemini word it.
TOO_LONG = ("context", "too long", "token count")
CONNECT_TIMEOUT_S = 5.0  # finding out that nobody is there shouldn't take as long as an answer


class ModelServer:
    """One OpenAI-compatible server and one model on it."""

    def __init__(
        self,
        base_url: str,
        model: str,
        api_key: SecretStr | None,
        timeout_s: float,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        headers = {}
        if api_key is not None:
            headers["Authorization"] = f"Bearer {api_key.get_secret_value()}"
        self.base_url = base_url
        self.model = model
        self.timeout_s = timeout_s
        self._http = httpx.Client(
            base_url=base_url,
            headers=headers,
            timeout=httpx.Timeout(timeout_s, connect=min(timeout_s, CONNECT_TIMEOUT_S)),
            transport=transport,  # tests pass httpx.MockTransport; None means real network
        )

    def post(self, path: str, payload: dict[str, Any]) -> dict[str, Any]:
        """Send one request for ``model`` and return the JSON reply. Raises only LLMError."""

        def send() -> httpx.Response:
            response = self._http.post(path, json={"model": self.model, **payload})
            return response.raise_for_status()

        try:
            data = with_retry(send).json()
        except httpx.HTTPStatusError as exc:
            raise self._explain(exc.response) from exc
        except httpx.HTTPError as exc:
            raise self._no_answer(exc) from exc
        except ValueError as exc:  # the reply isn't JSON
            raise self.unexpected_reply() from exc
        if not isinstance(data, dict):
            raise self.unexpected_reply()
        return data

    def models(self) -> list[str]:
        """The models it offers. Asked once: this is for showing whether it is there."""
        try:
            data = self._http.get("models").raise_for_status().json()
            return sorted(str(model["id"]) for model in data["data"])
        except httpx.HTTPStatusError as exc:
            raise self._explain(exc.response) from exc
        except httpx.HTTPError as exc:
            raise self._no_answer(exc) from exc
        except (ValueError, LookupError, TypeError) as exc:
            raise self.unexpected_reply() from exc

    def unexpected_reply(self) -> LLMUnavailableError:
        return LLMUnavailableError(
            f"{self.base_url} answered, but not like an OpenAI-compatible model server. "
            "Check the base_url setting."
        )

    def _no_answer(self, exc: httpx.HTTPError) -> LLMUnavailableError:
        if isinstance(exc, httpx.TimeoutException) and not isinstance(exc, httpx.ConnectTimeout):
            return LLMUnavailableError(
                f"The model {self.model!r} did not answer within {self.timeout_s:.0f} s. The "
                "computer may be busy: try again, or raise the timeout_s setting."
            )
        return LLMUnavailableError(
            f"Can't reach the model server at {self.base_url}. If you use Ollama, check that "
            "it is running."
        )

    def _explain(self, response: httpx.Response) -> LLMError:
        code, said = response.status_code, _message(response)
        if code in (400, 413) and any(w in said.lower() for w in TOO_LONG):
            return ContextLengthError(
                f"The text is too long for the model {self.model!r}. Use a shorter posting, or "
                "a model with a longer context length."
            )
        if code == 404 and "model" in said.lower():
            return LLMUnavailableError(
                f"The model server doesn't have {self.model!r}. If you use Ollama, run: "
                f"ollama pull {self.model}"
            )
        if code in (401, 403):
            return LLMUnavailableError(
                f"The model server at {self.base_url} refused the API key (error {code})."
            )
        if code == 429:
            return LLMUnavailableError(
                f"The model server at {self.base_url} says you have reached its rate limit. "
                "Wait a little, then try again."
            )
        return LLMUnavailableError(
            f"The model server at {self.base_url} answered with error {code}: "
            f"{said or 'no details'}"
        )

    def close(self) -> None:
        self._http.close()


STATUS_TIMEOUT_S = 3.0


def list_models(settings: LLMSettings, transport: httpx.BaseTransport | None = None) -> list[str]:
    server = ModelServer(
        settings.base_url, settings.model, settings.api_key, STATUS_TIMEOUT_S, transport
    )
    try:
        return server.models()
    finally:
        server.close()


def _message(response: httpx.Response) -> str:
    """The server's own explanation: ``{"error": {"message": "..."}}``, or the plain text."""
    try:
        error = response.json()["error"]
        text = error["message"] if isinstance(error, dict) else error
    except (ValueError, KeyError, TypeError):
        text = response.text
    return " ".join(str(text).split())[:200]
