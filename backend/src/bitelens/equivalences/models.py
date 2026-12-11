"""Equivalence identities, immutable revisions and pinned recipe ingredients."""

from datetime import datetime
from decimal import Decimal
from uuid import UUID, uuid4

from sqlalchemy import (
    CheckConstraint,
    Computed,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Numeric,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import TSVECTOR
from sqlalchemy.orm import Mapped, mapped_column

from bitelens.db import Base


class Equivalence(Base):
    __tablename__ = "equivalences"
    __table_args__ = (UniqueConstraint("user_id", "id", name="uq_" + __tablename__ + "_owner_id"),)

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class EquivalenceVersion(Base):
    __tablename__ = "equivalence_versions"
    __table_args__ = (
        ForeignKeyConstraint(
            ["user_id", "equivalence_id"],
            ["equivalences.user_id", "equivalences.id"],
            ondelete="CASCADE",
        ),
        UniqueConstraint("user_id", "id", name="uq_" + __tablename__ + "_owner_id"),
        UniqueConstraint(
            "user_id", "equivalence_id", "revision", name="uq_equivalence_versions_owner_revision"
        ),
        Index("ix_equivalence_versions_search", "search_document", postgresql_using="gin"),
        CheckConstraint("reference_amount > 0", name="positive_reference"),
        CheckConstraint(
            "(reference_unit = 'household' AND household_description IS NOT NULL "
            "AND household_mass_g IS NOT NULL AND household_mass_g > 0) OR "
            "(reference_unit <> 'household' AND household_description IS NULL "
            "AND household_mass_g IS NULL)",
            name="household_measure",
        ),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    user_id: Mapped[UUID]
    equivalence_id: Mapped[UUID]
    revision: Mapped[int]
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    name: Mapped[str] = mapped_column(String(200))
    preparation: Mapped[str] = mapped_column(String(200))
    reference_amount: Mapped[Decimal] = mapped_column(Numeric)
    reference_unit: Mapped[str] = mapped_column(String(9))
    household_description: Mapped[str | None] = mapped_column(String(200))
    household_mass_g: Mapped[Decimal | None] = mapped_column(Numeric)
    scaling: Mapped[str] = mapped_column(String(8))
    composite_method: Mapped[str] = mapped_column(String(20))
    source: Mapped[str] = mapped_column(String(16))
    source_note: Mapped[str | None]
    allergen_status: Mapped[str] = mapped_column(String(8))
    prot: Mapped[Decimal | None] = mapped_column(Numeric)
    cho: Mapped[Decimal | None] = mapped_column(Numeric)
    veg_a: Mapped[Decimal | None] = mapped_column(Numeric)
    veg_b: Mapped[Decimal | None] = mapped_column(Numeric)
    fat: Mapped[Decimal | None] = mapped_column(Numeric)
    fruit: Mapped[Decimal | None] = mapped_column(Numeric)
    search_document: Mapped[str] = mapped_column(
        TSVECTOR,
        Computed(
            "setweight(to_tsvector('public.bitelens_spanish'::regconfig, name), 'A') || "
            "setweight(to_tsvector('public.bitelens_spanish'::regconfig, preparation), 'B')",
            persisted=True,
        ),
    )


class CompositeIngredient(Base):
    __tablename__ = "composite_ingredients"
    __table_args__ = (
        ForeignKeyConstraint(
            ["user_id", "recipe_version_id"],
            ["equivalence_versions.user_id", "equivalence_versions.id"],
            name="fk_composite_ingredients_recipe",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["user_id", "ingredient_version_id"],
            ["equivalence_versions.user_id", "equivalence_versions.id"],
            name="fk_composite_ingredients_ingredient",
            deferrable=True,
            initially="DEFERRED",
        ),
        CheckConstraint("quantity > 0", name="positive_quantity"),
    )

    user_id: Mapped[UUID] = mapped_column(primary_key=True)
    recipe_version_id: Mapped[UUID] = mapped_column(primary_key=True)
    position: Mapped[int] = mapped_column(primary_key=True)
    ingredient_version_id: Mapped[UUID]
    quantity: Mapped[Decimal] = mapped_column(Numeric)
    oil: Mapped[str | None] = mapped_column(String(8))


class NutrientValue(Base):
    __tablename__ = "equivalence_nutrients"
    __table_args__ = (
        ForeignKeyConstraint(
            ["user_id", "version_id"],
            ["equivalence_versions.user_id", "equivalence_versions.id"],
            ondelete="CASCADE",
        ),
        CheckConstraint("amount >= 0", name="non_negative_amount"),
    )

    user_id: Mapped[UUID] = mapped_column(primary_key=True)
    version_id: Mapped[UUID] = mapped_column(primary_key=True)
    nutrient: Mapped[str] = mapped_column(String(32), primary_key=True)
    amount: Mapped[Decimal | None] = mapped_column(Numeric)
    source: Mapped[str] = mapped_column(String(200))
