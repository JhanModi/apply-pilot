from pathlib import Path

import pytest

from applypilot.components import Components, build_components
from applypilot.config import LLMSettings, Settings, load_experiment

ROOT = Path(__file__).parent.parent
FIXTURES = Path(__file__).parent / "fixtures"
POSTING = str(FIXTURES / "postings" / "posting.txt")


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    """Self-contained settings: the skeleton's components (no model needed), fixture data,
    a throwaway database, no network."""
    base = Settings(
        _env_file=None,
        env="test",
        data_dir=FIXTURES,
        profile_dir=FIXTURES / "profile",
        db_path=tmp_path / "test.db",
        web_dir=tmp_path / "no-web-build",
        web_settings_path=tmp_path / "web_settings.json",
        experiments_dir=ROOT / "configs" / "experiments",
        scoreboard_path=ROOT / "evals" / "scoreboard.json",
        allowed_hosts=["testserver"],
        llm=LLMSettings(provider="fake"),
    )
    return load_experiment(ROOT / "configs" / "experiments" / "skeleton.toml", base=base)


@pytest.fixture
def components(settings: Settings) -> Components:
    return build_components(settings)


@pytest.fixture
def posting() -> str:
    """A saved posting inside the fixtures folder: asks for Python, SQL and Kubernetes."""
    return POSTING


@pytest.fixture(autouse=True)
def waits(monkeypatch: pytest.MonkeyPatch) -> list[float]:
    """The pauses between retries, in seconds: written down instead of waited for."""
    pauses: list[float] = []
    monkeypatch.setattr("applypilot.retry.sleep", pauses.append)
    return pauses
