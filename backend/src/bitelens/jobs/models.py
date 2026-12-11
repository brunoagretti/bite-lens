from datetime import datetime
from decimal import Decimal
from uuid import UUID, uuid4

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKeyConstraint,
    Index,
    Numeric,
    String,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from bitelens.db import Base


class Job(Base):
    __tablename__ = "jobs"
    __table_args__ = (
        ForeignKeyConstraint(
            ["user_id", "revision_id"],
            ["meal_revisions.user_id", "meal_revisions.id"],
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["user_id", "version_id"],
            ["equivalence_versions.user_id", "equivalence_versions.id"],
            ondelete="CASCADE",
        ),
        UniqueConstraint("user_id", "id", name="uq_jobs_owner_id"),
        CheckConstraint(
            "(kind = 'verdict' AND revision_id IS NOT NULL AND version_id IS NULL) OR "
            "(kind = 'embed' AND version_id IS NOT NULL AND revision_id IS NULL)",
            name="kind_target",
        ),
        CheckConstraint("attempt_count BETWEEN 0 AND 3", name="attempt_limit"),
        Index("ix_jobs_state_run_after", "state", "run_after"),
        Index("ix_jobs_state_lease_until", "state", "lease_until"),
        Index("ix_jobs_owner_revision", "user_id", "revision_id"),
        Index("ix_jobs_owner_version", "user_id", "version_id"),
        Index(
            "uq_jobs_active_verdict",
            "user_id",
            "revision_id",
            unique=True,
            postgresql_where=text("revision_id IS NOT NULL AND state IN ('queued', 'running')"),
        ),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    user_id: Mapped[UUID]
    kind: Mapped[str] = mapped_column(String(12))
    revision_id: Mapped[UUID | None]
    version_id: Mapped[UUID | None]
    state: Mapped[str] = mapped_column(String(12), server_default="queued")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    run_after: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    deadline: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=text("now() + interval '15 minutes'")
    )
    lease_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    lease_token: Mapped[UUID | None]
    attempt_count: Mapped[int] = mapped_column(server_default="0")
    error_class: Mapped[str | None] = mapped_column(String(32))


class JobAttempt(Base):
    __tablename__ = "job_attempts"
    __table_args__ = (
        ForeignKeyConstraint(
            ["user_id", "job_id"], ["jobs.user_id", "jobs.id"], ondelete="CASCADE"
        ),
    )

    user_id: Mapped[UUID] = mapped_column(primary_key=True)
    job_id: Mapped[UUID] = mapped_column(primary_key=True)
    number: Mapped[int] = mapped_column(primary_key=True)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    outcome: Mapped[str] = mapped_column(String(16), server_default="running")
    error_class: Mapped[str | None] = mapped_column(String(32))


class ModelCall(Base):
    __tablename__ = "model_calls"
    __table_args__ = (
        ForeignKeyConstraint(
            ["user_id", "job_id", "attempt_number"],
            ["job_attempts.user_id", "job_attempts.job_id", "job_attempts.number"],
            ondelete="CASCADE",
        ),
        UniqueConstraint("user_id", "id", name="uq_model_calls_owner_id"),
        UniqueConstraint("user_id", "job_id", "attempt_number", name="uq_model_calls_attempt"),
        Index("ix_model_calls_provider_started", "provider", "started_at"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    user_id: Mapped[UUID]
    job_id: Mapped[UUID]
    attempt_number: Mapped[int]
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    provider: Mapped[str] = mapped_column(String(32))
    model_id: Mapped[str] = mapped_column(String(128))
    prompt_version: Mapped[str | None] = mapped_column(String(64))
    input_tokens: Mapped[int | None]
    output_tokens: Mapped[int | None]
    cost_usd: Mapped[Decimal | None] = mapped_column(Numeric)
    reserved_usd: Mapped[Decimal] = mapped_column(Numeric, server_default="0")
    latency_ms: Mapped[int | None]
    outcome: Mapped[str] = mapped_column(String(32))
