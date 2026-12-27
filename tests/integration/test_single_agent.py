import json
from typing import Any

from applypilot.approval.approvers import AutoApprover
from applypilot.components import build_components
from applypilot.config import Settings
from applypilot.llm.base import ToolCall
from applypilot.llm.fake import FakeLLM
from applypilot.orchestration import build_orchestrator
from applypilot.schemas import RunResult


def check(skill: str, quote: str = "", id: str = "c") -> ToolCall:
    return ToolCall(
        id=id, name="check_skill", arguments=json.dumps({"skill": skill, "quote": quote})
    )


def draft(excerpt_id: str, text: str = "Built a REST service in Python") -> ToolCall:
    args: dict[str, Any] = {
        "bullets": [{"text": text, "excerpt_id": excerpt_id}],
        "cover_note": "Hello",
    }
    return ToolCall(id="d", name="write_draft", arguments=json.dumps(args))


def run(
    settings: Settings,
    posting: str,
    llm: FakeLLM,
    approve: bool | None = None,
    orchestrator: str = "single_agent",
) -> RunResult:
    components = build_components(settings.with_components(orchestrator=orchestrator), llm=llm)
    approver = None if approve is None else AutoApprover(approve)
    return build_orchestrator(components).run(posting, approver=approver)


def test_agent_checks_skills_then_writes_a_cited_draft(settings: Settings, posting: str) -> None:
    llm = FakeLLM([[check("Python", id="a"), check("Kubernetes", id="b")], [draft("E1")]])
    result = run(settings, posting, llm)

    assert result.stop_reason == "finished"
    assert result.status == "pending_review"
    assert result.report.covered_skills() == ["Python"]
    assert result.report.gap_skills() == ["Kubernetes"]
    assert result.draft.bullets[0].source_chunk_id == result.report.matches[0].evidence[0].chunk.id
    assert [s.name for s in result.trace] == [
        "fetch",
        "parse",
        "guard",
        "think",
        "check_skill",
        "check_skill",
        "think",
        "write_draft",
    ]
    has, missing = (m.content for m in llm.calls[1][-2:])
    assert has.startswith("HAS: Python.\n\n[E1]\n")
    assert missing == "MISSING: Kubernetes. Do not claim it."


def test_tools_refuse_invented_skills_and_wrong_citations(settings: Settings, posting: str) -> None:
    llm = FakeLLM(
        [
            [draft("E1")],  # before checking anything
            [check("Rust"), check("Python"), check("python")],  # not in the posting; a repeat
            [draft("E9")],  # an excerpt it was never shown
            [draft("E1")],
        ]
    )
    result = run(settings, posting, llm)

    assert result.stop_reason == "finished"
    assert [r.skill for r in result.requirements] == ["Python"]
    assert "check_skill first" in llm.calls[1][-1].content
    assert "'Rust' is not in the posting" in llm.calls[2][-3].content
    assert llm.calls[2][-1].content == "python was already checked."
    assert "Unknown excerpt ids ['E9']. You were shown: E1." in llm.calls[3][-1].content


def test_coverage_check_sends_the_agent_back_once(settings: Settings, posting: str) -> None:
    llm = FakeLLM([[check("Python", "Python and SQL")], [draft("E1")], [draft("E1")]])
    result = run(settings, posting, llm, orchestrator="single_agent_coverage")

    assert result.stop_reason == "finished"  # it may insist: the check is a hint, not a wall
    feedback = llm.calls[2][-1].content
    # The skipped line is still untrusted text, so it goes back inside the posting tags.
    assert "<posting>\n- Experience with Kubernetes is a plus\n</posting>" in feedback
    assert "Python and SQL" not in feedback


def test_the_token_limit_stops_the_agent_with_a_warning(settings: Settings, posting: str) -> None:
    limited = settings.with_components(max_tokens=150)
    result = run(limited, posting, FakeLLM([[check("Python")]], tokens=100), approve=True)
    assert result.stop_reason == "token_limit"
    assert result.report.covered_skills() == ["Python"]  # what it had found is still there
    assert "reached the token limit" in result.warnings[0]
    assert result.application_id is None


def test_nothing_is_saved_without_a_draft_or_a_yes(settings: Settings, posting: str) -> None:
    nothing = run(settings, posting, FakeLLM(["Hello!"]), approve=True)
    [warning] = nothing.warnings  # the agent gave up; that says nothing about the posting
    assert "stopped using its tools" in warning

    no_draft = run(settings, posting, FakeLLM([[check("Python")]]), approve=True)
    assert (no_draft.stop_reason, no_draft.status) == ("max_steps", "rejected")
    assert no_draft.application_id is None

    script = [[check("Python")], [draft("E1")]]
    assert run(settings, posting, FakeLLM(script), approve=False).application_id is None
    assert run(settings, posting, FakeLLM(script), approve=True).application_id is not None
