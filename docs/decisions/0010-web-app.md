# 0010: A web app that shows the evidence

Date: 2026-12-25. Status: accepted.

## Context

The command line works, but it can't show why ApplyPilot thinks you have a skill, and editing a
draft in it is clumsy. The project also needs a place where someone can see the engineering: tool
calls, evidence, tokens, time and eval results. Both must cost $0 and keep the resume private.

## Decision

- **The posting is the main view.** Every skill is marked in the posting's own text and linked to
  the resume line behind it. There are three states, not two: *shown* (the resume names it),
  *needs a check* (the model says yes, but the quote never names it) and *missing*. Each has its own
  color, underline and icon, so color is never the only sign.
- **One place per application.** Analysis and draft are two tabs of the same page, not two items in
  the menu. The menu stays short: Overview, Tracker, Playground, Settings.
- **The Playground is separate from daily use.** It compares two or three setups on one posting and
  shows the measured results. A new setup file in `configs/experiments/` appears there by itself,
  which is how the multi-agent version will arrive.
- **One program.** Next.js exports plain files and FastAPI serves them. Node is needed to build the
  pages, not to use them. The API moved under `/api`, so pages and API can't clash. `/health` and
  `/docs` stayed.
- **Runs go through a queue, one at a time.** They share one GPU, and two at once would make both
  slower and their times useless for comparing. Progress comes from the tracer we already had: the
  page asks for it about once a second. A run survives closing the tab. It can be stopped between
  two model calls, not in the middle of one.
- **Code checks every edit.** The draft check from 0009 runs on each change you make, through the
  API, so the web app and the command line can't disagree.
- **Types come from the API.** `web/openapi.json` is written by Python and turned into TypeScript.
  A test fails when it is out of date.

## Safety

The server can read your resume and has no login, so:

- it listens on 127.0.0.1 only, also in Docker;
- it answers only to the names `localhost` and `127.0.0.1`, or a web page you visit could point its
  own name at your computer and read the answers;
- it refuses changes that another site asks for (the `Origin` header);
- pages may load scripts, styles and data only from the server itself;
- posting text is shown as text, never as HTML, and only `http(s)` links can be clicked;
- uploads need a plain file name, a known type, at most 5 MB, and must be readable;
- an API key is never sent to the page, only whether there is one.

## Alternatives

- **Streamlit or Gradio:** quicker, but the marked-up posting and the timelines would fight the
  framework.
- **A running Next.js server:** a second program to start, for features we don't use.
- **Streaming progress (SSE):** smoother, but asking once a second is enough for steps that take
  seconds, and a reload needs no special care.

## Consequences

- Setups you pick in the web app count only there. The command line keeps following `.env`, so a
  click can't silently change an eval.
- The Playground's results come from `evals/scoreboard.json`, a committed file with numbers only.
  Run `uv run python -m evals.scoreboard` after new evals.
- On Windows, Next 16 writes some prefetch files under the wrong name. `web/scripts/fix-export.mjs`
  renames them after each build.
- One comparison is an example, not a measurement. The eval results are what decides.
