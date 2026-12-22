from evals.matching import LabelledSkill, sweep


def test_sweep_scores_every_threshold() -> None:
    labels = [LabelledSkill(skill="a", has=True), LabelledSkill(skill="b", has=False)]
    curve = dict(sweep({"a": 0.62, "b": 0.48}, labels))
    assert curve[0.45] == 0.5  # both above: "b" is a false claim
    assert curve[0.55] == 1.0  # only "a" above: both right
    assert curve[0.70] == 0.5  # neither above: "a" is a miss
