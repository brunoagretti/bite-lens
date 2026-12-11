from datetime import date, time
from enum import StrEnum
from typing import Annotated, Self
from uuid import UUID

from pydantic import BaseModel, Field, field_validator, model_validator

from bitelens.engine.blocks import Block
from bitelens.engine.difference import Target
from bitelens.schemas import Command, NonNegativeDecimal, PositiveDecimal, ShortText


class Variant(StrEnum):
    TRAINING = "training"
    REST = "rest"


class Weekday(StrEnum):
    MONDAY = "monday"
    TUESDAY = "tuesday"
    WEDNESDAY = "wednesday"
    THURSDAY = "thursday"
    FRIDAY = "friday"
    SATURDAY = "saturday"
    SUNDAY = "sunday"


class PlanSource(StrEnum):
    PROFESSIONAL = "professional"
    SELF_DEFINED = "self_defined"


class SlotInput(Command):
    key: Annotated[str, Field(pattern=r"^[a-z][a-z0-9_]{0,39}$")]
    label: ShortText
    local_time: time
    required: bool
    position: Annotated[int, Field(ge=0, le=999)]

    @field_validator("local_time")
    @classmethod
    def wall_time(cls, value: time) -> time:
        if value.tzinfo is not None:
            raise ValueError("use a local time without an offset")
        return value


class SlotView(SlotInput):
    id: UUID


class TargetInput(Command):
    min: NonNegativeDecimal
    max: NonNegativeDecimal
    weight: PositiveDecimal

    def to_target(self) -> Target:
        return Target(self.min, self.max, self.weight)

    @model_validator(mode="after")
    def valid_interval(self) -> Self:
        self.to_target()
        return self


type TargetsBySlot = dict[str, dict[Block, TargetInput | None]]


class VariantTargets(Command):
    targets_by_slot: TargetsBySlot


class PlanVariants(Command):
    training: VariantTargets
    rest: VariantTargets


class PlanVersionInput(Command):
    effective_from: date | None = None
    source: PlanSource
    instructions: Annotated[str, Field(max_length=10000)] = ""
    meal_slots: Annotated[list[SlotInput], Field(min_length=1, max_length=30)]
    variants: PlanVariants

    @model_validator(mode="after")
    def valid_slots(self) -> Self:
        keys = {slot.key for slot in self.meal_slots}
        positions = {slot.position for slot in self.meal_slots}
        if len(keys) != len(self.meal_slots) or len(positions) != len(self.meal_slots):
            raise ValueError("slot keys and positions must be unique per version")
        for variant in (self.variants.training, self.variants.rest):
            if variant.targets_by_slot.keys() - keys:
                raise ValueError("targets must refer to a slot in this version")
        return self


class PlanView(BaseModel):
    id: UUID


class VersionSummary(BaseModel):
    id: UUID
    plan_id: UUID
    effective_from: date
    effective_until: date | None
    source: PlanSource


class PlanVersionView(VersionSummary):
    instructions: str
    timezone: str
    meal_slots: list[SlotView]
    variants: PlanVariants


class CalendarInput(Command):
    training_weekdays: Annotated[list[Weekday], Field(max_length=7)]

    @field_validator("training_weekdays")
    @classmethod
    def unique_weekdays(cls, value: list[Weekday]) -> list[Weekday]:
        selected = set(value)
        if len(selected) != len(value):
            raise ValueError("weekdays must be unique")
        return [day for day in Weekday if day in selected]


class CalendarView(CalendarInput):
    pass


class DayOverrideInput(Command):
    variant: Variant | None
    re_evaluate: bool = Field(
        default=False,
        description="Confirms re-evaluating the day's confirmed meals when the variant changes",
    )


class DayVariantView(BaseModel):
    date: date
    variant: Variant
    overridden: bool
