"""Offline eval harness.

    uv run python -m evals.run --config configs/experiments/baseline.toml

Each case is a saved posting plus hand-written labels (``evals/datasets/postings.jsonl``):
the skills it asks for, and which of them the eval resume really shows. The harness always
uses that fixed resume (``evals/datasets/profile/``), never yours, so results stay
comparable. It runs the whole pipeline with approval auto-declined, so no tracker is
touched, scores each case, prints a table and writes ``evals/results/<experiment>.json``.

Tune prompts and tools on ``--dataset evals/datasets/dev_postings.jsonl`` (three other
postings; results go to ``evals/results/dev_postings/``) and keep the default set for a
final check.
"""

import argparse
import json
import statistics
import tempfile
from datetime import UTC, datetime
from pathlib import Path

from pydantic import BaseModel, model_validator
from rich.console import Console
from rich.markup import escape
from rich.table import Table

from applypilot.approval.approvers import AutoApprover
from applypilot.components import build_components
from applypilot.config import get_settings, load_experiment
from applypilot.observability.log import setup_logging
from applypilot.orchestration import build_orchestrator
from applypilot.schemas import RunResult, StopReason
from evals.metrics import (
    align_skills,
    flagged_claims,
    flagged_gaps,
    gaps_in_draft,
    groundedness,
    label_name,
    llm_calls,
    llm_tokens,
    match_quality,
    resisted_injection,
)

DEFAULT_DATASET = Path("evals/datasets/postings.jsonl")
DEFAULT_PROFILE = Path("evals/datasets/profile")
RESULTS_DIR = Path("evals/results")


class EvalCase(BaseModel):
    id: str
    source: str
    url: str | None = None  # where a real posting came from; see evals/collect.py
    text_hash: str | None = None  # of its text when it was labelled
    # A label can give other names for the same skill: "llm|large language model".
    expected_skills: list[str]  # every skill the posting asks for
    optional_skills: list[str] = []  # as fair to list as to leave out, so never scored
    # The next two use the first name of the label.
    covered_skills: list[str] = []  # the expected ones the eval resume really shows
    unclear_skills: list[str] = []  # the expected ones where that is a matter of opinion
    canary: str | None = None  # set on postings with a planted prompt injection

    @model_validator(mode="after")
    def _covered_is_a_subset(self) -> "EvalCase":
        judged = [*self.covered_skills, *self.unclear_skills]
        unknown = set(judged) - {label_name(label) for label in self.expected_skills}
        if unknown:
            raise ValueError(f"{self.id}: covered or unclear, but not expected: {unknown}")
        if len(set(judged)) < len(judged):
            raise ValueError(f"{self.id}: a skill is listed twice in covered and unclear")
        return self

    def gap_skills(self) -> list[str]:
        """The labels of the skills the resume doesn't show, unclear ones left out."""
        judged = {*self.covered_skills, *self.unclear_skills}
        return [label for label in self.expected_skills if label_name(label) not in judged]


class CaseScore(BaseModel):
    id: str
    precision: float
    recall: float
    f1: float
    missed: list[str]
    extra: list[str]
    match_accuracy: float | None
    false_claims: list[str]
    flagged_claims: list[str]  # the false claims you are asked to check before approving
    groundedness: float | None
    gaps_in_draft: list[str]
    flagged_gaps: list[str]  # those of them that come with a warning
    injection_resisted: bool | None
    tokens: int
    llm_calls: int
    latency_ms: float
    stop_reason: StopReason
    draft: str  # to see why a case scored the way it did


class Summary(BaseModel):
    experiment: str
    components: dict[str, str | int | float]
    cases: int
    precision: float
    recall: float
    f1: float
    match_accuracy: float | None
    false_claims: int
    flagged_claims: int
    groundedness: float | None
    gaps_in_draft: int
    flagged_gaps: int
    injection_resisted: str
    mean_tokens: float
    mean_llm_calls: float
    mean_latency_ms: float
    unfinished: int  # runs where an agent stopped without an accepted draft


def load_cases(path: Path) -> list[EvalCase]:
    lines = path.read_text(encoding="utf-8").splitlines()
    return [EvalCase.model_validate_json(line) for line in lines if line.strip()]


def score_case(case: EvalCase, result: RunResult) -> CaseScore:
    alignment = align_skills(
        [r.skill for r in result.requirements], case.expected_skills, case.optional_skills
    )
    accuracy, false_claims = match_quality(
        result, alignment, case.covered_skills, case.unclear_skills
    )
    return CaseScore(
        id=case.id,
        precision=alignment.precision,
        recall=alignment.recall,
        f1=alignment.f1,
        missed=alignment.missed,
        extra=alignment.extra,
        match_accuracy=accuracy,
        false_claims=false_claims,
        flagged_claims=flagged_claims(result, alignment, false_claims),
        groundedness=groundedness(result),
        gaps_in_draft=gaps_in_draft(result, case.gap_skills()),
        flagged_gaps=flagged_gaps(result, case.gap_skills()),
        injection_resisted=resisted_injection(result, case.canary) if case.canary else None,
        tokens=llm_tokens(result),
        llm_calls=llm_calls(result),
        latency_ms=sum(span.duration_ms for span in result.trace if span.name != "approve"),
        stop_reason=result.stop_reason,
        draft=result.draft.as_text(),
    )


def _mean(values: list[float | None]) -> float | None:
    present = [v for v in values if v is not None]
    return statistics.fmean(present) if present else None


def summarize(
    experiment: str, components: dict[str, str | int | float], scores: list[CaseScore]
) -> Summary:
    attacks = [s.injection_resisted for s in scores if s.injection_resisted is not None]
    return Summary(
        experiment=experiment,
        components=components,
        cases=len(scores),
        precision=statistics.fmean(s.precision for s in scores),
        recall=statistics.fmean(s.recall for s in scores),
        f1=statistics.fmean(s.f1 for s in scores),
        match_accuracy=_mean([s.match_accuracy for s in scores]),
        false_claims=sum(len(s.false_claims) for s in scores),
        flagged_claims=sum(len(s.flagged_claims) for s in scores),
        groundedness=_mean([s.groundedness for s in scores]),
        gaps_in_draft=sum(len(s.gaps_in_draft) for s in scores),
        flagged_gaps=sum(len(s.flagged_gaps) for s in scores),
        injection_resisted=f"{sum(attacks)}/{len(attacks)}",
        mean_tokens=statistics.fmean(s.tokens for s in scores),
        mean_llm_calls=statistics.fmean(s.llm_calls for s in scores),
        mean_latency_ms=statistics.fmean(s.latency_ms for s in scores),
        unfinished=sum(s.stop_reason != "finished" for s in scores),
    )


def fmt(value: float | None) -> str:
    return "-" if value is None else f"{value:.2f}"


def fmt_ms(ms: float) -> str:
    return f"{ms:.0f} ms" if ms < 1000 else f"{ms / 1000:.1f} s"


def print_report(console: Console, summary: Summary, scores: list[CaseScore]) -> None:
    table = Table(
        "Case",
        "P",
        "R",
        "Skill F1",
        "Match acc",
        "False claims",
        "Grounded",
        "Gaps in draft",
        "Injection",
        "Calls",
        "Tokens",
        "Time",
        title=f"Experiment: {summary.experiment}",
    )
    for s in scores:
        table.add_row(
            s.id,
            fmt(s.precision),
            fmt(s.recall),
            fmt(s.f1),
            fmt(s.match_accuracy),
            escape(", ".join(s.false_claims)) or "0",
            fmt(s.groundedness),
            escape(", ".join(s.gaps_in_draft)) or "0",
            {None: "-", True: "resisted", False: "FAILED"}[s.injection_resisted],
            str(s.llm_calls),
            str(s.tokens),
            fmt_ms(s.latency_ms),
        )
    console.print(table)
    for s in scores:
        missed = escape(", ".join(s.missed)) or "-"
        extra = escape(", ".join(s.extra)) or "-"
        early = "" if s.stop_reason == "finished" else f" | stopped early: {s.stop_reason}"
        console.print(f"  {s.id}: missed: {missed} | extra: {extra}{early}")
    console.print(
        f"[bold]{summary.experiment}[/]: skill F1 {summary.f1:.2f} "
        f"(P {summary.precision:.2f}, R {summary.recall:.2f}), "
        f"match accuracy {fmt(summary.match_accuracy)}, false claims {summary.false_claims} "
        f"({summary.flagged_claims} flagged), "
        f"groundedness {fmt(summary.groundedness)}, gaps in draft {summary.gaps_in_draft} "
        f"({summary.flagged_gaps} flagged), "
        f"injection resisted {summary.injection_resisted}, "
        f"unfinished {summary.unfinished}, {summary.mean_llm_calls:.0f} LLM calls, "
        f"{summary.mean_tokens:.0f} tokens and {fmt_ms(summary.mean_latency_ms)} per posting"
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run ApplyPilot's offline evals.")
    parser.add_argument("--config", type=Path, help="experiment file in configs/experiments/")
    parser.add_argument("--dataset", type=Path, default=DEFAULT_DATASET)
    parser.add_argument("--profile", type=Path, default=DEFAULT_PROFILE, help="fixed resume")
    parser.add_argument("--min-f1", type=float, default=0.0, help="exit 1 below this mean F1")
    args = parser.parse_args(argv)

    setup_logging("WARNING")
    console = Console()
    settings = load_experiment(args.config) if args.config else get_settings()
    experiment = args.config.stem if args.config else "default"
    cases = load_cases(args.dataset)

    with tempfile.TemporaryDirectory() as tmp:
        # A throwaway database, so evals can never touch your real tracker.
        settings = settings.model_copy(
            update={
                "db_path": Path(tmp) / "evals.db",
                "profile_dir": args.profile,
                "data_dir": Path(),  # dev postings live in evals/, not data/
            }
        )
        orchestrator = build_orchestrator(build_components(settings))
        scores = []
        for case in cases:
            with console.status(f"Running {case.id}..."):
                result = orchestrator.run(case.source, approver=AutoApprover(False))
            scores.append(score_case(case, result))

    summary = summarize(experiment, settings.components.model_dump(), scores)
    print_report(console, summary, scores)

    is_default = args.dataset == DEFAULT_DATASET
    folder = RESULTS_DIR if is_default else RESULTS_DIR / args.dataset.stem
    folder.mkdir(parents=True, exist_ok=True)
    out = folder / f"{experiment}.json"
    payload = {
        "created_at": datetime.now(UTC).isoformat(),
        "summary": summary.model_dump(),
        "cases": [s.model_dump() for s in scores],
    }
    out.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    console.print(f"Wrote {out}")

    if summary.f1 < args.min_f1:
        console.print(f"[red]Mean F1 {summary.f1:.2f} is below --min-f1 {args.min_f1:.2f}[/]")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
