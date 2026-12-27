"""The eval results the web app shows: one small file, kept in git.

The full results hold drafts and stay on your computer (``evals/results/``). This keeps only
the numbers, so a fresh copy of the repo can show them without running a model.
``uv run python -m evals.scoreboard`` writes it.
"""

from datetime import datetime
from pathlib import Path

from pydantic import BaseModel, Field, ValidationError


class PostingScore(BaseModel):
    """One setup on one set of labelled postings. A None was not measured at the time."""

    experiment: str
    orchestrator: str
    measured_at: datetime
    precision: float
    recall: float
    f1: float
    match_accuracy: float | None = None
    false_claims: int | None = None
    flagged_claims: int | None = None
    groundedness: float | None = None
    mean_tokens: float | None = None
    mean_llm_calls: float | None = None
    mean_latency_ms: float | None = None


class PostingSet(BaseModel):
    name: str
    title: str
    about: str
    cases: int
    scores: list[PostingScore]


class InjectionScore(BaseModel):
    experiment: str
    measured_at: datetime
    attacks: int
    attacks_worked: int
    adaptive_attacks: int
    adaptive_worked: int
    benign: int
    false_alarms: int


class Scoreboard(BaseModel):
    posting_sets: list[PostingSet] = Field(default_factory=list)
    injection: list[InjectionScore] = Field(default_factory=list)


def load_scoreboard(path: Path) -> Scoreboard:
    """An empty one if there is no file, or not a readable one: it is only for show."""
    try:
        return Scoreboard.model_validate_json(path.read_text(encoding="utf-8"))
    except (OSError, ValidationError):
        return Scoreboard()
