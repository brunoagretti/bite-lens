"""Weekly summary: coverage with denominators, per-block tendencies, patterns and verdicts."""

from datetime import date, timedelta
from decimal import Decimal
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from bitelens.engine.blocks import Block
from bitelens.engine.difference import BlockState
from bitelens.meals.schemas import BlockResultView, DayStatusView, TargetView
from bitelens.summaries.schemas import DayLogState, PatternDirection
from bitelens.summaries.week import Observation, find_patterns, monday_of, summarize_week
from tests.fixtures import load_example
from tests.meal_api import install_plan, log_records, signed
from tests.setup_api import API, assert_error

ONE = TargetView(min=Decimal(1), max=Decimal(1), weight=Decimal(1))


def exact(value: Any) -> Any:
    """Decimal text compares by value: a sum of 0.5 and 0.5 is `1.0`."""
    return Decimal(value) if isinstance(value, str) else value


def observation(day: int, state: BlockState, slot: str = "lunch") -> Observation:
    known = state is not BlockState.UNKNOWN
    return Observation(
        date(2026, 10, 5) + timedelta(days=day),
        slot,
        BlockResultView(
            block=Block.FAT,
            target=ONE,
            observed=Decimal(0) if state is BlockState.BELOW else Decimal(1) if known else None,
            state=state,
            deficit=Decimal(1) if state is BlockState.BELOW else Decimal(0) if known else None,
            excess=Decimal(0) if known else None,
        ),
    )


def test_a_pattern_needs_three_evaluable_meals_and_two_occurrences() -> None:
    below, within, unknown = BlockState.BELOW, BlockState.WITHIN, BlockState.UNKNOWN
    # Two below out of two evaluable: unknown amounts never fill the denominator.
    assert (
        find_patterns([observation(0, below), observation(1, below), observation(2, unknown)]) == []
    )
    # One below out of three evaluable: a single occurrence is not a pattern.
    assert (
        find_patterns([observation(0, below), observation(1, within), observation(2, within)]) == []
    )
    # Slots are never mixed: two below in lunch and one in dinner.
    mixed = [observation(0, below), observation(1, below), observation(2, below, "dinner")]
    assert find_patterns([*mixed, observation(3, within, "dinner")]) == []
    [pattern] = find_patterns(
        [
            observation(0, below),
            observation(1, within),
            observation(2, below),
            observation(3, unknown),
        ]
    )
    assert (pattern.direction, pattern.count, pattern.evaluable, pattern.unknown) == (
        PatternDirection.BELOW,
        2,
        3,
        1,
    )
    assert pattern.dates == [date(2026, 10, 5), date(2026, 10, 7)]
    assert pattern.statement == "FAT below target in 2 of 3 evaluable lunch meals"


def test_monday_of() -> None:
    assert monday_of(date(2026, 10, 11)) == date(2026, 10, 5)
    assert monday_of(date(2026, 10, 5)) == date(2026, 10, 5)


@pytest.fixture
def week_case(db_client: TestClient, db_session: Session) -> tuple[dict[str, Any], dict[str, str]]:
    case: dict[str, Any] = load_example("synthetic-week.json")
    user = signed(db_client, "week-owner")
    install_plan(db_session, user.account)
    log_records(db_client, user.headers, case["records"])
    return case, user.headers


@pytest.mark.db
def test_synthetic_week_counts_coverage_tendencies_and_patterns(
    db_client: TestClient, week_case: tuple[dict[str, Any], dict[str, str]]
) -> None:
    case, _ = week_case
    expected = case["expected"]
    response = db_client.get(f"{API}/weeks/{case['start_date']}")
    assert response.status_code == 200, response.text
    week = response.json()

    assert (week["start_date"], week["end_date"]) == (case["start_date"], case["end_date"])
    assert week["timezone"] == "America/Argentina/Buenos_Aires"
    assert week["coverage"] == expected["coverage"]
    assert [day["state"] for day in week["days"]] == expected["day_states"]
    assert {day["variant"] for day in week["days"]} == {case["variant"]}
    # Each day keeps its own numerator and denominator; the week only adds them up.
    assert [(d["coverage"]["numerator"], d["coverage"]["denominator"]) for d in week["days"]] == [
        (1, 1)
    ] * 6 + [(0, 1)]

    blocks = {row["block"]: row for row in week["blocks"]}
    for block, counts in expected["blocks"].items():
        [lunch] = blocks[block]["slots"]
        for row in (blocks[block], lunch):
            assert {key: exact(row[key]) for key in counts} == {
                key: exact(value) for key, value in counts.items()
            }, block
    # Not prescribed blocks show what was logged, apart from the targets.
    assert blocks["VEG_A"]["prescribed"] is False
    assert (blocks["VEG_A"]["deficit"], blocks["VEG_A"]["unprescribed_contribution"]) == (None, "0")

    # The skipped Thursday and the empty Sunday add nothing: FAT has 4 evaluable lunches, not 7.
    assert week["patterns"] == expected["patterns"]
    for near in expected["below_threshold"]:
        row = blocks[near["block"]]
        assert (row[near["direction"]], row["evaluable"]) == (near["count"], near["evaluable"])
        assert not [p for p in week["patterns"] if p["block"] == near["block"]], near["why"]
    assert week["pattern_rule"] == {"min_evaluable": 3, "min_occurrences": 2}

    verdicts = {state: count for state, count in week["verdicts"].items() if count}
    assert verdicts == expected["verdicts"]
    assert week["pending_questions"] == []
    slots = [slot for day in week["days"] for slot in day["slots"]]
    assert [slot["evaluable"] for slot in slots] == [True, False, False, False, True, False, False]


@pytest.mark.db
def test_partial_and_future_days_are_not_counted_as_full(
    db_client: TestClient, week_case: tuple[dict[str, Any], dict[str, str]]
) -> None:
    case, _ = week_case
    start = date.fromisoformat(case["start_date"])
    days = [
        DayStatusView.model_validate(db_client.get(f"{API}/days/{start + timedelta(n)}").json())
        for n in range(7)
    ]
    # Seen from Wednesday: Thursday to Sunday are future, Wednesday is in progress.
    week = summarize_week(days, today=start + timedelta(2), timezone="UTC")
    assert [day.state for day in week.days][2:] == [DayLogState.COMPLETE] + [DayLogState.FUTURE] * 4
    assert [day.in_progress for day in week.days].index(True) == 2
    coverage = week.coverage
    assert (coverage.numerator, coverage.denominator, coverage.days_counted) == (3, 3, 3)
    assert coverage.through == start + timedelta(2)
    # A Monday before the week starts: nothing counted, nothing averaged.
    early = summarize_week(days, today=start - timedelta(1), timezone="UTC")
    assert (early.coverage.denominator, early.coverage.through) == (0, None)
    assert {day.state for day in early.days} == {DayLogState.FUTURE}


@pytest.mark.db
def test_week_edges(db_client: TestClient, db_session: Session) -> None:
    user = signed(db_client, "week-edges")
    install_plan(db_session, user.account)
    assert_error(db_client.get(f"{API}/weeks/2026-10-06"), 422, "validation_error")
    assert db_client.get(f"{API}/weeks/2026-10-06").json()["fields"] == {"start_date": "not_monday"}

    # The week before the plan starts, and a week with no records at all.
    before = db_client.get(f"{API}/weeks/2026-09-28").json()
    assert {day["state"] for day in before["days"]} == {"no_plan"}
    assert before["coverage"]["days_without_plan"] == 7
    assert (before["coverage"]["numerator"], before["coverage"]["denominator"]) == (0, 0)
    empty = db_client.get(f"{API}/weeks/2026-10-12").json()
    assert {day["state"] for day in empty["days"]} == {"without_information"}
    assert (empty["coverage"]["numerator"], empty["coverage"]["denominator"]) == (0, 7)
    assert empty["coverage"]["without_information"] == 7
    assert empty["patterns"] == []
    fat = next(row for row in empty["blocks"] if row["block"] == "FAT")
    # No meal was logged, so nothing is a deficit: unlogged meals are not zero intake.
    assert (fat["prescribed"], fat["deficit"], fat["evaluable"]) == (False, None, 0)
