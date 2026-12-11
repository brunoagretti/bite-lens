"""add account and setup tables

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-11 00:57:12.462634
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0002"
down_revision: str | Sequence[str] | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS unaccent WITH SCHEMA public")
    op.execute(
        "CREATE TEXT SEARCH CONFIGURATION public.bitelens_spanish (COPY = pg_catalog.spanish)"
    )
    op.execute(
        "ALTER TEXT SEARCH CONFIGURATION public.bitelens_spanish ALTER MAPPING "
        "FOR word, hword, hword_part WITH public.unaccent, pg_catalog.spanish_stem"
    )
    op.create_table(
        "users",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("subject", sa.String(length=255), nullable=False),
        sa.Column("allowed", sa.Boolean(), nullable=False),
        sa.Column("locale", sa.String(length=16), nullable=False),
        sa.Column("timezone", sa.String(length=64), nullable=False),
        sa.Column("units", sa.String(length=16), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_users")),
        sa.UniqueConstraint("subject", name=op.f("uq_users_subject")),
    )
    op.create_table(
        "audit_log",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("route", sa.String(length=200), nullable=False),
        sa.Column(
            "occurred_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("affected_ids", postgresql.ARRAY(sa.Uuid()), nullable=False),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name=op.f("fk_audit_log_user_id_users"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_audit_log")),
    )
    op.create_index(op.f("ix_audit_log_user_id"), "audit_log", ["user_id"], unique=False)
    op.create_table(
        "day_overrides",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("local_date", sa.Date(), nullable=False),
        sa.Column("variant", sa.String(length=8), nullable=False),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_day_overrides_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_day_overrides")),
        sa.UniqueConstraint("user_id", "local_date", name="uq_day_overrides_owner_date"),
    )
    op.create_table(
        "equivalences",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_equivalences_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_equivalences")),
        sa.UniqueConstraint("user_id", "id", name="uq_equivalences_owner_id"),
    )
    op.create_table(
        "plans",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name=op.f("fk_plans_user_id_users"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_plans")),
        sa.UniqueConstraint("user_id", "id", name="uq_plans_owner_id"),
        sa.UniqueConstraint("user_id", name=op.f("uq_plans_user_id")),
    )
    op.create_table(
        "sessions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("token_hash", sa.String(length=64), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], name=op.f("fk_sessions_user_id_users"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_sessions")),
        sa.UniqueConstraint("token_hash", name=op.f("uq_sessions_token_hash")),
    )
    op.create_index(op.f("ix_sessions_user_id"), "sessions", ["user_id"], unique=False)
    op.create_table(
        "training_calendar",
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("training_weekdays", postgresql.ARRAY(sa.String(length=9)), nullable=False),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_training_calendar_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("user_id", name=op.f("pk_training_calendar")),
    )
    op.create_table(
        "equivalence_versions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("equivalence_id", sa.Uuid(), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("preparation", sa.String(length=200), nullable=False),
        sa.Column("reference_amount", sa.Numeric(), nullable=False),
        sa.Column("reference_unit", sa.String(length=9), nullable=False),
        sa.Column("household_description", sa.String(length=200), nullable=True),
        sa.Column("household_mass_g", sa.Numeric(), nullable=True),
        sa.Column("scaling", sa.String(length=8), nullable=False),
        sa.Column("composite_method", sa.String(length=20), nullable=False),
        sa.Column("source", sa.String(length=16), nullable=False),
        sa.Column("source_note", sa.String(), nullable=True),
        sa.Column("allergen_status", sa.String(length=8), nullable=False),
        sa.Column("prot", sa.Numeric(), nullable=True),
        sa.Column("cho", sa.Numeric(), nullable=True),
        sa.Column("veg_a", sa.Numeric(), nullable=True),
        sa.Column("veg_b", sa.Numeric(), nullable=True),
        sa.Column("fat", sa.Numeric(), nullable=True),
        sa.Column("fruit", sa.Numeric(), nullable=True),
        sa.Column(
            "search_document",
            postgresql.TSVECTOR(),
            sa.Computed(
                "setweight(to_tsvector('public.bitelens_spanish'::regconfig, name), 'A') || "
                "setweight(to_tsvector('public.bitelens_spanish'::regconfig, preparation), 'B')",
                persisted=True,
            ),
            nullable=False,
        ),
        sa.CheckConstraint(
            "(reference_unit = 'household' AND household_description IS NOT NULL "
            "AND household_mass_g IS NOT NULL AND household_mass_g > 0) OR "
            "(reference_unit <> 'household' AND household_description IS NULL "
            "AND household_mass_g IS NULL)",
            name=op.f("ck_equivalence_versions_household_measure"),
        ),
        sa.CheckConstraint(
            "reference_amount > 0", name=op.f("ck_equivalence_versions_positive_reference")
        ),
        sa.ForeignKeyConstraint(
            ["user_id", "equivalence_id"],
            ["equivalences.user_id", "equivalences.id"],
            name=op.f("fk_equivalence_versions_user_id_equivalences"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_equivalence_versions")),
        sa.UniqueConstraint(
            "user_id", "equivalence_id", "revision", name="uq_equivalence_versions_owner_revision"
        ),
        sa.UniqueConstraint("user_id", "id", name="uq_equivalence_versions_owner_id"),
    )
    op.create_index(
        "ix_equivalence_versions_search",
        "equivalence_versions",
        ["search_document"],
        unique=False,
        postgresql_using="gin",
    )
    op.create_table(
        "plan_versions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("plan_id", sa.Uuid(), nullable=False),
        sa.Column("effective_from", sa.Date(), nullable=False),
        sa.Column("source", sa.String(length=16), nullable=False),
        sa.Column("instructions", sa.String(), nullable=False),
        sa.Column("timezone", sa.String(length=64), nullable=False),
        sa.ForeignKeyConstraint(
            ["user_id", "plan_id"],
            ["plans.user_id", "plans.id"],
            name=op.f("fk_plan_versions_user_id_plans"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_plan_versions")),
        sa.UniqueConstraint(
            "user_id", "effective_from", name="uq_plan_versions_owner_effective_from"
        ),
        sa.UniqueConstraint("user_id", "id", name="uq_plan_versions_owner_id"),
    )
    op.create_table(
        "composite_ingredients",
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("recipe_version_id", sa.Uuid(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("ingredient_version_id", sa.Uuid(), nullable=False),
        sa.Column("quantity", sa.Numeric(), nullable=False),
        sa.Column("oil", sa.String(length=8), nullable=True),
        sa.CheckConstraint("quantity > 0", name=op.f("ck_composite_ingredients_positive_quantity")),
        sa.ForeignKeyConstraint(
            ["user_id", "ingredient_version_id"],
            ["equivalence_versions.user_id", "equivalence_versions.id"],
            name="fk_composite_ingredients_ingredient",
            initially="DEFERRED",
            deferrable=True,
        ),
        sa.ForeignKeyConstraint(
            ["user_id", "recipe_version_id"],
            ["equivalence_versions.user_id", "equivalence_versions.id"],
            name="fk_composite_ingredients_recipe",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint(
            "user_id", "recipe_version_id", "position", name=op.f("pk_composite_ingredients")
        ),
    )
    op.create_table(
        "equivalence_nutrients",
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("version_id", sa.Uuid(), nullable=False),
        sa.Column("nutrient", sa.String(length=32), nullable=False),
        sa.Column("amount", sa.Numeric(), nullable=True),
        sa.Column("source", sa.String(length=200), nullable=False),
        sa.CheckConstraint(
            "amount >= 0", name=op.f("ck_equivalence_nutrients_non_negative_amount")
        ),
        sa.ForeignKeyConstraint(
            ["user_id", "version_id"],
            ["equivalence_versions.user_id", "equivalence_versions.id"],
            name=op.f("fk_equivalence_nutrients_user_id_equivalence_versions"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint(
            "user_id", "version_id", "nutrient", name=op.f("pk_equivalence_nutrients")
        ),
    )
    op.create_table(
        "meal_slots",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("version_id", sa.Uuid(), nullable=False),
        sa.Column("key", sa.String(length=40), nullable=False),
        sa.Column("label", sa.String(length=200), nullable=False),
        sa.Column("local_time", sa.Time(), nullable=False),
        sa.Column("required", sa.Boolean(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(
            ["user_id", "version_id"],
            ["plan_versions.user_id", "plan_versions.id"],
            name=op.f("fk_meal_slots_user_id_plan_versions"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_meal_slots")),
        sa.UniqueConstraint("user_id", "id", name="uq_meal_slots_owner_id"),
        sa.UniqueConstraint("user_id", "version_id", "key", name="uq_meal_slots_owner_version_key"),
    )
    op.create_index(
        "ix_meal_slots_owner_version_position",
        "meal_slots",
        ["user_id", "version_id", "position"],
        unique=False,
    )
    op.create_table(
        "slot_targets",
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("slot_id", sa.Uuid(), nullable=False),
        sa.Column("variant", sa.String(length=8), nullable=False),
        sa.Column("block", sa.String(length=8), nullable=False),
        sa.Column("min", sa.Numeric(), nullable=False),
        sa.Column("max", sa.Numeric(), nullable=False),
        sa.Column("weight", sa.Numeric(), nullable=False),
        sa.CheckConstraint(
            "min >= 0 AND max >= min AND weight > 0", name=op.f("ck_slot_targets_valid_target")
        ),
        sa.ForeignKeyConstraint(
            ["user_id", "slot_id"],
            ["meal_slots.user_id", "meal_slots.id"],
            name=op.f("fk_slot_targets_user_id_meal_slots"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint(
            "user_id", "slot_id", "variant", "block", name=op.f("pk_slot_targets")
        ),
    )


def downgrade() -> None:
    op.drop_table("slot_targets")
    op.drop_index("ix_meal_slots_owner_version_position", table_name="meal_slots")
    op.drop_table("meal_slots")
    op.drop_table("equivalence_nutrients")
    op.drop_table("composite_ingredients")
    op.drop_table("plan_versions")
    op.drop_index(
        "ix_equivalence_versions_search", table_name="equivalence_versions", postgresql_using="gin"
    )
    op.drop_table("equivalence_versions")
    op.drop_table("training_calendar")
    op.drop_index(op.f("ix_sessions_user_id"), table_name="sessions")
    op.drop_table("sessions")
    op.drop_table("plans")
    op.drop_table("equivalences")
    op.drop_table("day_overrides")
    op.drop_index(op.f("ix_audit_log_user_id"), table_name="audit_log")
    op.drop_table("audit_log")
    op.drop_table("users")
    op.execute("DROP TEXT SEARCH CONFIGURATION public.bitelens_spanish")
    op.execute("DROP EXTENSION IF EXISTS unaccent")
