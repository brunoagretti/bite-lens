"""add worker jobs and retrieval

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-11 06:25:22.057804
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from pgvector.sqlalchemy import VECTOR
from sqlalchemy.dialects import postgresql

revision: str = "0005"
down_revision: str | Sequence[str] | None = "0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "equivalence_embeddings",
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("version_id", sa.Uuid(), nullable=False),
        sa.Column("model_id", sa.String(length=128), nullable=False),
        sa.Column("embedding", VECTOR(128), nullable=False),
        sa.ForeignKeyConstraint(
            ["user_id", "version_id"],
            ["equivalence_versions.user_id", "equivalence_versions.id"],
            name=op.f("fk_equivalence_embeddings_user_id_equivalence_versions"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint(
            "user_id", "version_id", "model_id", name=op.f("pk_equivalence_embeddings")
        ),
    )
    op.create_table(
        "jobs",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("kind", sa.String(length=12), nullable=False),
        sa.Column("revision_id", sa.Uuid(), nullable=True),
        sa.Column("version_id", sa.Uuid(), nullable=True),
        sa.Column("state", sa.String(length=12), server_default="queued", nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "run_after", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
        ),
        sa.Column(
            "deadline",
            sa.DateTime(timezone=True),
            server_default=sa.text("now() + interval '15 minutes'"),
            nullable=False,
        ),
        sa.Column("lease_until", sa.DateTime(timezone=True), nullable=True),
        sa.Column("lease_token", sa.Uuid(), nullable=True),
        sa.Column("attempt_count", sa.Integer(), server_default="0", nullable=False),
        sa.Column("error_class", sa.String(length=32), nullable=True),
        sa.CheckConstraint(
            "(kind = 'verdict' AND revision_id IS NOT NULL AND version_id IS NULL) OR "
            "(kind = 'embed' AND version_id IS NOT NULL AND revision_id IS NULL)",
            name=op.f("ck_jobs_kind_target"),
        ),
        sa.CheckConstraint("attempt_count BETWEEN 0 AND 3", name=op.f("ck_jobs_attempt_limit")),
        sa.ForeignKeyConstraint(
            ["user_id", "revision_id"],
            ["meal_revisions.user_id", "meal_revisions.id"],
            name=op.f("fk_jobs_user_id_meal_revisions"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["user_id", "version_id"],
            ["equivalence_versions.user_id", "equivalence_versions.id"],
            name=op.f("fk_jobs_user_id_equivalence_versions"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_jobs")),
        sa.UniqueConstraint("user_id", "id", name="uq_jobs_owner_id"),
    )
    op.create_index("ix_jobs_owner_revision", "jobs", ["user_id", "revision_id"], unique=False)
    op.create_index("ix_jobs_owner_version", "jobs", ["user_id", "version_id"], unique=False)
    op.create_index("ix_jobs_state_lease_until", "jobs", ["state", "lease_until"], unique=False)
    op.create_index("ix_jobs_state_run_after", "jobs", ["state", "run_after"], unique=False)
    op.create_index(
        "uq_jobs_active_verdict",
        "jobs",
        ["user_id", "revision_id"],
        unique=True,
        postgresql_where=sa.text("revision_id IS NOT NULL AND state IN ('queued', 'running')"),
    )
    op.create_table(
        "job_attempts",
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("job_id", sa.Uuid(), nullable=False),
        sa.Column("number", sa.Integer(), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("outcome", sa.String(length=16), server_default="running", nullable=False),
        sa.Column("error_class", sa.String(length=32), nullable=True),
        sa.ForeignKeyConstraint(
            ["user_id", "job_id"],
            ["jobs.user_id", "jobs.id"],
            name=op.f("fk_job_attempts_user_id_jobs"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("user_id", "job_id", "number", name=op.f("pk_job_attempts")),
    )
    op.create_table(
        "model_calls",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("job_id", sa.Uuid(), nullable=False),
        sa.Column("attempt_number", sa.Integer(), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("provider", sa.String(length=32), nullable=False),
        sa.Column("model_id", sa.String(length=128), nullable=False),
        sa.Column("prompt_version", sa.String(length=64), nullable=True),
        sa.Column("input_tokens", sa.Integer(), nullable=True),
        sa.Column("output_tokens", sa.Integer(), nullable=True),
        sa.Column("cost_usd", sa.Numeric(), nullable=True),
        sa.Column("reserved_usd", sa.Numeric(), server_default="0", nullable=False),
        sa.Column("latency_ms", sa.Integer(), nullable=True),
        sa.Column("outcome", sa.String(length=32), nullable=False),
        sa.ForeignKeyConstraint(
            ["user_id", "job_id", "attempt_number"],
            ["job_attempts.user_id", "job_attempts.job_id", "job_attempts.number"],
            name=op.f("fk_model_calls_user_id_job_attempts"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_model_calls")),
        sa.UniqueConstraint("user_id", "id", name="uq_model_calls_owner_id"),
        sa.UniqueConstraint("user_id", "job_id", "attempt_number", name="uq_model_calls_attempt"),
    )
    op.create_index(
        "ix_model_calls_provider_started", "model_calls", ["provider", "started_at"], unique=False
    )
    op.add_column("verdicts", sa.Column("result_label", sa.String(length=16), nullable=True))
    op.add_column("verdicts", sa.Column("error_class", sa.String(length=32), nullable=True))
    op.add_column(
        "verdicts",
        sa.Column("input_snapshot", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    )
    op.add_column("verdicts", sa.Column("model_call_id", sa.Uuid(), nullable=True))
    op.create_foreign_key(
        "fk_verdicts_model_call",
        "verdicts",
        "model_calls",
        ["user_id", "model_call_id"],
        ["user_id", "id"],
        initially="DEFERRED",
        deferrable=True,
    )

    # Recover the step 03 placeholder for current confirmed meals. Queue only active versions.
    op.execute("""
        INSERT INTO jobs (id, user_id, kind, revision_id)
        SELECT gen_random_uuid(), v.user_id, 'verdict', v.revision_id
        FROM verdicts v JOIN meal_revisions r ON (r.user_id, r.id) = (v.user_id, v.revision_id)
        JOIN meals m ON (m.user_id, m.id) = (r.user_id, r.meal_id)
        WHERE v.state = 'computing' AND m.status = 'confirmed' AND r.revision = m.current_revision
    """)
    op.execute("""
        UPDATE verdicts v SET state = 'stale'
        WHERE v.state = 'computing' AND NOT EXISTS (
            SELECT 1 FROM jobs j WHERE (j.user_id, j.revision_id) = (v.user_id, v.revision_id)
        )
    """)
    op.execute("""
        INSERT INTO jobs (id, user_id, kind, version_id)
        SELECT gen_random_uuid(), v.user_id, 'embed', v.id FROM equivalence_versions v
        JOIN equivalences e ON (e.user_id, e.id) = (v.user_id, v.equivalence_id)
        WHERE e.archived_at IS NULL AND v.revision = (
            SELECT max(latest.revision) FROM equivalence_versions latest
            WHERE latest.user_id = v.user_id AND latest.equivalence_id = v.equivalence_id
        )
    """)


def downgrade() -> None:
    # The previous API cannot deserialize the stale history state.
    op.execute("""
        UPDATE verdicts SET state = 'failed', explanation = NULL
        WHERE state = 'stale'
    """)
    op.drop_constraint("fk_verdicts_model_call", "verdicts", type_="foreignkey")
    op.drop_column("verdicts", "model_call_id")
    op.drop_column("verdicts", "input_snapshot")
    op.drop_column("verdicts", "error_class")
    op.drop_column("verdicts", "result_label")
    op.drop_index("ix_model_calls_provider_started", table_name="model_calls")
    op.drop_table("model_calls")
    op.drop_table("job_attempts")
    op.drop_index(
        "uq_jobs_active_verdict",
        table_name="jobs",
        postgresql_where=sa.text("revision_id IS NOT NULL AND state IN ('queued', 'running')"),
    )
    op.drop_index("ix_jobs_state_run_after", table_name="jobs")
    op.drop_index("ix_jobs_state_lease_until", table_name="jobs")
    op.drop_index("ix_jobs_owner_version", table_name="jobs")
    op.drop_index("ix_jobs_owner_revision", table_name="jobs")
    op.drop_table("jobs")
    op.drop_table("equivalence_embeddings")
