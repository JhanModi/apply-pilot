from collections.abc import Iterator
from pathlib import Path

import pytest
from typer.testing import CliRunner

from applypilot.cli import app
from applypilot.config import get_settings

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
