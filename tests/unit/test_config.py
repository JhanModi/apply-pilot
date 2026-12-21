from pathlib import Path

import pytest

from applypilot.components import build_components
from applypilot.config import Settings, load_experiment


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


def test_defaults_are_the_baseline() -> None:
    baseline = Path(__file__).parents[2] / "configs" / "experiments" / "baseline.toml"
    defaults = Settings(_env_file=None)
    assert load_experiment(baseline, base=defaults).components == defaults.components
