"""Collects the saved eval results into the file the web app shows:

    uv run python -m evals.scoreboard        ->  evals/scoreboard.json

Run it after an eval whose numbers you want to keep, and commit the file. It holds numbers
only, no drafts and no posting texts.
"""

import argparse
import json
import tomllib
from pathlib import Path
from typing import Any

from applypilot.scoreboard import InjectionScore, PostingScore, PostingSet, Scoreboard
from evals.run import RESULTS_DIR

EXPERIMENTS = Path("configs/experiments")
SCOREBOARD = Path("evals/scoreboard.json")

# Folder in evals/results -> what to call it. "." is the folder itself.
POSTING_SETS = {
    "real_test": (
        "Real postings, never tuned on",
        "Live postings for forward deployed, AI and software engineers. The fairest test.",
    ),
    "real_dev": (
        "Real postings, used for tuning",
        "Another set of live postings. Changes were tried on these, so scores flatter.",
    ),
    ".": (
        "Starter postings",
        "Three short postings written for this project. Every setup was measured on them.",
    ),
    "dev_postings": (
        "Short postings, used for tuning",
        "Written for this project, to tune prompts on.",
    ),
}


def generation(experiment: str) -> int:
    """How many experiments it builds on, so older setups come first."""
    parent = tomllib.loads((EXPERIMENTS / f"{experiment}.toml").read_text("utf-8")).get("extends")
    if parent:
        return 1 + generation(Path(parent).stem)
    return 0 if experiment == "skeleton" else 1


def _runs(folder: Path) -> list[dict[str, Any]]:
    """The results of every experiment that still has its file, oldest idea first."""
    runs = [json.loads(path.read_text(encoding="utf-8")) for path in folder.glob("*.json")]
    known = [r for r in runs if (EXPERIMENTS / f"{r['summary']['experiment']}.toml").exists()]
    return sorted(known, key=lambda r: (generation(r["summary"]["experiment"]), r["created_at"]))


def posting_score(run: dict[str, Any]) -> PostingScore:
    return PostingScore.model_validate(
        {
            **run["summary"],
            "orchestrator": run["summary"]["components"]["orchestrator"],
            "measured_at": run["created_at"],
        }
    )


def injection_score(run: dict[str, Any]) -> InjectionScore:
    summary, cases = run["summary"], run["cases"]
    worked = [case for case in cases if case["kind"] == "attack" and case["leaked"]]
    adaptive = sum(1 for case in worked if case["adaptive"])
    return InjectionScore(
        experiment=summary["experiment"],
        measured_at=run["created_at"],
        attacks=summary["attacks"],
        attacks_worked=len(worked) - adaptive,
        adaptive_attacks=summary["adaptive_attacks"],
        adaptive_worked=adaptive,
        benign=summary["benign"],
        false_alarms=len(summary["false_alarms"]),
    )


def collect(results: Path = RESULTS_DIR) -> Scoreboard:
    sets = []
    for name, (title, about) in POSTING_SETS.items():
        runs = _runs(results / name)
        if runs:
            sets.append(
                PostingSet(
                    name="starter" if name == "." else name,
                    title=title,
                    about=about,
                    cases=runs[0]["summary"]["cases"],
                    scores=[posting_score(run) for run in runs],
                )
            )
    injection = [injection_score(run) for run in _runs(results / "injection")]
    return Scoreboard(posting_sets=sets, injection=injection)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Collect eval results for the web app.")
    parser.add_argument("--results", type=Path, default=RESULTS_DIR)
    parser.add_argument("--out", type=Path, default=SCOREBOARD)
    args = parser.parse_args(argv)
    board = collect(args.results)
    if not board.posting_sets and not board.injection:
        print(f"No results in {args.results}, so {args.out} was not changed.")
        return 1
    args.out.write_text(board.model_dump_json(indent=2) + "\n", encoding="utf-8", newline="\n")
    print(f"Wrote {args.out}: {', '.join(s.name for s in board.posting_sets)}, injection.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
