from collections.abc import Iterator
from pathlib import Path

import pytest
from typer.testing import CliRunner

import applypilot.cli
from applypilot.cli import app
from applypilot.config import get_settings
from applypilot.errors import FetchError, LLMUnavailableError

ROOT = Path(__file__).parents[2]
SKELETON = str(ROOT / "configs" / "experiments" / "skeleton.toml")


@pytest.fixture
def cli(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Iterator[CliRunner]:
    """Run from the repo root with a throwaway database and freshly read settings."""
    monkeypatch.chdir(ROOT)
    monkeypatch.setenv("APPLYPILOT_DB_PATH", str(tmp_path / "cli.db"))
    get_settings.cache_clear()
    yield CliRunner()
    get_settings.cache_clear()


def test_dry_run_with_the_offline_skeleton(cli: CliRunner) -> None:
    posting = "data/samples/postings/ml_engineer_coop.txt"
    result = cli.invoke(app, ["--config", SKELETON, "run", "--dry-run", posting])
    assert result.exit_code == 0, result.output
    assert "Dry run: nothing saved." in result.output


def test_refuses_files_outside_the_data_folder(cli: CliRunner) -> None:
    result = cli.invoke(app, ["--config", SKELETON, "run", "--dry-run", "pyproject.toml"])
    assert result.exit_code == 1
    assert "outside the allowed folder" in result.output


POSTING = "data/samples/postings/ml_engineer_coop.txt"


def test_saving_twice_says_so_and_adds_nothing(cli: CliRunner) -> None:
    run = ["--config", SKELETON, "run", "--yes", POSTING]
    assert "Saved as application #1." in cli.invoke(app, run).output
    again = " ".join(cli.invoke(app, run).output.split())
    assert "You already saved an application for this posting: #1" in again
    assert "already saved as #1, so nothing was added" in again


def test_nobody_at_the_keyboard_is_not_a_yes(cli: CliRunner) -> None:
    result = cli.invoke(app, ["--config", SKELETON, "run", POSTING], input="")
    assert result.exit_code == 0, result.output
    assert "Not saved." in result.output
    assert "No applications saved yet" in cli.invoke(app, ["list"]).output


def test_failures_are_a_message_not_a_traceback(
    cli: CliRunner, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fail_with(error: Exception) -> str:
        def build(settings: object) -> None:
            raise error

        monkeypatch.setattr(applypilot.cli, "build_components", build)
        result = cli.invoke(app, ["run", POSTING])
        assert result.exit_code == 1
        assert isinstance(result.exception, SystemExit)
        return result.output

    assert "applypilot doctor" in fail_with(LLMUnavailableError("Can't reach it."))
    site = fail_with(FetchError("jobs.example.com answered with error 404."))
    assert "error 404" in site
    assert "doctor" not in site  # the models are fine
