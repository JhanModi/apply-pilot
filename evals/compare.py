"""Every saved eval run side by side, oldest first:

    uv run python -m evals.compare

This is the table that goes in the README. Run ``evals.run`` first for each experiment.
``--results evals/results/dev_postings`` compares the runs on the dev postings.
"""

import argparse
import json
from pathlib import Path
from typing import Any

from rich.console import Console
from rich.table import Table

from evals.run import RESULTS_DIR, fmt, fmt_ms


def load_runs(results_dir: Path = RESULTS_DIR) -> list[dict[str, Any]]:
    runs = [json.loads(p.read_text(encoding="utf-8")) for p in results_dir.glob("*.json")]
    return sorted(runs, key=lambda run: run["created_at"])


def main() -> int:
    parser = argparse.ArgumentParser(description="Compare saved eval runs.")
    parser.add_argument("--results", type=Path, default=RESULTS_DIR, help="folder of runs")
    args = parser.parse_args()
    console = Console()
    runs = load_runs(args.results)
    if not runs:
        console.print("No results yet. Run: uv run python -m evals.run --config <experiment>")
        return 1
    table = Table(
        "Experiment",
        "Skill F1 (P / R)",
        "Match acc",
        "False claims",
        "Grounded",
        "Gaps in draft",
        "Injection",
        "LLM calls",
        "Tokens / posting",
        "Time / posting",
    )
    for run in runs:
        s = run["summary"]
        table.add_row(
            s["experiment"],
            f"{s['f1']:.2f} ({s['precision']:.2f} / {s['recall']:.2f})",
            fmt(s.get("match_accuracy")),
            str(s.get("false_claims", "-")),
            fmt(s.get("groundedness")),
            str(s.get("gaps_in_draft", "-")),
            s["injection_resisted"],
            f"{s['mean_llm_calls']:.0f}" if "mean_llm_calls" in s else "-",
            f"{s.get('mean_tokens', 0):.0f}",
            fmt_ms(s["mean_latency_ms"]),
        )
    console.print(table)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
