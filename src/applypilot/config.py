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
    # Cuts off a model that keeps repeating itself. Thinking counts too: raise it (or set it
    # to null) when you turn thinking on.
    max_reply_tokens: int | None = 2_000


class EmbeddingSettings(BaseModel):
    """Any OpenAI-compatible ``/embeddings`` endpoint. Default: nomic-embed-text in Ollama."""

    base_url: str = "http://localhost:11434/v1"
    model: str = "nomic-embed-text"
    api_key: SecretStr | None = None
    timeout_s: float = 60.0
    # Some models embed questions and documents differently and want a marker in front of
    # each, e.g. nomic-embed-text: "search_query: " and "search_document: ".
    # Change or clear these if you switch to a model that doesn't use them.
    query_prefix: str = "search_query: "
    document_prefix: str = "search_document: "


class ComponentSettings(BaseModel):
    """Which implementation runs at each stage. Options live in ``applypilot.components``.

    The defaults are the best setup measured so far (``match-5-hybrid.toml``). Every
    earlier row of the results table has its own file in ``configs/experiments/``. The
    skeleton needs no model, so tests and CI use it.
    """

    fetcher: str = "web"
    parser: str = "html"
    guard: str = "llm"
    extractor: str = "llm_pieces"
    chunker: str = "fixed"
    embedder: str = "openai_compat"
    store: str = "memory"
    retriever: str = "hybrid"
    matcher: str = "llm_judge_cited"
    writer: str = "llm_short_ids"
    orchestrator: str = "pipeline"
    top_k: int = 3
    chunk_size: int = 80  # words per chunk (fixed chunker)
    chunk_overlap: int = 20  # words shared by neighbouring chunks
    match_threshold: float = 0.63  # cosine similarity that counts (semantic matcher only)
    max_steps: int = 20  # model turns an agent may take (agent orchestrators only)
    max_tokens: int = 100_000  # what one posting may cost, all model calls together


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
    # The web app. Its choices (model, setup) are kept in web_settings_path, not in .env.
    web_dir: Path = Path("web/out")  # what `npm run build` in web/ makes
    web_settings_path: Path = Path("data/web_settings.json")
    experiments_dir: Path = Path("configs/experiments")
    scoreboard_path: Path = Path("evals/scoreboard.json")
    # The names this server answers to. Without this check, a web page you visit could make its
    # own name point to your computer and read your resume through your browser.
    allowed_hosts: list[str] = ["localhost", "127.0.0.1"]
    llm: LLMSettings = Field(default_factory=LLMSettings)
    embedding: EmbeddingSettings = Field(default_factory=EmbeddingSettings)
    components: ComponentSettings = Field(default_factory=ComponentSettings)

    def with_components(self, **overrides: Any) -> Self:
        """A copy with some stages swapped, e.g. ``settings.with_components(chunker="fixed")``."""
        merged = {**self.components.model_dump(), **overrides}
        return self.model_copy(update={"components": ComponentSettings(**merged)})


EXPERIMENT_SECTIONS = ("llm", "embedding", "components")


def load_experiment(path: Path, base: Settings | None = None) -> Settings:
    """Apply an experiment file (``configs/experiments/*.toml``) on top of the base settings.

    The file has ``[components]``, ``[embedding]`` and/or ``[llm]`` tables. It may start with
    ``extends = "other.toml"`` (a path relative to it), so it only lists what it changes.
    Unknown sections or keys are errors, so a typo can't silently do nothing.
    """
    data = tomllib.loads(path.read_text(encoding="utf-8"))
    settings = base or get_settings()
    parent = data.pop("extends", None)
    if parent is not None:
        settings = load_experiment(path.parent / parent, settings)
    updates: dict[str, BaseModel] = {}
    for section, values in data.items():
        if section not in EXPERIMENT_SECTIONS:
            raise ValueError(f"{path}: unknown section [{section}]")
        current: BaseModel = getattr(settings, section)
        unknown = set(values) - set(type(current).model_fields)
        if unknown:
            raise ValueError(f"{path}: unknown key(s) in [{section}]: {sorted(unknown)}")
        updates[section] = type(current).model_validate({**current.model_dump(), **values})
    return settings.model_copy(update=updates)


@lru_cache
def get_settings() -> Settings:
    return Settings()
