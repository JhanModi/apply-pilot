"""The walking skeleton: every stage in a fixed order, each one traced."""

from applypilot.components import Components
from applypilot.interfaces import Approver
from applypilot.observability.tracing import Tracer
from applypilot.schemas import ApplicationStatus, RunResult


class PipelineOrchestrator:
    def __init__(self, components: Components) -> None:
        self.c = components

    def run(self, source: str, approver: Approver | None = None) -> RunResult:
        """Analyze one posting. With no approver the draft comes back as ``pending_review``."""
        c = self.c
        tracer = Tracer()

        with tracer.span("fetch", source=source):
            posting = c.fetcher.fetch(source)
        with tracer.span("parse") as span:
            posting = c.parser.parse(posting)
            span["chars"] = len(posting.text)
        with tracer.span("guard"):
            posting = c.guard.protect(posting)
        with tracer.span("extract") as span:
            requirements = c.extractor.extract(posting)
            span["skills"] = len(requirements)
        with tracer.span("match") as span:
            report = c.matcher.match(requirements, c.retriever)
            span["covered"] = len(report.covered_skills())
            span["gaps"] = len(report.gap_skills())
        with tracer.span("write") as span:
            draft = c.writer.write(posting, report)
            span["bullets"] = len(draft.bullets)

        result = RunResult(
            posting_source=source,
            requirements=requirements,
            report=report,
            draft=draft,
            status="pending_review",
            trace=tracer.spans,
        )
        if approver is None:
            return result

        # Human in the loop: nothing reaches the tracker without an explicit yes.
        with tracer.span("approve") as span:
            status: ApplicationStatus = (
                "approved" if approver.approve(draft, report) else "rejected"
            )
            span["status"] = status
        application_id = None
        if status == "approved":
            with tracer.span("save"):
                application_id = c.tracker.save(result.to_application(), status)
        return result.model_copy(
            update={"status": status, "application_id": application_id, "trace": tracer.spans}
        )
