"""Views of the weekly summary and of next-meal suggestions, shared by the API and MCP."""

import datetime
from decimal import Decimal
from enum import StrEnum
from uuid import UUID

from pydantic import BaseModel, Field

from bitelens.engine.blocks import Block
from bitelens.meals.schemas import (
    CoverageView,
    QuestionView,
    SlotState,
    VerdictState,
)
from bitelens.plans.schemas import Variant

# Weekly summary ---------------------------------------------------------------------------


class DayLogState(StrEnum):
    COMPLETE = "complete"
    """Every required and logged optional slot is confirmed or skipped."""
    PARTIAL = "partial"
    """Some slots are logged and some are not."""
    WITHOUT_INFORMATION = "without_information"
    """No slot is logged. Not zero intake."""
    FUTURE = "future"
    """After the account's local today. Not counted in coverage."""
    NO_PLAN = "no_plan"
    """No plan version covers the date."""


class WeekSlotView(BaseModel):
    key: str
    required: bool
    state: SlotState
    meal_id: UUID | None
    evaluable: bool = Field(description="Confirmed, with every prescribed block known")
    verdict: VerdictState | None


class WeekDayView(BaseModel):
    date: datetime.date
    variant: Variant
    plan_version_id: UUID | None
    state: DayLogState
    in_progress: bool = Field(description="The account's local today. It can still change")
    coverage: CoverageView
    slots: list[WeekSlotView]


class WeekCoverageView(BaseModel):
    numerator: int = Field(description="Confirmed or skipped slots on the counted days")
    denominator: int = Field(description="Required and logged optional slots on counted days")
    through: datetime.date | None = Field(
        description="Last counted day: the week's end or today. `null` when the week has not begun"
    )
    days_counted: int = Field(description="Days up to and including today")
    days_complete: int
    days_partial: int
    days_without_information: int
    days_without_plan: int
    confirmed: int
    skipped: int
    without_information: int = Field(description="Required slots with no record. Never zero intake")
    evaluable_meals: int = Field(description="Confirmed meals with every prescribed block known")


class SlotTendencyView(BaseModel):
    slot: str
    evaluable: int = Field(description="Confirmed meals that prescribe the block and know it")
    below: int
    within: int
    above: int
    unknown: int = Field(
        description="Confirmed meals that prescribe the block but leave it unknown"
    )
    deficit: Decimal = Field(description="Sum of the evaluable meals' deficits")
    excess: Decimal = Field(description="Sum of the evaluable meals' excesses")


class WeekBlockView(BaseModel):
    block: Block
    prescribed: bool = Field(description="Some confirmed meal of the week prescribes the block")
    evaluable: int
    below: int
    within: int
    above: int
    unknown: int
    deficit: Decimal | None = Field(description="Summed per meal. Never netted against excess")
    excess: Decimal | None = Field(description="Summed per meal. Never netted against deficit")
    unprescribed_contribution: Decimal | None = Field(
        description="Amount logged in meals that do not prescribe the block. `null` if unknown"
    )
    slots: list[SlotTendencyView] = Field(description="Per slot, for slots that prescribe it")


class PatternDirection(StrEnum):
    BELOW = "below"
    ABOVE = "above"


class PatternRuleView(BaseModel):
    min_evaluable: int = Field(description="Evaluable meals needed in the same slot and block")
    min_occurrences: int = Field(description="Meals in the same direction needed")


class PatternView(BaseModel):
    block: Block
    slot: str
    direction: PatternDirection
    count: int
    evaluable: int = Field(description="The denominator: evaluable meals of the slot and block")
    unknown: int = Field(description="Meals of the slot left out because the block is unknown")
    dates: list[datetime.date]
    amount: Decimal = Field(description="Summed deficit or excess of the counted meals")
    statement: str = Field(description="The pattern as a fact, with no cause")


class WeekQuestionView(BaseModel):
    date: datetime.date
    slot: str
    meal_id: UUID
    question: QuestionView


class WeekSummaryView(BaseModel):
    start_date: datetime.date = Field(description="Monday")
    end_date: datetime.date = Field(description="Sunday")
    timezone: str
    today: datetime.date = Field(description="The account's local date when computed")
    rules_version: str
    coverage: WeekCoverageView
    days: list[WeekDayView]
    blocks: list[WeekBlockView]
    pattern_rule: PatternRuleView
    patterns: list[PatternView]
    verdicts: dict[VerdictState, int] = Field(description="Verdict states of confirmed meals")
    pending_questions: list[WeekQuestionView]
