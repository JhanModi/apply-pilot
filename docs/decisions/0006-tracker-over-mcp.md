# 0006: The tracker over MCP, with approval asked by the server

Date: 2026-12-24. Status: accepted.

## Context

The tracker should be usable from any MCP client (Claude Code, a desktop assistant, our own
agent), not only from our CLI and API. The project's rule stays: nothing is saved until a
person says yes. Over MCP the caller is a model, and a model writes every argument it sends,
so an `approved=true` argument would let it approve its own work.

## Decision

- **Three tools:** `list_applications` (short summaries), `get_application` (one in full) and
  `save_application`. There is no edit or delete.
- **The server asks the user itself**, using MCP elicitation: the client shows the question
  in its own window and sends back the answer. The model never sees the question, and the
  answer isn't in the tool's schema, so it can't be forged from the arguments.
- **The question shows everything that will be saved**, with hidden characters removed and
  one line per field, so a posting can't hide or fake part of it.
- **No way to ask means no save.** A client without elicitation gets an error that tells the
  model how the user can save instead.
- **The official `mcp` SDK (v2)**, over stdin/stdout: free, local, no open port. The server
  is not given the profile.

## Alternatives

- *An `approved` argument:* the model would fill it in.
- *Rely on the client's own "allow this tool?" prompt:* people switch it to "always allow",
  and it may not show the full text.
- *Save as `pending_review` and approve later in the CLI:* works with every client, but puts
  unapproved text in the tracker. Worth adding if a client we need can't ask.

## Consequences

- We trust the client to really ask. One that answers by itself (Claude Code hooks can)
  defeats the approval, but the user would have to set that up.
- Saved text can come from a posting, and other agents now read it back. The server's
  instructions say it is data, which is a request, not a guarantee.
- A client that repeats an approved save would store it twice. Handling that belongs to the
  failure-handling step. (Done: see 0008.)
