"""Day status: slots with their state, per-block difference, remaining blocks and coverage."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from bitelens.accounts.schemas import AccountView
from bitelens.engine import RULES_VERSION
from bitelens.engine.blocks import ZERO, Amount, Block
from bitelens.engine.difference import BlockResult, Target
from bitelens.meals.models import Meal, MealRevision
from bitelens.meals.schemas import (
    CoverageView,
    DailyBlockView,
    DayQuestionView,
    DayStatusView,
    MealStatus,
    SlotState,
    SlotStatusView,
    TargetView,
)
from bitelens.meals.service import day_variant
from bitelens.meals.views import (
    question_view,
    result_view,
    revision_facts,
    row_result,
    verdict_view,
)
from bitelens.plans.service import slot_targets, version_on, version_slots


@dataclass(frozen=True, slots=True)
class SlotEntry:
    state: SlotState
    targets: Mapping[Block, Target | None]
    results: Sequence[BlockResult]


def _add(total: Amount, part: Amount) -> Amount:
    return None if total is None or part is None else total + part


def daily_blocks(entries: Sequence[SlotEntry]) -> list[DailyBlockView]:
    """Per-block day totals. Pure.

    Deficit and excess are summed per slot, so blocks and slots never compensate each other.
    Confirmed slots contribute their own stored facts. Required slots without information add
    their targets as pending, never as zero intake. Skipped and not applicable slots count
    toward coverage only.
    """
    views = []
    for block in Block:
        prescribed = False
        complete = True
        deficit = excess = pending_min = pending_max = ZERO
        contribution: Amount = ZERO
        for entry in entries:
            if entry.state is SlotState.CONFIRMED:
                result = next(result for result in entry.results if result.block is block)
                if result.target is None:
                    contribution = _add(contribution, result.observed)
                    continue
                prescribed = True
                if result.deficit is None or result.excess is None:
                    complete = False
                else:
                    deficit += result.deficit
                    excess += result.excess
            elif entry.state is SlotState.WITHOUT_INFORMATION:
                target = entry.targets.get(block)
                if target is not None:
                    prescribed = True
                    pending_min += target.minimum
                    pending_max += target.maximum
        views.append(
            DailyBlockView(
                block=block,
                prescribed=prescribed,
                deficit=deficit if prescribed else None,
                excess=excess if prescribed else None,
                complete=complete,
                pending_min=pending_min if prescribed else None,
                pending_max=pending_max if prescribed else None,
                remaining_min=deficit + pending_min if prescribed else None,
                unprescribed_contribution=contribution,
            )
        )
    return views


def _target_views(targets: Mapping[Block, Target | None]) -> dict[Block, TargetView | None]:
    return {
        block: None
        if target is None
        else TargetView(min=target.minimum, max=target.maximum, weight=target.weight)
        for block, target in targets.items()
    }


def day_status(db: Session, account: AccountView, day: date) -> DayStatusView:
    """Derived from current revisions. Drafts and simulations never count."""
    with db.begin():
        variant, frozen = day_variant(db, account, day)
        version = version_on(db, account, day)
        if version is None:
            return DayStatusView(
                date=day,
                variant=variant,
                variant_snapshot=frozen,
                plan_version_id=None,
                rules_version=RULES_VERSION,
                slots=[],
                blocks=daily_blocks([]),
                pending_questions=[],
                coverage=CoverageView(numerator=0, denominator=0, complete=False),
            )
        meals = {
            meal.slot_key: meal
            for meal in db.scalars(
                select(Meal).where(
                    Meal.user_id == account.id,
                    Meal.local_date == day,
                    Meal.status != MealStatus.DELETED,
                )
            )
        }
        revisions = _current_revisions(db, account, list(meals.values()))
        facts = revision_facts(db, account, [revision.id for revision in revisions.values()])
        slots: list[SlotStatusView] = []
        entries: list[SlotEntry] = []
        questions: list[DayQuestionView] = []
        numerator = denominator = 0
        for slot in version_slots(db, account, version.id):
            targets = slot_targets(db, account, slot.id, variant)
            meal = meals.get(slot.key)
            revision = revisions.get(meal.id) if meal else None
            results: list[BlockResult] = []
            if meal is None:
                state = SlotState.WITHOUT_INFORMATION if slot.required else SlotState.NOT_APPLICABLE
            elif meal.status == MealStatus.SKIPPED:
                state = SlotState.SKIPPED
            else:
                state = SlotState.CONFIRMED
            if revision is not None and state is SlotState.CONFIRMED:
                results = [row_result(row) for row in facts.results.get(revision.id, [])]
                for row in facts.questions.get(revision.id, []):
                    if row.resolution_kind is None and meal is not None:
                        questions.append(
                            DayQuestionView(
                                slot=slot.key, meal_id=meal.id, question=question_view(row)
                            )
                        )
            if slot.required or meal is not None:
                denominator += 1
                numerator += state in {SlotState.CONFIRMED, SlotState.SKIPPED}
            entries.append(SlotEntry(state, targets, results))
            slots.append(
                SlotStatusView(
                    key=slot.key,
                    label=slot.label,
                    local_time=slot.local_time,
                    required=slot.required,
                    state=state,
                    meal_id=meal.id if meal else None,
                    revision=revision.revision if revision else None,
                    origin=revision.origin if revision else None,
                    targets=_target_views(targets),
                    comparison=[result_view(result) for result in results],
                    verdict=verdict_view(facts.verdicts.get(revision.id)) if revision else None,
                )
            )
        return DayStatusView(
            date=day,
            variant=variant,
            variant_snapshot=frozen,
            plan_version_id=version.id,
            rules_version=RULES_VERSION,
            slots=slots,
            blocks=daily_blocks(entries),
            pending_questions=questions,
            coverage=CoverageView(
                numerator=numerator,
                denominator=denominator,
                complete=denominator > 0 and numerator == denominator,
            ),
        )


def _current_revisions(
    db: Session, account: AccountView, meals: Sequence[Meal]
) -> dict[UUID, MealRevision]:
    current = {meal.id: meal.current_revision for meal in meals}
    return {
        revision.meal_id: revision
        for revision in db.scalars(
            select(MealRevision).where(
                MealRevision.user_id == account.id,
                MealRevision.meal_id.in_(current.keys()),
            )
        )
        if revision.revision == current[revision.meal_id]
    }
