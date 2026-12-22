"""Matching on its own, on a separate dev set: tune here, report on the end-to-end evals.

    uv run python -m evals.matching --config configs/experiments/baseline.toml --sweep

The dev set (``evals/datasets/matching/``) is a different resume plus 33 skills labelled
"has" or "lacks", with traps such as JavaScript vs. Java and Flask vs. Django. It feeds the
matcher the skill names directly, so extraction mistakes can't blur the result.

Why a separate set: if you pick thresholds or prompts by looking at the end-to-end eval,
its numbers stop telling you how the app does on postings it hasn't seen. Choose on dev,
then check once on the end-to-end eval.

``--sweep`` (semantic matcher): the accuracy at every threshold, from each skill's best
similarity score, so you can pick the threshold from data instead of by eye.
"""

import argparse
import json
import tempfile
from datetime import UTC, datetime
from pathlib import Path

from pydantic import BaseModel
from rich.console import Console
from rich.markup import escape
from rich.table import Table

from applypilot.components import Components, build_components
from applypilot.config import get_settings, load_experiment
from applypilot.observability.log import setup_logging
from applypilot.observability.tracing import Tracer
from applypilot.schemas import Requirement
from evals.run import fmt_ms

DEFAULT_DATASET = Path("evals/datasets/matching")
RESULTS_DIR = Path("evals/results/matching")


class LabelledSkill(BaseModel):
    skill: str
    has: bool
    why: str = ""


class MatchingScore(BaseModel):
    experiment: str
    accuracy: float
    precision: float  # of the skills it said you have, how many you really have
    recall: float  # of the skills you have, how many it found
    false_claims: list[str]
    misses: list[str]
    tokens: int
    latency_ms: float


def load_labels(dataset: Path) -> list[LabelledSkill]:
    lines = (dataset / "skills.jsonl").read_text(encoding="utf-8").splitlines()
    return [LabelledSkill.model_validate_json(line) for line in lines if line.strip()]


def best_scores(components: Components, labels: list[LabelledSkill]) -> dict[str, float]:
    """Each skill's highest similarity to any profile chunk."""
    scores = {}
    for label in labels:
        hits = components.retriever.search(label.skill, k=1)
        scores[label.skill] = hits[0].score if hits else 0.0
    return scores


def sweep(scores: dict[str, float], labels: list[LabelledSkill]) -> list[tuple[float, float]]:
    """(threshold, accuracy) for thresholds 0.30 to 0.80 in steps of 0.01."""
    results = []
    for step in range(30, 81):
        threshold = step / 100
        right = sum((scores[label.skill] >= threshold) == label.has for label in labels)
        results.append((threshold, right / len(labels)))
    return results


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Evaluate the matcher on the dev set.")
    parser.add_argument("--config", type=Path, help="experiment file in configs/experiments/")
    parser.add_argument("--dataset", type=Path, default=DEFAULT_DATASET)
    parser.add_argument("--sweep", action="store_true", help="accuracy at every threshold")
    args = parser.parse_args(argv)

    setup_logging("WARNING")
    console = Console()
    settings = load_experiment(args.config) if args.config else get_settings()
    experiment = args.config.stem if args.config else "default"
    labels = load_labels(args.dataset)

    with tempfile.TemporaryDirectory() as tmp:
        settings = settings.model_copy(
            update={"db_path": Path(tmp) / "evals.db", "profile_dir": args.dataset / "profile"}
        )
        components = build_components(settings)
        tracer = Tracer()
        with tracer.span("match") as span, console.status("Matching..."):
            requirements = [Requirement(skill=label.skill) for label in labels]
            report = components.matcher.match(requirements, components.retriever)
        scores = best_scores(components, labels)

    decided = {m.requirement.skill: m for m in report.matches}
    table = Table("Skill", "Label", "Said", "", "Top score", "Reason", title=experiment)
    for label in labels:
        match = decided[label.skill]
        table.add_row(
            escape(label.skill),
            "has" if label.has else "lacks",
            "has" if match.covered else "lacks",
            "[green]ok[/]" if match.covered == label.has else "[red]WRONG[/]",
            f"{scores[label.skill]:.2f}",
            escape(match.reason or ""),
        )
    console.print(table)

    said_has = [label for label in labels if decided[label.skill].covered]
    has = [label for label in labels if label.has]
    score = MatchingScore(
        experiment=experiment,
        accuracy=sum(decided[lb.skill].covered == lb.has for lb in labels) / len(labels),
        precision=sum(lb.has for lb in said_has) / len(said_has) if said_has else 0.0,
        recall=sum(decided[lb.skill].covered for lb in has) / len(has) if has else 0.0,
        false_claims=[lb.skill for lb in said_has if not lb.has],
        misses=[lb.skill for lb in has if not decided[lb.skill].covered],
        tokens=int(span.get("input_tokens", 0)) + int(span.get("output_tokens", 0)),
        latency_ms=tracer.spans[0].duration_ms,
    )
    console.print(
        f"[bold]{experiment}[/]: accuracy {score.accuracy:.2f} "
        f"(precision {score.precision:.2f}, recall {score.recall:.2f}) on {len(labels)} skills, "
        f"{len(score.false_claims)} false claims, {score.tokens} tokens, "
        f"{fmt_ms(score.latency_ms)}\n"
        f"  false claims: {escape(', '.join(score.false_claims)) or '-'}\n"
        f"  misses: {escape(', '.join(score.misses)) or '-'}"
    )

    if args.sweep:
        curve = sweep(scores, labels)
        best_accuracy = max(acc for _, acc in curve)
        ties = [t for t, acc in curve if acc == best_accuracy]
        middle = ties[len(ties) // 2]  # the middle of the best range is the safest pick
        console.print(
            "Threshold sweep: "
            + "  ".join(f"{t:.2f}->{acc:.2f}" for t, acc in curve if round(t * 100) % 5 == 0)
        )
        console.print(
            f"Best accuracy {best_accuracy:.2f} for thresholds {ties[0]:.2f} to {ties[-1]:.2f}; "
            f"middle: [bold]{middle:.2f}[/]"
        )

    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    out = RESULTS_DIR / f"{experiment}.json"
    payload = {"created_at": datetime.now(UTC).isoformat(), "score": score.model_dump()}
    out.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    console.print(f"Wrote {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
