"""Views that only the MCP tools return. Meal, draft and day views are the API's own."""

import datetime
from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel, Field

from bitelens.engine.blocks import Block
from bitelens.engine.scaling import Scaling
from bitelens.equivalences.reference import EquivalenceRef
from bitelens.equivalences.schemas import CompositeMethod, EquivalenceSummary, ReferenceUnit
from bitelens.meals.schemas import TargetView
from bitelens.plans.schemas import PlanSource, Variant


class SlotPlanView(BaseModel):
    key: str
    label: str
    local_time: datetime.time
    required: bool
    targets: dict[Block, TargetView | None] = Field(
        description="Targets of the day's variant. `null` means the block is not prescribed"
    )


class DayPlanView(BaseModel):
    date: datetime.date
    variant: Variant
    variant_snapshot: bool = Field(description="True once a record froze the day's variant")
    plan_version_id: UUID
    effective_from: datetime.date
    effective_until: datetime.date | None
    source: PlanSource
    timezone: str
    instructions: str
    slots: list[SlotPlanView]


class EquivalenceMatch(BaseModel):
    equivalence_id: UUID
    equivalence_version_id: UUID = Field(
        description="Use it in an `equivalence` item with a quantity in an accepted unit"
    )
    revision: int
    name: str
    preparation: str
    reference_amount: Decimal
    reference_unit: ReferenceUnit
    household_mass_g: Decimal | None
    scaling: Scaling
    composite_method: CompositeMethod
    accepted_units: list[ReferenceUnit]
    blocks: dict[Block, Decimal | None] = Field(description="Blocks for the reference amount")

    @classmethod
    def build(cls, summary: EquivalenceSummary, ref: EquivalenceRef) -> EquivalenceMatch:
        units = [ref.reference_unit]
        if (
            ref.scaling is Scaling.LINEAR
            and ref.reference_unit is ReferenceUnit.HOUSEHOLD
            and ref.household_mass_g is not None
        ):
            units.append(ReferenceUnit.GRAM)
        return cls(
            equivalence_id=summary.id,
            equivalence_version_id=ref.version_id,
            revision=ref.revision,
            name=ref.name,
            preparation=ref.preparation,
            reference_amount=ref.reference_amount,
            reference_unit=ref.reference_unit,
            household_mass_g=ref.household_mass_g,
            scaling=ref.scaling,
            composite_method=ref.composite_method,
            accepted_units=units,
            blocks=summary.blocks,
        )


class EquivalenceSearchView(BaseModel):
    query: str
    block: Block | None
    results: list[EquivalenceMatch] = Field(description="Best match first, at most 25")


class EquivalenceTableView(BaseModel):
    equivalences: list[EquivalenceMatch]
