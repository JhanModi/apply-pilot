# 1. A $0 stack, with every paid service optional

Date: 2026-12-20. Status: accepted.

## Context

The project has no budget. It still has to cover the full set of agent skills: RAG, tool
calling, MCP, multi-agent orchestration, human approval, evals in CI, tracing and deployment.

## Decision

- **LLM:** a local model through Ollama (default `qwen3.5:4b`, `qwen3:8b` for harder steps),
  reached through the OpenAI-compatible chat API. The same client works with the free tiers of
  Groq, Gemini and OpenRouter, so switching is a config change. A paid provider (for example
  the Claude API through its official SDK) can be added later as one more `LLMClient`.
- **Embeddings and vectors:** local only (hashing now, fastembed + Chroma or LanceDB next).
- **Storage:** SQLite. **API:** FastAPI. **Tracing:** in-process now, OpenTelemetry to a
  self-hosted Arize Phoenix or Langfuse later.
- **CI:** GitHub Actions, free for public repositories. Evals in CI make no LLM calls; LLM
  evals run locally against Ollama.
- **Every stage sits behind a Protocol** and is chosen by name in config, so the skeleton,
  the baseline and each improvement can be compared on the same evals.

## Consequences

- Small local models are weaker than frontier models. That is acceptable, and useful: the
  failures are visible, and fixing them is the point of the project.
- Local inference is slow on a laptop. Evals cache nothing yet; keep the dataset small.
- Free cloud tiers change their limits; nothing depends on them.
