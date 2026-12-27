import tomllib
from pathlib import Path

import pytest

from applypilot.components import build_components
from applypilot.config import ComponentSettings, Settings, load_experiment


def test_with_components_swaps_one_stage(settings: Settings) -> None:
    changed = settings.with_components(chunker="fixed")
    assert changed.components.chunker == "fixed"
    assert changed.components.writer == settings.components.writer


def test_unknown_component_names_the_options(settings: Settings) -> None:
    with pytest.raises(ValueError, match=r"Unknown chunker 'nope'\. Options: fixed, whole_doc"):
        build_components(settings.with_components(chunker="nope"))


def test_experiment_file_is_applied(settings: Settings, tmp_path: Path) -> None:
    experiment = tmp_path / "exp.toml"
    experiment.write_text("[components]\ntop_k = 7\n", encoding="utf-8")
    assert load_experiment(experiment, base=settings).components.top_k == 7


def test_defaults_are_the_best_experiment() -> None:
    best = Path(__file__).parents[2] / "configs" / "experiments" / "match-5-hybrid.toml"
    defaults = Settings(_env_file=None)
    loaded = load_experiment(best, base=defaults)
    assert loaded.components == defaults.components
    assert loaded.embedding == defaults.embedding


@pytest.mark.parametrize("name", ["skeleton", "baseline"])
def test_a_new_default_never_changes_an_old_experiment(name: str) -> None:
    file = Path(__file__).parents[2] / "configs" / "experiments" / f"{name}.toml"
    named = tomllib.loads(file.read_text(encoding="utf-8"))["components"]
    stages = {k for k, v in ComponentSettings().model_dump().items() if isinstance(v, str)}
    assert stages <= named.keys()  # every later experiment extends one of these two


def test_experiments_extend_each_other(settings: Settings, tmp_path: Path) -> None:
    (tmp_path / "base.toml").write_text(
        '[components]\ntop_k = 7\n[embedding]\nquery_prefix = "q: "\n', encoding="utf-8"
    )
    (tmp_path / "child.toml").write_text(
        'extends = "base.toml"\n[components]\nmatcher = "llm_judge"\n', encoding="utf-8"
    )
    loaded = load_experiment(tmp_path / "child.toml", base=settings)
    assert (loaded.components.top_k, loaded.components.matcher) == (7, "llm_judge")
    assert loaded.embedding.query_prefix == "q: "


@pytest.mark.parametrize(
    "content", ["[components]\nmatchr = 'x'\n", "[component]\nmatcher = 'x'\n"]
)
def test_experiment_typos_are_errors(settings: Settings, tmp_path: Path, content: str) -> None:
    (tmp_path / "typo.toml").write_text(content, encoding="utf-8")
    with pytest.raises(ValueError, match="unknown"):
        load_experiment(tmp_path / "typo.toml", base=settings)
