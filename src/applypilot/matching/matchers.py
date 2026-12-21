"""Matchers decide, per skill, whether your evidence covers it."""

from applypilot.interfaces import Retriever
from applypilot.schemas import MatchReport, Requirement, SkillMatch
from applypilot.textutils import skill_pattern


class LexicalMatcher:
    """Retrieve the top-k profile chunks for each skill, then call the skill covered only if
    its exact name appears in one of them.

    Strict and easy to explain, but blind to synonyms ("ML" vs "machine learning") and to
    experience described without the keyword.
    """

    def __init__(self, top_k: int = 3) -> None:
        self.top_k = top_k

    def match(self, requirements: list[Requirement], retriever: Retriever) -> MatchReport:
        matches: list[SkillMatch] = []
        for requirement in requirements:
            pattern = skill_pattern(requirement.skill)
            hits = retriever.search(requirement.skill, k=self.top_k)
            supporting = [hit for hit in hits if pattern.search(hit.chunk.text)]
            matches.append(
                SkillMatch(requirement=requirement, covered=bool(supporting), evidence=supporting)
            )
        return MatchReport(matches=matches)


class SemanticMatcher:
    """Retrieve the top-k profile chunks for each skill by embedding similarity, and call the
    skill covered if any of them scores at least ``threshold``.

    Finds evidence written in other words ("image classifier" for machine learning), but a
    single similarity cut-off is crude: related-but-different skills (Docker vs Kubernetes)
    can pass it, and the right value depends on the embedding model. Improvement ideas: an
    LLM judge that reads the evidence, a reranker, or hybrid keyword + vector search.
    """

    def __init__(self, top_k: int = 3, threshold: float = 0.6) -> None:
        self.top_k = top_k
        self.threshold = threshold

    def match(self, requirements: list[Requirement], retriever: Retriever) -> MatchReport:
        matches: list[SkillMatch] = []
        for requirement in requirements:
            hits = retriever.search(requirement.skill, k=self.top_k)
            supporting = [hit for hit in hits if hit.score >= self.threshold]
            matches.append(
                SkillMatch(requirement=requirement, covered=bool(supporting), evidence=supporting)
            )
        return MatchReport(matches=matches)
