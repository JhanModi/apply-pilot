"""Domain models. Components only talk to each other through these types."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from applypilot.observability.tracing import SpanRecord

Trust = Literal["trusted", "untrusted"]
ApplicationStatus = Literal["pending_review", "approved", "rejected"]
# Why a run ended. A pipeline finishes or raises an error; an agent can also stop early with
# what it has so far, and then the draft may be missing or incomplete.
StopReason = Literal["finished", "max_steps", "no_tool_call", "token_limit", "context_full"]
# How far an application you saved has come. You set it; nothing here is ever sent for you.
Stage = Literal["saved", "applied", "interviewing", "offer", "not_selected", "withdrawn"]


class PostingLine(BaseModel):
    """One line of the posting as it was found. ``removed``: the guard took it out, so no
    later stage read it."""

    text: str
    removed: bool = False


class Document(BaseModel):
    """A piece of text and where it came from.

    ``trust`` is the provenance flag. Job postings are untrusted web content (they can hide
    prompt-injection text); your own resume and notes are trusted.
    """

    source: str
    text: str
    trust: Trust = "untrusted"
    title: str = ""  # the page's own name for itself, to show; no model reads it
    lines: list[PostingLine] = Field(default_factory=list)  # a posting, before the guard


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
    checked: bool = True  # False: the check itself failed, so "not covered" is only a guess
    evidence: list[Evidence] = Field(default_factory=list)
    reason: str | None = None  # a matcher's explanation, when it gives one
    quote: str | None = None  # the profile words the matcher pointed at, when it does that
    # Set when the only proof is a line that never names the skill: a person should check it.
    indirect_quote: str | None = None


class MatchReport(BaseModel):
    matches: list[SkillMatch] = Field(default_factory=list)

    def covered_skills(self) -> list[str]:
        return [m.requirement.skill for m in self.matches if m.covered]

    def gap_skills(self) -> list[str]:
        return [m.requirement.skill for m in self.matches if not m.covered]

    def unchecked_skills(self) -> list[str]:
        return [m.requirement.skill for m in self.matches if not m.checked]

    def indirect_skills(self) -> list[str]:
        return [m.requirement.skill for m in self.matches if m.indirect_quote]


class DraftBullet(BaseModel):
    text: str
    source_chunk_id: str | None = None  # provenance: which profile chunk backs this bullet


class Draft(BaseModel):
    bullets: list[DraftBullet] = Field(default_factory=list)
    cover_note: str = ""

    def as_text(self) -> str:
        return "\n".join([*(b.text for b in self.bullets), self.cover_note])

    def is_empty(self) -> bool:
        return not self.as_text().strip()


class ApplicationCreate(BaseModel):
    """What gets saved to the tracker once you approve a draft."""

    posting_source: str
    title: str = ""
    skills: list[str]
    gaps: list[str]
    draft: Draft


class StageChange(BaseModel):
    stage: Stage
    at: datetime


class ApplicationRecord(ApplicationCreate):
    id: int
    status: ApplicationStatus
    created_at: datetime
    stage: Stage = "saved"
    history: list[StageChange] = Field(default_factory=list)  # oldest first


class SaveReceipt(BaseModel):
    """The tracker's answer to a save. Saving the same thing again returns the first id."""

    id: int
    is_new: bool


class RunResult(BaseModel):
    """Everything one run produced. Every orchestrator returns this, so evals can compare them."""

    posting_source: str
    title: str = ""
    posting: list[PostingLine] = Field(default_factory=list)
    requirements: list[Requirement]
    report: MatchReport
    draft: Draft
    status: ApplicationStatus
    application_id: int | None = None
    already_saved: bool = False  # approved, but this exact application was in the tracker
    stop_reason: StopReason = "finished"
    warnings: list[str] = Field(default_factory=list)  # what to know before you approve
    trace: list[SpanRecord] = Field(default_factory=list)

    def to_application(self) -> ApplicationCreate:
        return ApplicationCreate(
            posting_source=self.posting_source,
            title=self.title,
            skills=[r.skill for r in self.requirements],
            gaps=self.report.gap_skills(),
            draft=self.draft,
        )
