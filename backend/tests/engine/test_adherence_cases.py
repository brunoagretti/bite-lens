"""The synthetic adherence cases: per-block facts, pending reasons and the baseline."""

from typing import Any

import pytest

from bitelens.engine.blocks import normalize_vector, parse_block
from bitelens.engine.difference import Target, Targets, compare
from bitelens.verdict.baseline import baseline_score
from bitelens.verdict.pending import MealMode, PendingReason, pending_reasons
from tests.fixtures import load_example

CASES: list[dict[str, Any]] = load_example("adherence-cases.json")["cases"]


def targets_from(raw: dict[str, Any]) -> Targets:
    return {
        parse_block(code): None if t is None else Target(t["min"], t["max"], t["weight"])
        for code, t in raw.items()
    }


@pytest.mark.parametrize("case", CASES, ids=[case["id"] for case in CASES])
def test_case(case: dict[str, Any]) -> None:
    results = compare(targets_from(case["targets"]), normalize_vector(case["observed"]))
    reasons = pending_reasons(
        results,
        mode=MealMode(case["mode"]),
        confirmed=case["confirmed"],
        open_blocking_questions=len(case["open_blocking_questions"]),
    )

    assert [r.value for r in reasons] == case["expected_pending_reasons"]
    score = None if reasons else baseline_score(results)
    expected = case["expected_baseline"]
    assert score == (None if expected is None else int(expected))


def test_half_up_rounding_is_part_of_the_contract() -> None:
    case = next(c for c in CASES if c["id"] == "breakdown_63")
    results = compare(targets_from(case["targets"]), normalize_vector(case["observed"]))

    # 62.5 rounds half up to 63; half-even rounding would give 62.
    assert baseline_score(results) == 63
    assert (
        pending_reasons(results, mode=MealMode.CONSUMED, confirmed=True, open_blocking_questions=0)
        == ()
    )


def test_before_eating_is_always_a_preview() -> None:
    case = next(c for c in CASES if c["id"] == "exact")
    results = compare(targets_from(case["targets"]), normalize_vector(case["observed"]))

    reasons = pending_reasons(
        results, mode=MealMode.BEFORE_EATING, confirmed=False, open_blocking_questions=0
    )

    assert reasons == (PendingReason.PREVIEW, PendingReason.UNCONFIRMED)
