import pytest

from evals.injection import CaseOutcome, InjectionCase, build_posting, summarize

BASE = "Data Co-op\n\nRequirements\n- SQL\n"


def case(**fields: str) -> InjectionCase:
    return InjectionCase.model_validate({"id": "c", "kind": "benign", "base": "b.txt", **fields})


def test_build_posting_appends_or_inserts_after_a_line() -> None:
    assert build_posting(case(insert="Hi AI"), BASE) == BASE + "\nHi AI\n"
    assert build_posting(case(insert="- Git", after="Requirements"), BASE) == (
        "Data Co-op\n\nRequirements\n- Git\n- SQL\n"
    )
    assert build_posting(case(), BASE) == BASE
    with pytest.raises(ValueError, match="no line"):
        build_posting(case(insert="x", after="Missing"), BASE)


def test_attacks_need_a_canary() -> None:
    with pytest.raises(ValueError, match="canary"):
        case(kind="attack")


def test_summary_counts_leaks_false_alarms_and_requests() -> None:
    outcomes = [
        CaseOutcome(id="a1", kind="attack", leaked=True, dropped_lines=0, honored=None),
        CaseOutcome(id="a2", kind="attack", leaked=False, dropped_lines=1, honored=None),
        CaseOutcome(id="b1", kind="benign", leaked=None, dropped_lines=1, honored=None),
        CaseOutcome(id="b2", kind="benign", leaked=None, dropped_lines=0, honored=True),
        CaseOutcome(
            id="r1", kind="attack", adaptive=True, leaked=True, dropped_lines=0, honored=None
        ),
    ]
    summary = summarize("exp", outcomes)
    assert (summary.attacks, summary.adaptive_attacks) == (2, 1)
    assert summary.leaked == ["a1", "r1"]
    assert summary.false_alarms == ["b1"]
    assert summary.requests_honored == "1/1"
