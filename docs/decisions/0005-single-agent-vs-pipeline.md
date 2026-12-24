# 0005: Keep the fixed pipeline; the single agent is an option

Date: 2026-12-23. Status: accepted.

## Context

The pipeline runs extract, match and write in a fixed order. A tool-calling agent decides
for itself which skills to check and when to write. We built one from scratch
(`orchestration/agent_loop.py`, `single_agent.py`) to find out whether that freedom helps.
It uses the same guard, matcher and retrieval, so the difference measured is who drives.

## Decision

Keep `orchestrator = "pipeline"` as the default. The better agent, `single_agent_coverage`,
was no better at finding skills end to end (F1 0.83 vs. 0.85), made one false claim (vs. 0),
grounded fewer bullets (0.83 vs. 0.93), and used 2.4x the tokens and 2.1x the time. It was
also easier to hijack: 2 of 4 adaptive injection attacks reached its draft (vs. 0), one of
them as a false AWS certification.

The task explains it: the steps are the same for every posting, so there is little for an
agent to decide, and a 4B model decides it less reliably than a line of code.

## Alternatives measured

- `single_agent`: checks a handful of skills in one burst, then writes. Cheapest agent
  (6,974 tokens), but recall drops from 0.79 to 0.70.
- `single_agent_coverage`: code lists the posting lines it skipped and sends the first
  draft back once. Recall recovers to 0.80, for almost twice the tokens of the first agent.

## Consequences

- Some choices stay out of the agent's hands whatever the scores: it has no fetch tool (a
  posting could talk it into sending the resume out in a URL) and no save tool.
- `agent_loop.py` is generic, so the multi-agent version can reuse it.
- Revisit with a stronger model, or for a task whose steps differ from case to case, such as
  researching a company or handling a form it hasn't seen.
