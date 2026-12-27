import json
from pathlib import Path

import pytest
from rich.console import Console

from applypilot.approval.approvers import AutoApprover, render_result
from applypilot.components import Components, build_components
from applypilot.config import Settings
from applypilot.errors import TokenLimitError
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


def test_approving_the_same_draft_twice_saves_one_copy(
    components: Components, posting: str
) -> None:
    orchestrator = build_orchestrator(components)
    first = orchestrator.run(posting, approver=AutoApprover(True))
    again = orchestrator.run(posting, approver=AutoApprover(True))

    assert (first.already_saved, first.warnings) == (False, [])
    assert (again.already_saved, again.application_id) == (True, first.application_id)
    [warning] = again.warnings  # said before the question, not after the answer
    assert f"already saved an application for this posting: #{first.application_id}" in warning
    assert len(components.tracker.recent()) == 1


def test_the_made_up_resume_is_never_used_silently(
    settings: Settings, posting: str, tmp_path: Path
) -> None:
    (tmp_path / "example_resume.md").write_text("- Python work", encoding="utf-8")
    own_profile = settings.model_copy(update={"profile_dir": tmp_path})
    result = build_orchestrator(build_components(own_profile)).run(posting)
    assert "made-up example resume" in result.warnings[0]

    (tmp_path / "resume.md").write_text("- My Python work", encoding="utf-8")
    assert build_orchestrator(build_components(own_profile)).run(posting).warnings == []


def test_a_page_without_skills_comes_with_a_warning(settings: Settings, tmp_path: Path) -> None:
    (tmp_path / "menu.txt").write_text("Soup of the day", encoding="utf-8")
    components = build_components(settings.model_copy(update={"data_dir": tmp_path}))
    result = build_orchestrator(components).run(str(tmp_path / "menu.txt"))
    assert "No skills were found" in result.warnings[0]


def test_a_skill_that_could_not_be_checked_comes_with_a_warning(
    settings: Settings, posting: str
) -> None:
    verdict = {"quote": "Python", "reason": "Yes.", "has_skill": True}
    judged = settings.with_components(matcher="llm_judge_cited")
    lacks = {"quote": "", "reason": "No.", "has_skill": False}
    llm = FakeLLM([json.dumps(verdict), "not json", "not json", json.dumps(lacks)])
    result = build_orchestrator(build_components(judged, llm=llm)).run(posting)
    unchecked = result.report.unchecked_skills()
    assert len(unchecked) == 1
    assert result.warnings == [
        f"Could not check these skills, so they count as gaps: {unchecked[0]}."
    ]


def test_the_token_limit_covers_every_stage(settings: Settings, posting: str) -> None:
    limited = settings.with_components(guard="llm", extractor="llm", writer="llm", max_tokens=150)
    extraction = json.dumps({"skills": [{"skill": "Python", "quote": "Python"}]})
    llm = FakeLLM(['{"reason": "", "injected_lines": []}', extraction, "{}"], tokens=100)
    components = build_components(limited, llm=llm)
    with pytest.raises(TokenLimitError, match="used 200 tokens, and the limit is 150"):
        build_orchestrator(components).run(posting, approver=AutoApprover(True))
    assert len(llm.calls) == 2  # the guard and the extractor; the writer was never called
    assert components.tracker.recent() == []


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


def test_a_skill_your_profile_never_names_is_shown_with_what_it_rests_on(
    settings: Settings, posting: str, tmp_path: Path
) -> None:
    quote = "Wrote SQL [b]reports[/b]"
    (tmp_path / "resume.md").write_text(f"- {quote} for a club", encoding="utf-8")
    verdict = json.dumps({"quote": quote, "reason": "Shows it.", "has_skill": True})
    llm = FakeLLM([verdict] * 3)
    judged = settings.with_components(matcher="llm_judge_cited", retriever="hybrid")
    judged = judged.model_copy(update={"profile_dir": tmp_path})
    result = build_orchestrator(build_components(judged, llm=llm)).run(posting)
    assert result.report.covered_skills() == ["Python", "SQL", "Kubernetes"]
    assert result.warnings == [
        "Your profile never names these skills, so check that you have them: Python, Kubernetes.",
        # The template writer lists every covered skill in its cover note.
        "The draft mentions skills your profile doesn't show. Read those sentences closely: "
        "Python, Kubernetes.",
    ]

    console = Console(record=True, width=120)
    render_result(console, result)
    shown = console.export_text()
    assert f'has?  Kubernetes: not named, only: "{quote}"' in shown
    assert "has   SQL: Shows it." in shown
