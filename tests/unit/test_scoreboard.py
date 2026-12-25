import json
from pathlib import Path

from applypilot.scoreboard import load_scoreboard
from evals.scoreboard import collect, main
from tests.conftest import ROOT


def saved_run(experiment: str, day: int) -> str:
    """A result from before some of the numbers were measured, with a draft in it."""
    return json.dumps(
        {
            "created_at": f"2026-12-{day}T10:00:00Z",
            "summary": {
                "experiment": experiment,
                "components": {"orchestrator": "pipeline"},
                "cases": 3,
                "precision": 1.0,
                "recall": 0.5,
                "f1": 0.67,
            },
            "cases": [{"draft": "Dear Acme"}],
        }
    )


def test_collects_numbers_in_the_order_the_ideas_came(tmp_path: Path) -> None:
    for experiment, day in [("match-1-calibrated", 20), ("baseline", 22), ("skeleton", 24)]:
        (tmp_path / f"{experiment}.json").write_text(saved_run(experiment, day))
    (tmp_path / "default.json").write_text(saved_run("default", 25))  # has no experiment file
    [starter] = collect(tmp_path).posting_sets
    assert [score.experiment for score in starter.scores] == [
        "skeleton",
        "baseline",
        "match-1-calibrated",
    ]
    assert starter.scores[0].match_accuracy is None

    out = tmp_path / "scoreboard" / "board.json"
    out.parent.mkdir()
    assert main(["--results", str(tmp_path), "--out", str(out)]) == 0
    assert "Dear Acme" not in out.read_text()
    assert load_scoreboard(out) == collect(tmp_path)


def test_no_results_never_empties_the_committed_file(tmp_path: Path) -> None:
    out = tmp_path / "board.json"
    out.write_text("keep me")
    assert main(["--results", str(tmp_path / "none"), "--out", str(out)]) == 1
    assert out.read_text() == "keep me"
    assert load_scoreboard(out).posting_sets == []  # damaged: shown as empty, not an error


def test_the_committed_scoreboard_is_readable() -> None:
    board = load_scoreboard(ROOT / "evals" / "scoreboard.json")
    assert board.posting_sets
    assert board.injection
