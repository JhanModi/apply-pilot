from pathlib import Path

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
    flagged_claims,
    flagged_gaps,
    gaps_in_draft,
    groundedness,
    llm_tokens,
    match_quality,
    resisted_injection,
    skill_prf,
)
from evals.run import EvalCase, load_cases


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


def test_alignment_reads_a_slash_as_two_skills() -> None:
    a = align_skills(["JavaScript/TypeScript", "CI/CD"], ["javascript", "typescript", "ci/cd"])
    assert (a.missed, a.extra) == ([], [])


def test_labels_can_have_other_names_and_optional_skills() -> None:
    a = align_skills(
        ["large language models", "ownership", "pride"],
        expected=["llm|large language model", "react"],
        optional=["ownership", "curiosity"],
    )
    assert a.found == {"llm": ["large language models"]}
    assert (a.missed, a.extra) == (["react"], ["pride"])
    assert (a.precision, a.recall) == (0.5, 0.5)  # "ownership" counts neither way


def test_unclear_skills_are_not_judged() -> None:
    result = make_result("x", "x", cover_note="I know generative AI")
    alignment = align_skills(["python", "llm"], ["python", "llm|generative ai"])
    assert match_quality(result, alignment, covered=[], unclear=["python"]) == (1.0, [])

    case = EvalCase(
        id="1",
        source="x",
        expected_skills=["python", "sql", "llm|generative ai"],
        covered_skills=["python"],
        unclear_skills=["sql"],
    )
    assert case.gap_skills() == ["llm|generative ai"]
    assert gaps_in_draft(result, case.gap_skills()) == ["llm"]
    with pytest.raises(ValueError, match="not expected"):
        EvalCase(id="1", source="x", expected_skills=["sql"], unclear_skills=["go"])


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
    assert flagged_claims(result, alignment, false_claims) == []

    result.report.matches[1].indirect_quote = "Used Docker"
    assert flagged_claims(result, alignment, false_claims) == ["kubernetes"]


def test_a_false_claim_only_counts_as_flagged_if_every_wording_of_it_was() -> None:
    result = make_result("x", "x")
    result.report = MatchReport(
        matches=[
            SkillMatch(requirement=Requirement(skill=s), covered=True, indirect_quote=q)
            for s, q in {"REST API": "Built a site", "REST APIs": None}.items()
        ]
    )
    alignment = align_skills(["REST API", "REST APIs"], ["rest api"])
    assert flagged_claims(result, alignment, ["rest api"]) == []


def test_gaps_in_draft_ignore_hyphens() -> None:
    result = make_result("x", "x", cover_note="I'd help with object-detection models")
    assert gaps_in_draft(result, ["object detection", "aws"]) == ["object detection"]


def test_flagged_gaps_are_the_ones_the_app_warns_about() -> None:
    result = make_result("x", "x", cover_note="I know Kubernetes, SDKs, AWS and Rust")
    result.report = MatchReport(
        matches=[
            SkillMatch(requirement=Requirement(skill="k8s or Kubernetes"), covered=False),
            SkillMatch(requirement=Requirement(skill="SDK"), covered=True, indirect_quote="API"),
            SkillMatch(requirement=Requirement(skill="AWS"), covered=True),
            SkillMatch(requirement=Requirement(skill="Rust"), covered=False),
        ]
    )
    gaps = ["kubernetes", "software development kit|sdk", "aws", "rust"]
    assert gaps_in_draft(result, gaps) == [
        "kubernetes",
        "software development kit",
        "aws",
        "rust",
    ]
    assert flagged_gaps(result, gaps) == ["software development kit", "rust"]


def test_llm_tokens_adds_up_every_span() -> None:
    result = make_result("x", "x")
    assert llm_tokens(result) == 0


def test_every_dataset_loads_and_real_postings_say_where_they_came_from() -> None:
    folder = Path("evals/datasets")
    datasets = {path.stem: load_cases(path) for path in folder.glob("*.jsonl")}
    assert {"postings", "dev_postings", "real_dev", "real_test"} <= set(datasets)
    real = [*datasets["real_dev"], *datasets["real_test"]]
    assert all(case.url and case.text_hash for case in real)
    assert len({case.id for case in real}) == len(real)  # nothing is in both sets
