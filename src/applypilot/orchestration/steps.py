"""The parts every orchestrator shares: the code, never a model, decides these.

Which posting is fetched, that it goes through the guard, and that nothing is saved without
a person's yes are guarantees, so they stay outside the agents' reach.
"""

from applypilot.components import Components, PostingStages
from applypilot.interfaces import Approver
from applypilot.observability.tracing import Tracer
from applypilot.schemas import (
    ApplicationRecord,
    ApplicationStatus,
    Document,
    PostingLine,
    RunResult,
    StopReason,
)
from applypilot.textutils import names_skill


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
        safe = c.guard.protect(posting)
    return safe.model_copy(update={"lines": _mark_removed(posting.text, safe.text)})


def _mark_removed(before: str, after: str) -> list[PostingLine]:
    """Every line of the posting, and whether the guard took it out. Guards only drop lines,
    so what is left is in the same order."""
    kept = iter(after.split("\n"))
    expected = next(kept, None)
    lines: list[PostingLine] = []
    for line in before.split("\n"):
        removed = line != expected
        lines.append(PostingLine(text=line, removed=removed))
        if not removed:
            expected = next(kept, None)
    return lines


def review_and_save(
    c: Components, tracer: Tracer, result: RunResult, approver: Approver | None
) -> RunResult:
    """Human in the loop: nothing reaches the tracker without an explicit yes. With no
    approver the draft comes back as ``pending_review``. Either way it comes with warnings
    about anything that went less than well, because that is when you can still act on them."""
    earlier = c.tracker.latest_for(result.posting_source)
    warnings = _warnings(result, earlier)
    if c.example_profile:
        warnings.insert(0, EXAMPLE_PROFILE.format(folder=c.settings.profile_dir))
    result = result.model_copy(update={"warnings": warnings})
    if approver is None:
        return result
    with tracer.span("approve") as span:
        # An agent that stopped early may have no draft: then there is nothing to approve.
        approved = not result.draft.is_empty() and approver.approve(result)
        status: ApplicationStatus = "approved" if approved else "rejected"
        span["status"] = status
    saved: dict[str, int | bool] = {}
    if approved:
        with tracer.span("save"):
            receipt = c.tracker.save(result.to_application(), status)
            saved = {"application_id": receipt.id, "already_saved": not receipt.is_new}
    return result.model_copy(update={"status": status, "trace": tracer.spans, **saved})


EXAMPLE_PROFILE = (
    "This draft is about the made-up example resume, not about you. Put your own resume (PDF, "
    ".docx, .md or .txt) in {folder}."
)

STOPPED_EARLY: dict[StopReason, str] = {
    "max_steps": "it ran out of turns",
    "no_tool_call": "it stopped using its tools",
    "token_limit": "it reached the token limit",
    "context_full": "the conversation no longer fit in the model's window",
}


def doubtful_in_draft(result: RunResult) -> list[str]:
    """Skills the draft mentions although your profile doesn't have or doesn't name them.

    The writer is told not to claim these, and a small model does it anyway ("eager to apply
    my skills in distributed systems"). It can also be an honest "eager to learn Kubernetes",
    so you get to read the sentence instead of losing it."""
    doubtful = [*result.report.gap_skills(), *result.report.indirect_skills()]
    return [skill for skill in doubtful if names_skill(result.draft.as_text(), skill)]


def _warnings(result: RunResult, earlier: ApplicationRecord | None) -> list[str]:
    warnings: list[str] = []
    if result.stop_reason in STOPPED_EARLY:
        warnings.append(
            f"The agent stopped early: {STOPPED_EARLY[result.stop_reason]}. The draft may be "
            "missing or incomplete."
        )
    elif not result.requirements:
        warnings.append("No skills were found. Is this really a single job posting?")
    unchecked = result.report.unchecked_skills()
    if unchecked:
        warnings.append(
            f"Could not check these skills, so they count as gaps: {', '.join(unchecked)}."
        )
    indirect = result.report.indirect_skills()
    if indirect:
        warnings.append(
            f"Your profile never names these skills, so check that you have them: "
            f"{', '.join(indirect)}."
        )
    in_draft = doubtful_in_draft(result)
    if in_draft:
        warnings.append(
            f"The draft mentions skills your profile doesn't show. Read those sentences "
            f"closely: {', '.join(in_draft)}."
        )
    if earlier is not None:
        warnings.append(already_saved(earlier))
    return warnings


def already_saved(earlier: ApplicationRecord) -> str:
    return (
        f"You already saved an application for this posting: #{earlier.id}, on "
        f"{earlier.created_at.astimezone():%Y-%m-%d}."
    )
