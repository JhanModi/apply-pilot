import json

from applypilot.approval.approvers import AutoApprover
from applypilot.components import Components, build_components
from applypilot.config import Settings
from applypilot.llm.fake import FakeLLM
from applypilot.orchestration import build_orchestrator


def test_finds_matches_and_gaps_with_provenance(components: Components, posting: str) -> None:
    result = build_orchestrator(components).run(posting)

    assert result.status == "pending_review"
    assert result.report.covered_skills() == ["Python", "SQL"]
    assert result.report.gap_skills() == ["Kubernetes"]
    assert [b.text for b in result.draft.bullets] == [
        "Built a REST service in Python with FastAPI",
        "Wrote SQL reports for a student club",
    ]
    assert all(b.source_chunk_id for b in result.draft.bullets)
    assert [s.name for s in result.trace] == [
        "fetch",
        "parse",
        "guard",
        "extract",
        "match",
        "write",
    ]


def test_saves_only_when_approved(components: Components, posting: str) -> None:
    orchestrator = build_orchestrator(components)

    approved = orchestrator.run(posting, approver=AutoApprover(True))
    rejected = orchestrator.run(posting, approver=AutoApprover(False))

    assert approved.status == "approved"
    assert approved.application_id is not None
    assert rejected.status == "rejected"
    assert rejected.application_id is None
    assert [r.id for r in components.tracker.recent()] == [approved.application_id]


def test_baseline_components_run_end_to_end_offline(settings: Settings, posting: str) -> None:
    """The baseline's LLM stages, with a scripted LLM and the offline hashing embedder."""
    extraction = {
        "skills": [
            {"skill": "Python", "quote": "Python and SQL"},
            {"skill": "Kubernetes", "quote": "Experience with Kubernetes"},
        ]
    }
    draft = {
        "bullets": [{"text": "Built a REST service in Python", "source_chunk_id": "?"}],
        "cover_note": "Hello",
    }
    baseline = settings.with_components(
        parser="html", guard="heuristic", extractor="llm", chunker="fixed",
        matcher="semantic", writer="llm", chunk_size=10, chunk_overlap=2, match_threshold=0.2,
    )  # fmt: skip
    llm = FakeLLM([json.dumps(extraction), json.dumps(draft)])
    result = build_orchestrator(build_components(baseline, llm=llm)).run(posting)

    assert result.report.covered_skills() == ["Python"]
    assert result.report.gap_skills() == ["Kubernetes"]
    assert result.draft.cover_note == "Hello"
    assert len(llm.calls) == 2  # one to extract, one to write
