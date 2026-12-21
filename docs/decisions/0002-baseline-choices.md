# 0002: Baseline choices

Date: 2026-12-21. Status: accepted.

## Context

The baseline replaces each skeleton stage with the simplest *real* implementation, still
at $0, so later improvements have an honest starting point.

## Decisions

- **Embeddings through Ollama (nomic-embed-text), not fastembed or sentence-transformers.**
  Ollama already runs the LLM, uses the GPU, and serves embeddings in the same
  OpenAI-compatible format, so this adds no Python dependency and the same client works
  with free cloud endpoints. Trade-off: indexing needs Ollama running; tests and CI use the
  hashing embedder instead.
- **Keep the in-memory vector store.** A resume and a few notes are a few dozen chunks.
  A persistent store (Chroma, LanceDB) becomes an improvement once re-embedding at start-up
  is slow.
- **HTML parsing with the standard library, not trafilatura.** Good enough for job pages,
  and it leaves "drop hidden text" and "main-content extraction" as visible improvements.
- **Structured output = JSON schema sent to the server + pydantic validation + one retry.**
  Small local models still slip, so the validation and retry matter more than the schema.
- **Keep the fixed pipeline orchestrator.** The agent loop is a concept to add and measure
  against this baseline, not part of it.
- **Basic prompt hygiene from the start.** Every LLM prompt wraps the posting in
  `<posting>` tags and says not to follow instructions inside it. The guard stage is the
  separate, swappable defense under test.
- **The baseline is the default config.** The skeleton stays as an experiment file and as
  the offline setup for tests and CI.
- **Evals use a fixed resume** (`evals/datasets/profile/`), never `data/profile/`, so adding
  your own resume doesn't change the results.

## Consequences

The similarity threshold (0.5) was picked by eye on the same resume the evals use, so the
baseline's match score is optimistic. Tuning it on held-out data is one of the first
improvements.
