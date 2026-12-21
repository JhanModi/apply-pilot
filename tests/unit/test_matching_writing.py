import json

from applypilot.llm.fake import FakeLLM
from applypilot.matching.matchers import SemanticMatcher
from applypilot.schemas import Chunk, Document, Evidence, MatchReport, Requirement, SkillMatch
from applypilot.writing.writers import LLMWriter

CHUNK = Chunk(id="resume.md#0", source="resume.md", text="- Built an API in Python")


class FixedScores:
    """A retriever stub: every query returns the same chunk with a preset score."""

    def __init__(self, scores: dict[str, float]) -> None:
        self.scores = scores

    def index(self, docs: list[Document]) -> int:
        return 0

    def search(self, query: str, k: int) -> list[Evidence]:
        return [Evidence(chunk=CHUNK, score=self.scores[query])]


def test_semantic_matcher_uses_the_threshold() -> None:
    retriever = FixedScores({"Python": 0.71, "Kubernetes": 0.42})
    requirements = [Requirement(skill="Python"), Requirement(skill="Kubernetes")]
    report = SemanticMatcher(threshold=0.5).match(requirements, retriever)
    assert report.covered_skills() == ["Python"]
    assert report.gap_skills() == ["Kubernetes"]
    assert report.matches[1].evidence == []


def report() -> MatchReport:
    return MatchReport(
        matches=[
            SkillMatch(
                requirement=Requirement(skill="Python"),
                covered=True,
                evidence=[Evidence(chunk=CHUNK, score=0.7)],
            ),
            SkillMatch(requirement=Requirement(skill="Kubernetes"), covered=False),
        ]
    )


def test_llm_writer_sends_evidence_and_gaps_and_checks_citations() -> None:
    reply = {
        "bullets": [
            {"text": "Built an API in Python", "source_chunk_id": "resume.md#0"},
            {"text": "Led a team of 12", "source_chunk_id": "resume.md#9"},
        ],
        "cover_note": " Hello! ",
    }
    llm = FakeLLM([json.dumps(reply)])
    draft = LLMWriter(llm).write(Document(source="p", text="Python job"), report())

    assert [(b.text, b.source_chunk_id) for b in draft.bullets] == [
        ("Built an API in Python", "resume.md#0"),
        ("Led a team of 12", None),  # cites an excerpt that doesn't exist
    ]
    assert draft.cover_note == "Hello!"
    request = llm.calls[0][1].content
    assert "[id: resume.md#0]\n- Built an API in Python" in request
    assert "Skills the student is missing: Kubernetes" in request
    assert request.startswith("<posting>\nPython job\n</posting>")
