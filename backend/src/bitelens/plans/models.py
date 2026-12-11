"""Plan revisions, their targets and the training calendar."""

from datetime import date, time
from decimal import Decimal
from uuid import UUID, uuid4

from sqlalchemy import (
    CheckConstraint,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Numeric,
    String,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import Mapped, mapped_column

from bitelens.db import Base


class Plan(Base):
    __tablename__ = "plans"
    __table_args__ = (UniqueConstraint("user_id", "id", name="uq_" + __tablename__ + "_owner_id"),)

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), unique=True)


class PlanVersion(Base):
    __tablename__ = "plan_versions"
    __table_args__ = (
        ForeignKeyConstraint(
            ["user_id", "plan_id"], ["plans.user_id", "plans.id"], ondelete="CASCADE"
        ),
        UniqueConstraint("user_id", "id", name="uq_" + __tablename__ + "_owner_id"),
        UniqueConstraint("user_id", "effective_from", name="uq_plan_versions_owner_effective_from"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    user_id: Mapped[UUID]
    plan_id: Mapped[UUID]
    effective_from: Mapped[date]
    source: Mapped[str] = mapped_column(String(16))
    instructions: Mapped[str]
    timezone: Mapped[str] = mapped_column(String(64))


class MealSlot(Base):
    __tablename__ = "meal_slots"
    __table_args__ = (
        ForeignKeyConstraint(
            ["user_id", "version_id"],
            ["plan_versions.user_id", "plan_versions.id"],
            ondelete="CASCADE",
        ),
        UniqueConstraint("user_id", "id", name="uq_" + __tablename__ + "_owner_id"),
        UniqueConstraint("user_id", "version_id", "key", name="uq_meal_slots_owner_version_key"),
        Index("ix_meal_slots_owner_version_position", "user_id", "version_id", "position"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    user_id: Mapped[UUID]
    version_id: Mapped[UUID]
    key: Mapped[str] = mapped_column(String(40))
    label: Mapped[str] = mapped_column(String(200))
    local_time: Mapped[time]
    required: Mapped[bool]
    position: Mapped[int]


class SlotTarget(Base):
    __tablename__ = "slot_targets"
    __table_args__ = (
        ForeignKeyConstraint(
            ["user_id", "slot_id"],
            ["meal_slots.user_id", "meal_slots.id"],
            ondelete="CASCADE",
        ),
        CheckConstraint("min >= 0 AND max >= min AND weight > 0", name="valid_target"),
    )

    user_id: Mapped[UUID] = mapped_column(primary_key=True)
    slot_id: Mapped[UUID] = mapped_column(primary_key=True)
    variant: Mapped[str] = mapped_column(String(8), primary_key=True)
    block: Mapped[str] = mapped_column(String(8), primary_key=True)
    min: Mapped[Decimal] = mapped_column(Numeric)
    max: Mapped[Decimal] = mapped_column(Numeric)
    weight: Mapped[Decimal] = mapped_column(Numeric)


class TrainingCalendar(Base):
    __tablename__ = "training_calendar"

    user_id: Mapped[UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    training_weekdays: Mapped[list[str]] = mapped_column(ARRAY(String(9)))


class DayOverride(Base):
    __tablename__ = "day_overrides"
    __table_args__ = (
        UniqueConstraint("user_id", "local_date", name="uq_day_overrides_owner_date"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    local_date: Mapped[date]
    variant: Mapped[str] = mapped_column(String(8))
