"""The parts every orchestrator shares: the code, never a model, decides these.

Which posting is fetched, that it goes through the guard, and that nothing is saved without
a person's yes are guarantees, so they stay outside the agents' reach.
"""

from applypilot.components import Components, PostingStages
from applypilot.interfaces import Approver
from applypilot.observability.tracing import Tracer
from applypilot.schemas import ApplicationStatus, Document, RunResult


def load_posting(c: PostingStages, tracer: Tracer, source: str) -> Document:
    """Fetch, parse and guard the posting. The MCP server uses this too."""
    with tracer.span("fetch", source=source):
        posting = c.fetcher.fetch(source)
    with tracer.span("parse") as span:
        posting = c.parser.parse(posting)
        span["chars"] = len(posting.text)
        if not posting.text.strip():
            raise ValueError(
                f"No readable text at {source!r}. If the page needs JavaScript or a login, "
                "save the posting as a .txt file instead."
            )
    with tracer.span("guard"):
        posting = c.guard.protect(posting)
    return posting


def review_and_save(
    c: Components, tracer: Tracer, result: RunResult, approver: Approver | None
) -> RunResult:
    """Human in the loop: nothing reaches the tracker without an explicit yes. With no
    approver the draft comes back as ``pending_review``."""
    if approver is None:
        return result
    with tracer.span("approve") as span:
        # An agent that stopped early may have no draft: then there is nothing to approve.
        approved = bool(result.draft.as_text().strip()) and approver.approve(
            result.draft, result.report
        )
        status: ApplicationStatus = "approved" if approved else "rejected"
        span["status"] = status
    application_id = None
    if approved:
        with tracer.span("save"):
            application_id = c.tracker.save(result.to_application(), status)
    return result.model_copy(
        update={"status": status, "application_id": application_id, "trace": tracer.spans}
    )
