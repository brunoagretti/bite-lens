"""The plan version, slot, variant and targets a meal is evaluated against."""

from dataclasses import dataclass
from uuid import UUID

from bitelens.engine.blocks import Block
from bitelens.engine.difference import Target
from bitelens.plans.models import MealSlot
from bitelens.plans.schemas import Variant


@dataclass(frozen=True, slots=True)
class SlotContext:
    plan_version_id: UUID
    slot: MealSlot
    variant: Variant
    targets: dict[Block, Target | None]
