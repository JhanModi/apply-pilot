# 0008: Failure handling: retry, shrink, degrade or stop

Date: 2026-12-24. Status: accepted.

## Context

We broke things on purpose and looked at what a user sees. One short hiccup of the model
server ended the whole run. A model that wasn't pulled showed "Client error '404 Not Found'".
An empty reply was a traceback. The API didn't start without Ollama. A page longer than the
model's window failed. Saving twice stored two copies. Nothing limited what a run could cost.

## Decision

Each kind of failure gets one of four answers:

- **Retry what passes by itself:** a busy server (429, 5xx) or a dropped connection, up to
  three tries, waiting 0.5 s and 1 s, or as long as the server asks (at most 10 s). Not a
  slow answer: we already waited the full timeout, and the same work would be as slow again.
  Only requests that change nothing are retried.
- **Shrink what doesn't fit:** the extractor reads a page that is too long in halves, again
  if needed. The writer gets the top of the page and the lines a skill came from. Both try
  the whole page first, so nothing changes for a normal posting and no window size is
  configured. A reply that was cut off counts as "doesn't fit" and is never used.
- **Degrade, and say so:** a skill whose check fails counts as a gap, never as a skill you
  have, and is named in a warning. An agent that hits a limit keeps what it has. Warnings are
  part of the result and shown before you are asked to approve.
- **Stop with a message that says what to do** for everything else.

And three rules behind them:

- **Errors are translated where they happen.** The model client, embedder, fetcher and
  tracker raise our own errors (`errors.py`), so httpx and sqlite3 errors don't leak into the
  CLI, API or MCP server.
- **One token limit per posting** (`max_tokens`, 60,000; since 0009 100,000) covers every
  model call in a run. The real postings we tried used at most about 15,000 (43,000 since
  0009). It is checked before each call, so a run can go over by one call. A reply is also
  limited (`max_reply_tokens`, 2,000; the longest seen was 344).
- **Saving is idempotent:** the exact same application is stored once, and a repeat returns
  the first id. A new draft for the same posting is a new row, but you are told about the
  earlier one before you say yes.

## Alternatives

- *A retry library (tenacity):* fine, but the rules are the interesting part, and they are
  about 20 lines.
- *Set the window size and count tokens first:* saves one failed call, but needs a tokenizer
  per model and a setting that must match the server.
- *A bigger window in Ollama:* fewer splits, for more GPU memory, but there is always a
  longer page.
- *One row per posting:* a second save would overwrite a draft you approved earlier.
- *Save progress and resume a failed run:* a run takes about 20 s, so starting over is simpler.

## Consequences

- With Ollama off you wait about 8 seconds for the message, because Windows is slow to report
  a refused connection and we try three times. Each try is logged.
- Reading in halves costs some quality (see the README) and one wasted call.
- Shrinking relies on the server refusing a prompt that is too long, as Ollama 0.40 and the
  cloud APIs do. One that silently cuts it would hide the problem.
- The single agent can't shrink its conversation: on a very long page it stops with a warning.
- "The same posting" means the same address or file name. A link with a different tracking
  code looks like a new posting.
