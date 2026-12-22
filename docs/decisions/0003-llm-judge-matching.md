# 0003: Matching with a cited LLM judge

Date: 2026-12-21. Status: accepted.

## Context

The baseline matcher called a skill covered when a profile chunk's cosine similarity was at
least 0.5. It scored 0.68 end to end, below the skeleton's exact-name matcher (0.88).

## Decision

Make `llm_judge_cited` the default matcher, with nomic-embed-text's query/document
prefixes for retrieval. For each skill, the top 3 chunks go to the LLM, which must quote
the words that show the skill; code checks the quote is in the profile, and "if unsure,
no". Measured on a separate matching dev set first, then once end to end
(`match-4-cited-judge.toml`): dev accuracy 0.97, end-to-end 0.90, no false claims.

## Alternatives measured

- A threshold picked on the dev set: small gain on dev, and it doesn't transfer between
  resumes (0.50 end to end with prefixes).
- The judge without quotes: high recall, but confident false claims on both sets.

## Consequences

- About 3x the time per posting (one LLM call per skill): ~19 s instead of ~6 s locally.
  Batching skills into one call or caching verdicts can win this back.
- Every decision now has a one-sentence reason, shown when you review a draft.
- The writer gets fewer excerpts and its long ids get garbled, which lowers groundedness.
  Fixed in the writer, not here: `write-1-short-ids.toml` labels excerpts E1, E2...
  (groundedness 0.58 -> 0.93).
