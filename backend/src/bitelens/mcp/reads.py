"""Read use cases composed for the MCP tools and resources, each over the domain services."""

import datetime

from sqlalchemy.orm import Session

from bitelens.accounts.schemas import AccountView
from bitelens.engine.blocks import Block
from bitelens.equivalences import service as equivalences
from bitelens.equivalences.schemas import EquivalenceSummary
from bitelens.equivalences.service import load_refs
from bitelens.mcp.schemas import DayPlanView, EquivalenceMatch, SlotPlanView
from bitelens.meals.schemas import TargetView
from bitelens.meals.service import day_variant, local_today
from bitelens.plans import service as plans
from bitelens.plans.schemas import TargetInput, Variant, VariantTargets


def day_or_today(account: AccountView, day: datetime.date | None) -> datetime.date:
    return day if day is not None else local_today(account)


def _target(value: TargetInput | None) -> TargetView | None:
    return None if value is None else TargetView(min=value.min, max=value.max, weight=value.weight)


def day_plan(db: Session, account: AccountView, day: datetime.date) -> DayPlanView:
    """The plan version in effect on a date, with the targets of the day's variant."""
    version = plans.active_plan(db, account, day)
    with db.begin():
        variant, frozen = day_variant(db, account, day)
    chosen: VariantTargets = (
        version.variants.training if variant is Variant.TRAINING else version.variants.rest
    )
    targets = chosen.targets_by_slot
    return DayPlanView(
        date=day,
        variant=variant,
        variant_snapshot=frozen,
        plan_version_id=version.id,
        effective_from=version.effective_from,
        effective_until=version.effective_until,
        source=version.source,
        timezone=version.timezone,
        instructions=version.instructions,
        slots=[
            SlotPlanView(
                key=slot.key,
                label=slot.label,
                local_time=slot.local_time,
                required=slot.required,
                targets={block: _target(targets.get(slot.key, {}).get(block)) for block in Block},
            )
            for slot in sorted(version.meal_slots, key=lambda slot: slot.position)
        ],
    )


def matches(
    db: Session, account: AccountView, summaries: list[EquivalenceSummary]
) -> list[EquivalenceMatch]:
    """Add the reference quantity and accepted units the agent needs to build an item."""
    with db.begin():
        refs = load_refs(db, account, [summary.current_version_id for summary in summaries])
    return [
        EquivalenceMatch.build(summary, refs[summary.current_version_id]) for summary in summaries
    ]


def search(
    db: Session, account: AccountView, query: str, block: Block | None
) -> list[EquivalenceMatch]:
    return matches(db, account, equivalences.search_equivalences(db, account, query, block))


def table(db: Session, account: AccountView) -> list[EquivalenceMatch]:
    return matches(db, account, equivalences.list_equivalences(db, account))
