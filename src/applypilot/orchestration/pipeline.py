"""The fixed pipeline: every stage in the same order, each one traced."""

from applypilot.components import Components
from applypilot.interfaces import Approver
from applypilot.llm.budget import token_limit
from applypilot.observability.tracing import Tracer
from applypilot.orchestration.steps import load_posting, review_and_save
from applypilot.schemas import RunResult


class PipelineOrchestrator:
    def __init__(self, components: Components) -> None:
        self.c = components

    def run(self, source: str, approver: Approver | None = None) -> RunResult:
        """Analyze one posting. With no approver the draft comes back as ``pending_review``."""
        tracer = Tracer()
        with token_limit(self.c.settings.components.max_tokens):
            result = self._draft(tracer, source)
        return review_and_save(self.c, tracer, result, approver)

    def _draft(self, tracer: Tracer, source: str) -> RunResult:
        c = self.c
        posting = load_posting(c, tracer, source)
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

        return RunResult(
            posting_source=source,
            title=posting.title,
            posting=posting.lines,
            requirements=requirements,
            report=report,
            draft=draft,
            status="pending_review",
            trace=tracer.spans,
        )
