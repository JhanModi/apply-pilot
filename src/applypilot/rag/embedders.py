"""Embedders turn text into vectors of unit length."""

import math
import zlib

import httpx

from applypilot.config import EmbeddingSettings
from applypilot.observability.tracing import add_to_current_span
from applypilot.textutils import tokenize


def _unit(vector: list[float]) -> list[float]:
    norm = math.sqrt(sum(v * v for v in vector)) or 1.0
    return [v / norm for v in vector]


class HashingEmbedder:
    """Bag-of-words vectors via the hashing trick: free, instant, no model download.
    It only matches exact words, so "PyTorch" never matches "deep learning"."""

    def __init__(self, dim: int = 512) -> None:
        self.dim = dim

    def embed(self, texts: list[str]) -> list[list[float]]:
        return [self._embed_one(text) for text in texts]

    def _embed_one(self, text: str) -> list[float]:
        vector = [0.0] * self.dim
        for token in tokenize(text):
            # crc32, not hash(): Python salts hash() per process, so vectors would change.
            vector[zlib.crc32(token.encode()) % self.dim] += 1.0
        return _unit(vector)


class OpenAICompatEmbedder:
    """A real embedding model behind any OpenAI-compatible ``/embeddings`` endpoint.

    Default: nomic-embed-text in Ollama (``ollama pull nomic-embed-text``, about 270 MB,
    free and local). Similar meanings get similar vectors, so "deep learning" can find a
    PyTorch project. Improvement ideas: nomic's "search_query:" / "search_document:"
    prefixes, a stronger model (bge-m3, qwen3-embedding), or adding keyword search (hybrid).
    """

    def __init__(
        self,
        settings: EmbeddingSettings,
        batch_size: int = 64,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        headers = {}
        if settings.api_key is not None:
            headers["Authorization"] = f"Bearer {settings.api_key.get_secret_value()}"
        self._http = httpx.Client(
            base_url=settings.base_url,
            headers=headers,
            timeout=settings.timeout_s,
            transport=transport,
        )
        self.model = settings.model
        self.batch_size = batch_size

    def embed(self, texts: list[str]) -> list[list[float]]:
        vectors: list[list[float]] = []
        for i in range(0, len(texts), self.batch_size):
            batch = texts[i : i + self.batch_size]
            response = self._http.post("embeddings", json={"model": self.model, "input": batch})
            response.raise_for_status()
            data = sorted(response.json()["data"], key=lambda item: item["index"])
            vectors.extend(_unit(item["embedding"]) for item in data)
            add_to_current_span(embed_calls=1)
        return vectors
