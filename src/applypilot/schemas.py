"""Domain models. Components only talk to each other through these types."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from applypilot.observability.tracing import SpanRecord

Trust = Literal["trusted", "untrusted"]
ApplicationStatus = Literal["pending_review", "approved", "rejected"]
# Why a run ended. A pipeline always finishes; an agent can also run out of steps or stop
# calling tools, and then the draft may be missing or incomplete.
StopReason = Literal["finished", "max_steps", "no_tool_call"]


class Document(BaseModel):
    """A piece of text and where it came from.

    ``trust`` is the provenance flag. Job postings are untrusted web content (they can hide
    prompt-injection text); your own resume and notes are trusted.
    """

    source: str
    text: str
    trust: Trust = "untrusted"


class Requirement(BaseModel):
    """One skill the posting asks for."""

    skill: str
    quote: str | None = None  # the posting line it came from, for explanations and debugging


class Chunk(BaseModel):
    """A retrievable slice of one of your profile documents."""

    id: str
    source: str
    text: str


class Evidence(BaseModel):
    chunk: Chunk
    score: float


class SkillMatch(BaseModel):
    requirement: Requirement
    covered: bool
    evidence: list[Evidence] = Field(default_factory=list)
    reason: str | None = None  # a matcher's explanation, when it gives one


class MatchReport(BaseModel):
    matches: list[SkillMatch] = Field(default_factory=list)

    def covered_skills(self) -> list[str]:
        return [m.requirement.skill for m in self.matches if m.covered]

    def gap_skills(self) -> list[str]:
        return [m.requirement.skill for m in self.matches if not m.covered]


class DraftBullet(BaseModel):
    text: str
    source_chunk_id: str | None = None  # provenance: which profile chunk backs this bullet


class Draft(BaseModel):
    bullets: list[DraftBullet] = Field(default_factory=list)
    cover_note: str = ""

    def as_text(self) -> str:
        return "\n".join([*(b.text for b in self.bullets), self.cover_note])


class ApplicationCreate(BaseModel):
    """What gets saved to the tracker once you approve a draft."""

    posting_source: str
    skills: list[str]
    gaps: list[str]
    draft: Draft


class ApplicationRecord(ApplicationCreate):
    id: int
    status: ApplicationStatus
    created_at: datetime


class RunResult(BaseModel):
    """Everything one run produced. Every orchestrator returns this, so evals can compare them."""

    posting_source: str
    requirements: list[Requirement]
    report: MatchReport
    draft: Draft
    status: ApplicationStatus
    application_id: int | None = None
    stop_reason: StopReason = "finished"
    trace: list[SpanRecord] = Field(default_factory=list)

    def to_application(self) -> ApplicationCreate:
        return ApplicationCreate(
            posting_source=self.posting_source,
            skills=[r.skill for r in self.requirements],
            gaps=self.report.gap_skills(),
            draft=self.draft,
        )
