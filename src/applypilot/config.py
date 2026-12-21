"""Settings, read from environment variables (prefix ``APPLYPILOT_``) or a local ``.env`` file.

Nested fields use a double underscore, e.g. ``APPLYPILOT_LLM__MODEL=qwen3:8b``.

The ``components`` block drives the "baseline, then improve" workflow: every pipeline stage
is picked by name, so you can swap one implementation at a time and compare runs with evals.
"""

import tomllib
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal, Self

from pydantic import BaseModel, Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class LLMSettings(BaseModel):
    """Any OpenAI-compatible endpoint: Ollama (local, free), or Groq / Gemini / OpenRouter."""

    provider: Literal["openai_compat", "fake"] = "openai_compat"
    base_url: str = "http://localhost:11434/v1"
    model: str = "qwen3.5:4b"
    api_key: SecretStr | None = None
    timeout_s: float = 120.0
    temperature: float = 0.0
    # Qwen 3.x and other reasoning models "think" before answering: better on hard steps,
    # but ~100x more output tokens on easy ones. "none" turns it off. Set it to null for
    # providers or models that reject the field. Thinking on vs. off is a good experiment.
    reasoning_effort: Literal["none", "low", "medium", "high"] | None = "none"


class EmbeddingSettings(BaseModel):
    """Any OpenAI-compatible ``/embeddings`` endpoint. Default: nomic-embed-text in Ollama."""

    base_url: str = "http://localhost:11434/v1"
    model: str = "nomic-embed-text"
    api_key: SecretStr | None = None
    timeout_s: float = 60.0


class ComponentSettings(BaseModel):
    """Which implementation runs at each stage. Options live in ``applypilot.components``.

    The defaults are the current best known setup (the baseline). The walking skeleton is
    kept as ``configs/experiments/skeleton.toml``: it needs no model, so tests and CI use it.
    """

    fetcher: str = "web"
    parser: str = "html"
    guard: str = "heuristic"
    extractor: str = "llm"
    chunker: str = "fixed"
    embedder: str = "openai_compat"
    store: str = "memory"
    matcher: str = "semantic"
    writer: str = "llm"
    orchestrator: str = "pipeline"
    top_k: int = 3
    chunk_size: int = 80  # words per chunk (fixed chunker)
    chunk_overlap: int = 20  # words shared by neighbouring chunks
    match_threshold: float = 0.5  # cosine similarity that counts as evidence (semantic matcher)


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="APPLYPILOT_",
        env_nested_delimiter="__",
        env_file=".env",
        env_parse_none_str="null",  # FIELD=null in .env means None
        extra="ignore",
    )

    env: Literal["dev", "test", "prod"] = "dev"
    log_level: str = "INFO"
    data_dir: Path = Path("data")  # the fetcher may only read files inside this folder
    profile_dir: Path = Path("data/profile")
    db_path: Path = Path("data/applypilot.db")
    llm: LLMSettings = Field(default_factory=LLMSettings)
    embedding: EmbeddingSettings = Field(default_factory=EmbeddingSettings)
    components: ComponentSettings = Field(default_factory=ComponentSettings)

    def with_components(self, **overrides: Any) -> Self:
        """A copy with some stages swapped, e.g. ``settings.with_components(chunker="fixed")``."""
        merged = {**self.components.model_dump(), **overrides}
        return self.model_copy(update={"components": ComponentSettings(**merged)})


def load_experiment(path: Path, base: Settings | None = None) -> Settings:
    """Apply an experiment file (``configs/experiments/*.toml``) on top of the base settings."""
    data = tomllib.loads(path.read_text(encoding="utf-8"))
    return (base or get_settings()).with_components(**data.get("components", {}))


@lru_cache
def get_settings() -> Settings:
    return Settings()
