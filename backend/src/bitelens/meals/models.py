"""Drafts, meals, immutable revisions and their facts, idempotency keys and day snapshots."""

from datetime import date, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Numeric,
    String,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.orm import Mapped, mapped_column

from bitelens.db import Base


class MealDraft(Base):
    __tablename__ = "meal_drafts"
    __table_args__ = (
        UniqueConstraint("user_id", "id", name="uq_" + __tablename__ + "_owner_id"),
        ForeignKeyConstraint(
            ["user_id", "base_meal_id"],
            ["meals.user_id", "meals.id"],
            name="fk_meal_drafts_base_meal",
            ondelete="CASCADE",
        ),
        Index("ix_meal_drafts_owner_expiry", "user_id", "expires_at"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    local_date: Mapped[date]
    slot_key: Mapped[str] = mapped_column(String(40))
    mode: Mapped[str] = mapped_column(String(16))
    origin: Mapped[str] = mapped_column(String(70))
    evidence_type: Mapped[str] = mapped_column(String(20))
    evidence_note: Mapped[str | None]
    status: Mapped[str] = mapped_column(String(10))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    base_meal_id: Mapped[UUID | None]
    base_revision: Mapped[int | None]
    meal_id: Mapped[UUID | None]
    state: Mapped[dict[str, Any]] = mapped_column(JSONB)
    blocks: Mapped[dict[str, Any]] = mapped_column(JSONB)


class Meal(Base):
    __tablename__ = "meals"
    __table_args__ = (
        UniqueConstraint("user_id", "id", name="uq_" + __tablename__ + "_owner_id"),
        Index("ix_meals_owner_date_slot", "user_id", "local_date", "slot_key"),
        # One confirmed or skipped meal per slot and date. Deleted meals keep their history.
        Index(
            "uq_meals_active_slot",
            "user_id",
            "local_date",
            "slot_key",
            unique=True,
            postgresql_where=text("status <> 'deleted'"),
        ),
        CheckConstraint("current_revision >= 1", name="positive_revision"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    local_date: Mapped[date]
    slot_key: Mapped[str] = mapped_column(String(40))
    timezone: Mapped[str] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(10))
    current_revision: Mapped[int]
    origin: Mapped[str] = mapped_column(String(70))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class MealRevision(Base):
    __tablename__ = "meal_revisions"
    __table_args__ = (
        ForeignKeyConstraint(
            ["user_id", "meal_id"], ["meals.user_id", "meals.id"], ondelete="CASCADE"
        ),
        ForeignKeyConstraint(
            ["user_id", "plan_version_id"],
            ["plan_versions.user_id", "plan_versions.id"],
            name="fk_meal_revisions_plan_version",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["user_id", "meal_slot_id"],
            ["meal_slots.user_id", "meal_slots.id"],
            name="fk_meal_revisions_meal_slot",
            ondelete="CASCADE",
        ),
        UniqueConstraint("user_id", "id", name="uq_" + __tablename__ + "_owner_id"),
        UniqueConstraint("user_id", "meal_id", "revision", name="uq_meal_revisions_owner_revision"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    user_id: Mapped[UUID]
    meal_id: Mapped[UUID]
    revision: Mapped[int]
    reason: Mapped[str] = mapped_column(String(16))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    mode: Mapped[str] = mapped_column(String(16))
    data_source: Mapped[str] = mapped_column(String(16))
    evidence_type: Mapped[str | None] = mapped_column(String(20))
    evidence_note: Mapped[str | None]
    plan_version_id: Mapped[UUID]
    meal_slot_id: Mapped[UUID]
    variant: Mapped[str] = mapped_column(String(8))
    rules_version: Mapped[str] = mapped_column(String(32))
    actor_id: Mapped[UUID]
    origin: Mapped[str] = mapped_column(String(70))
    draft_id: Mapped[UUID | None]
    state: Mapped[dict[str, Any] | None] = mapped_column(JSONB)


class MealItem(Base):
    __tablename__ = "meal_items"
    __table_args__ = (
        ForeignKeyConstraint(
            ["user_id", "revision_id"],
            ["meal_revisions.user_id", "meal_revisions.id"],
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["user_id", "equivalence_version_id"],
            ["equivalence_versions.user_id", "equivalence_versions.id"],
            name="fk_meal_items_equivalence_version",
        ),
    )

    user_id: Mapped[UUID] = mapped_column(primary_key=True)
    revision_id: Mapped[UUID] = mapped_column(primary_key=True)
    position: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(String(12))
    role: Mapped[str] = mapped_column(String(10))
    text: Mapped[str | None]
    equivalence_version_id: Mapped[UUID | None]
    quantity_amount: Mapped[Decimal | None] = mapped_column(Numeric)
    quantity_unit: Mapped[str | None] = mapped_column(String(9))
    consumed_fraction: Mapped[Decimal | None] = mapped_column(Numeric)
    evidence: Mapped[str | None] = mapped_column(String(24))
    prot: Mapped[Decimal | None] = mapped_column(Numeric)
    cho: Mapped[Decimal | None] = mapped_column(Numeric)
    veg_a: Mapped[Decimal | None] = mapped_column(Numeric)
    veg_b: Mapped[Decimal | None] = mapped_column(Numeric)
    fat: Mapped[Decimal | None] = mapped_column(Numeric)
    fruit: Mapped[Decimal | None] = mapped_column(Numeric)


class Question(Base):
    __tablename__ = "questions"
    __table_args__ = (
        ForeignKeyConstraint(
            ["user_id", "revision_id"],
            ["meal_revisions.user_id", "meal_revisions.id"],
            ondelete="CASCADE",
        ),
        UniqueConstraint("user_id", "id", name="uq_" + __tablename__ + "_owner_id"),
        UniqueConstraint("user_id", "revision_id", "key", name="uq_questions_owner_revision_key"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    user_id: Mapped[UUID]
    revision_id: Mapped[UUID]
    key: Mapped[str] = mapped_column(String(40))
    code: Mapped[str] = mapped_column(String(32))
    item_position: Mapped[int | None]
    affected_blocks: Mapped[list[str]] = mapped_column(ARRAY(String(8)))
    blocking: Mapped[bool]
    answer_state: Mapped[str] = mapped_column(String(10))
    answer_text: Mapped[str | None] = mapped_column(String(500))
    resolution_kind: Mapped[str | None] = mapped_column(String(16))
    covered_blocks: Mapped[list[str] | None] = mapped_column(ARRAY(String(8)))
    resolution_revision: Mapped[int | None]
    resolution_actor_id: Mapped[UUID | None]


class Answer(Base):
    __tablename__ = "answers"
    __table_args__ = (
        ForeignKeyConstraint(
            ["user_id", "question_id"], ["questions.user_id", "questions.id"], ondelete="CASCADE"
        ),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    user_id: Mapped[UUID]
    question_id: Mapped[UUID]
    state: Mapped[str] = mapped_column(String(10))
    text: Mapped[str | None] = mapped_column(String(500))
    item: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    consumed_fraction: Mapped[Decimal | None] = mapped_column(Numeric)
    actor_id: Mapped[UUID]
    origin: Mapped[str] = mapped_column(String(70))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class BlockResultRow(Base):
    __tablename__ = "block_results"
    __table_args__ = (
        ForeignKeyConstraint(
            ["user_id", "revision_id"],
            ["meal_revisions.user_id", "meal_revisions.id"],
            ondelete="CASCADE",
        ),
    )

    user_id: Mapped[UUID] = mapped_column(primary_key=True)
    revision_id: Mapped[UUID] = mapped_column(primary_key=True)
    block: Mapped[str] = mapped_column(String(8), primary_key=True)
    target_min: Mapped[Decimal | None] = mapped_column(Numeric)
    target_max: Mapped[Decimal | None] = mapped_column(Numeric)
    target_weight: Mapped[Decimal | None] = mapped_column(Numeric)
    observed: Mapped[Decimal | None] = mapped_column(Numeric)
    state: Mapped[str] = mapped_column(String(16))
    deficit: Mapped[Decimal | None] = mapped_column(Numeric)
    excess: Mapped[Decimal | None] = mapped_column(Numeric)
    rules_version: Mapped[str] = mapped_column(String(32))


class Verdict(Base):
    __tablename__ = "verdicts"
    __table_args__ = (
        ForeignKeyConstraint(
            ["user_id", "revision_id"],
            ["meal_revisions.user_id", "meal_revisions.id"],
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["user_id", "model_call_id"],
            ["model_calls.user_id", "model_calls.id"],
            name="fk_verdicts_model_call",
            deferrable=True,
            initially="DEFERRED",
        ),
        UniqueConstraint("user_id", "revision_id", name="uq_verdicts_owner_revision"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    user_id: Mapped[UUID]
    revision_id: Mapped[UUID]
    state: Mapped[str] = mapped_column(String(16))
    reasons: Mapped[list[str]] = mapped_column(ARRAY(String(24)))
    explanation: Mapped[str | None]
    result_label: Mapped[str | None] = mapped_column(String(16))
    error_class: Mapped[str | None] = mapped_column(String(32))
    input_snapshot: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    model_call_id: Mapped[UUID | None]
    prompt_version: Mapped[str | None] = mapped_column(String(64))
    model_id: Mapped[str | None] = mapped_column(String(128))
    rules_version: Mapped[str] = mapped_column(String(32))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class IdempotencyKey(Base):
    __tablename__ = "idempotency_keys"

    user_id: Mapped[UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    key: Mapped[str] = mapped_column(String(200), primary_key=True)
    operation: Mapped[str] = mapped_column(String(40))
    request_hash: Mapped[str] = mapped_column(String(64))
    response: Mapped[dict[str, Any]] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class DaySnapshot(Base):
    """The variant a day's records were evaluated with, frozen by the first record."""

    __tablename__ = "day_snapshots"
    __table_args__ = (
        ForeignKeyConstraint(
            ["user_id", "plan_version_id"],
            ["plan_versions.user_id", "plan_versions.id"],
            name="fk_day_snapshots_plan_version",
            ondelete="CASCADE",
        ),
    )

    user_id: Mapped[UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    local_date: Mapped[date] = mapped_column(primary_key=True)
    variant: Mapped[str] = mapped_column(String(8))
    plan_version_id: Mapped[UUID]
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
