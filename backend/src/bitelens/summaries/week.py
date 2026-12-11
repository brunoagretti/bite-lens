"""Weekly summary: coverage, per-block tendencies, patterns and verdict states.

The week is built from the seven day statuses, so its numbers are the day view's numbers. The
summary only counts and sums. It never averages, so a partial day is never treated as a full
one, and a slot without a record is never zero intake or a deviation.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy.orm import Session

from bitelens.accounts.schemas import AccountView
from bitelens.engine import RULES_VERSION
from bitelens.engine.blocks import ZERO, Block
from bitelens.engine.difference import BlockState
from bitelens.errors import DomainError, ErrorCode
from bitelens.meals.schemas import (
    BlockResultView,
    DayStatusView,
    SlotState,
    SlotStatusView,
    VerdictState,
)
from bitelens.meals.service import local_today
from bitelens.summaries.day import build_day_status
from bitelens.summaries.schemas import (
    DayLogState,
    PatternDirection,
    PatternRuleView,
    PatternView,
    SlotTendencyView,
    WeekBlockView,
    WeekCoverageView,
    WeekDayView,
    WeekQuestionView,
    WeekSlotView,
    WeekSummaryView,
)

WEEK_DAYS = 7
MIN_EVALUABLE = 3
"""Evaluable meals a slot needs before a block can show a pattern (domain default)."""
MIN_OCCURRENCES = 2
"""Meals in the same direction a pattern needs (domain default)."""

KNOWN_STATES = {BlockState.BELOW, BlockState.WITHIN, BlockState.ABOVE}
DIRECTIONS = {BlockState.BELOW: PatternDirection.BELOW, BlockState.ABOVE: PatternDirection.ABOVE}


def require_monday(start: date) -> None:
    if start.weekday() != 0:
        raise DomainError(
            ErrorCode.VALIDATION_ERROR, "A week starts on a Monday", start_date="not_monday"
        )
    if start > date.max - timedelta(days=WEEK_DAYS - 1):
        raise DomainError(
            ErrorCode.VALIDATION_ERROR, "The week ends after the last date", start_date="too_late"
        )


def monday_of(day: date) -> date:
    return day - timedelta(days=day.weekday())


@dataclass(frozen=True, slots=True)
class Observation:
    """One block of one confirmed meal, as the day view stored it."""

    date: date
    slot: str
    result: BlockResultView


def evaluable(slot: SlotStatusView) -> bool:
    """Confirmed, with prescribed blocks that are all known. Coverage is not evaluability."""
    prescribed = [row for row in slot.comparison if row.target is not None]
    return (
        slot.state is SlotState.CONFIRMED
        and bool(prescribed)
        and all(row.state is not BlockState.UNKNOWN for row in prescribed)
    )


def day_state(day: DayStatusView, today: date) -> DayLogState:
    if day.date > today:
        return DayLogState.FUTURE
    if day.plan_version_id is None:
        return DayLogState.NO_PLAN
    if day.coverage.complete:
        return DayLogState.COMPLETE
    if day.coverage.numerator > 0:
        return DayLogState.PARTIAL
    return DayLogState.WITHOUT_INFORMATION


def _week_day(day: DayStatusView, today: date) -> WeekDayView:
    return WeekDayView(
        date=day.date,
        variant=day.variant,
        plan_version_id=day.plan_version_id,
        state=day_state(day, today),
        in_progress=day.date == today,
        coverage=day.coverage,
        slots=[
            WeekSlotView(
                key=slot.key,
                required=slot.required,
                state=slot.state,
                meal_id=slot.meal_id,
                evaluable=evaluable(slot),
                verdict=slot.verdict.state if slot.verdict else None,
            )
            for slot in day.slots
        ],
    )


def _coverage(days: Sequence[WeekDayView], today: date) -> WeekCoverageView:
    counted = [day for day in days if day.date <= today]
    states = [day.state for day in counted]
    slots = [slot for day in counted for slot in day.slots]
    return WeekCoverageView(
        numerator=sum(day.coverage.numerator for day in counted),
        denominator=sum(day.coverage.denominator for day in counted),
        through=counted[-1].date if counted else None,
        days_counted=len(counted),
        days_complete=states.count(DayLogState.COMPLETE),
        days_partial=states.count(DayLogState.PARTIAL),
        days_without_information=states.count(DayLogState.WITHOUT_INFORMATION),
        days_without_plan=states.count(DayLogState.NO_PLAN),
        confirmed=sum(slot.state is SlotState.CONFIRMED for slot in slots),
        skipped=sum(slot.state is SlotState.SKIPPED for slot in slots),
        without_information=sum(slot.state is SlotState.WITHOUT_INFORMATION for slot in slots),
        evaluable_meals=sum(slot.evaluable for slot in slots),
    )


def observations(days: Sequence[DayStatusView]) -> list[Observation]:
    """Blocks of confirmed meals only. Skips and slots without a record add nothing."""
    return [
        Observation(day.date, slot.key, row)
        for day in days
        for slot in day.slots
        if slot.state is SlotState.CONFIRMED
        for row in slot.comparison
    ]


def _count(rows: Sequence[Observation], state: BlockState) -> int:
    return sum(row.result.state is state for row in rows)


def _sum(rows: Sequence[Observation], field: str) -> Decimal:
    total = ZERO
    for row in rows:
        if row.result.state in KNOWN_STATES:
            value: Decimal | None = getattr(row.result, field)
            total += value or ZERO
    return total


def _slot_order(rows: Sequence[Observation]) -> list[str]:
    return list(dict.fromkeys(row.slot for row in rows))


def _tendency(slot: str, rows: Sequence[Observation]) -> SlotTendencyView:
    return SlotTendencyView(
        slot=slot,
        evaluable=sum(row.result.state in KNOWN_STATES for row in rows),
        below=_count(rows, BlockState.BELOW),
        within=_count(rows, BlockState.WITHIN),
        above=_count(rows, BlockState.ABOVE),
        unknown=_count(rows, BlockState.UNKNOWN),
        deficit=_sum(rows, "deficit"),
        excess=_sum(rows, "excess"),
    )


def block_tendencies(rows: Sequence[Observation]) -> list[WeekBlockView]:
    """Per block and slot counts and sums. Deficit and excess stay apart, per meal."""
    views = []
    for block in Block:
        mine = [row for row in rows if row.result.block is block]
        prescribed = [row for row in mine if row.result.target is not None]
        free = [row for row in mine if row.result.target is None]
        contribution: Decimal | None = ZERO
        for row in free:
            observed = row.result.observed
            contribution = (
                None if contribution is None or observed is None else contribution + observed
            )
        slots = [
            _tendency(slot, [row for row in prescribed if row.slot == slot])
            for slot in _slot_order(prescribed)
        ]
        total = _tendency("", prescribed)
        views.append(
            WeekBlockView(
                block=block,
                prescribed=bool(prescribed),
                evaluable=total.evaluable,
                below=total.below,
                within=total.within,
                above=total.above,
                unknown=total.unknown,
                deficit=total.deficit if prescribed else None,
                excess=total.excess if prescribed else None,
                unprescribed_contribution=contribution,
                slots=slots,
            )
        )
    return views


def _statement(
    block: Block, direction: PatternDirection, slot: str, count: int, denominator: int
) -> str:
    return f"{block} {direction} target in {count} of {denominator} evaluable {slot} meals"


def find_patterns(
    rows: Sequence[Observation],
    *,
    min_evaluable: int = MIN_EVALUABLE,
    min_occurrences: int = MIN_OCCURRENCES,
) -> list[PatternView]:
    """Recurring deficit or excess per block and slot. Pure, and it implies no cause.

    The denominator is the slot's evaluable meals for that block: confirmed meals that
    prescribe it and know its amount. Unknown amounts are reported apart, never as a miss.
    """
    patterns = []
    for block in Block:
        prescribed = [
            row for row in rows if row.result.block is block and row.result.target is not None
        ]
        for slot in _slot_order(prescribed):
            mine = [row for row in prescribed if row.slot == slot]
            known = [row for row in mine if row.result.state in KNOWN_STATES]
            if len(known) < min_evaluable:
                continue
            for state, direction in DIRECTIONS.items():
                hits = [row for row in known if row.result.state is state]
                if len(hits) < min_occurrences:
                    continue
                field = "deficit" if state is BlockState.BELOW else "excess"
                patterns.append(
                    PatternView(
                        block=block,
                        slot=slot,
                        direction=direction,
                        count=len(hits),
                        evaluable=len(known),
                        unknown=len(mine) - len(known),
                        dates=[row.date for row in hits],
                        amount=_sum(hits, field),
                        statement=_statement(block, direction, slot, len(hits), len(known)),
                    )
                )
    return patterns


def summarize_week(days: Sequence[DayStatusView], *, today: date, timezone: str) -> WeekSummaryView:
    """Pure. `days` are the seven day statuses from Monday to Sunday."""
    week_days = [_week_day(day, today) for day in days]
    rows = observations(days)
    verdicts = dict.fromkeys(VerdictState, 0)
    for day in days:
        for slot in day.slots:
            if slot.state is SlotState.CONFIRMED and slot.verdict is not None:
                verdicts[slot.verdict.state] += 1
    return WeekSummaryView(
        start_date=days[0].date,
        end_date=days[-1].date,
        timezone=timezone,
        today=today,
        rules_version=RULES_VERSION,
        coverage=_coverage(week_days, today),
        days=week_days,
        blocks=block_tendencies(rows),
        pattern_rule=PatternRuleView(min_evaluable=MIN_EVALUABLE, min_occurrences=MIN_OCCURRENCES),
        patterns=find_patterns(rows),
        verdicts=verdicts,
        pending_questions=[
            WeekQuestionView(
                date=day.date, slot=entry.slot, meal_id=entry.meal_id, question=entry.question
            )
            for day in days
            for entry in day.pending_questions
        ],
    )


def week_summary(db: Session, account: AccountView, start: date) -> WeekSummaryView:
    """Monday to Sunday in the account's time zone, read in one transaction."""
    require_monday(start)
    today = local_today(account)
    with db.begin():
        days = [
            build_day_status(db, account, start + timedelta(days=offset))
            for offset in range(WEEK_DAYS)
        ]
    return summarize_week(days, today=today, timezone=account.profile.timezone)
