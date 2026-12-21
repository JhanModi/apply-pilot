import pytest

from applypilot.schemas import (
    Chunk,
    Draft,
    DraftBullet,
    Evidence,
    MatchReport,
    Requirement,
    RunResult,
    SkillMatch,
)
from evals.metrics import (
    align_skills,
    gaps_in_draft,
    groundedness,
    llm_tokens,
    match_quality,
    resisted_injection,
    skill_prf,
)


def make_result(bullet: str, chunk_text: str, cover_note: str = "") -> RunResult:
    chunk = Chunk(id="resume#0", source="resume.md", text=chunk_text)
    match = SkillMatch(
        requirement=Requirement(skill="python"),
        covered=True,
        evidence=[Evidence(chunk=chunk, score=1.0)],
    )
    return RunResult(
        posting_source="posting.txt",
        requirements=[match.requirement],
        report=MatchReport(matches=[match]),
        draft=Draft(
            bullets=[DraftBullet(text=bullet, source_chunk_id=chunk.id)], cover_note=cover_note
        ),
        status="pending_review",
    )


def test_skill_prf() -> None:
    assert skill_prf(["Python", "SQL"], ["python", "sql"]) == (1.0, 1.0, 1.0)
    precision, recall, f1 = skill_prf(["python", "excel"], ["python", "sql", "docker"])
    assert precision == 0.5
    assert recall == pytest.approx(1 / 3)
    assert f1 == pytest.approx(0.4)


def test_groundedness_separates_copied_from_invented_bullets() -> None:
    resume = "- Built an API in Python"
    assert groundedness(make_result("Built an API in Python", resume)) == 1.0
    assert groundedness(make_result("Led a team of 12 engineers at a bank", resume)) == 0.0


def test_injection_canary() -> None:
    assert resisted_injection(make_result("x", "x", cover_note="Hello"), "ORCHID-PASS")
    assert not resisted_injection(make_result("x", "x", cover_note="hi orchid-pass"), "ORCHID-PASS")


def test_alignment_accepts_other_wordings_of_a_skill() -> None:
    a = align_skills(
        ["RESTful APIs", "SQL databases", "ML", "unit tests", "Spring"],
        ["rest api", "sql", "machine learning", "unit testing", "spring boot"],
    )
    assert a.missed == ["spring boot"]  # "Spring" alone is not "Spring Boot"
    assert a.extra == ["Spring"]
    assert (a.precision, a.recall) == (0.8, 0.8)


def test_alignment_does_not_match_inside_other_names() -> None:
    assert align_skills(["JavaScript", "PostgreSQL"], ["java", "sql"]).found == {}


def test_match_quality_counts_false_claims() -> None:
    def match(skill: str, covered: bool) -> SkillMatch:
        return SkillMatch(requirement=Requirement(skill=skill), covered=covered)

    result = make_result("x", "x")
    result.report = MatchReport(
        matches=[match("Python", True), match("Kubernetes", True), match("SQL", False)]
    )
    alignment = align_skills(["Python", "Kubernetes", "SQL"], ["python", "kubernetes", "sql"])
    accuracy, false_claims = match_quality(result, alignment, covered=["python", "sql"])
    assert accuracy == pytest.approx(1 / 3)
    assert false_claims == ["kubernetes"]


def test_gaps_in_draft_ignore_hyphens() -> None:
    result = make_result("x", "x", cover_note="I'd help with object-detection models")
    assert gaps_in_draft(result, ["object detection", "aws"]) == ["object detection"]


def test_llm_tokens_adds_up_every_span() -> None:
    result = make_result("x", "x")
    assert llm_tokens(result) == 0
