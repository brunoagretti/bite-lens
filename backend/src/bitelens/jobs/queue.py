"""Transactional PostgreSQL queue. Each claim is fenced by a fresh lease token."""

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from enum import StrEnum
from random import SystemRandom
from uuid import UUID, uuid4

from sqlalchemy import and_, func, or_, select, update
from sqlalchemy.orm import Session
from sqlalchemy.sql import Select

from bitelens.jobs.models import Job, JobAttempt, ModelCall

LEASE = timedelta(seconds=120)
MAX_ATTEMPTS = 3


class JobError(StrEnum):
    TIMEOUT = "timeout"
    RATE_LIMIT = "rate_limit"
    UNAVAILABLE = "unavailable"
    REFUSED = "refused"
    INVALID_OUTPUT = "invalid_output"
    AUTHORIZATION = "authorization"
    VALIDATION = "validation"
    QUOTA = "quota"
    DISABLED = "provider_disabled"
    INTERNAL = "internal"
    DEADLINE = "deadline"
    LEASE_EXPIRED = "lease_expired"


TRANSIENT_ERRORS = {
    JobError.TIMEOUT,
    JobError.RATE_LIMIT,
    JobError.UNAVAILABLE,
    JobError.LEASE_EXPIRED,
}


@dataclass(frozen=True, slots=True)
class Claim:
    id: UUID
    user_id: UUID
    revision_id: UUID | None
    version_id: UUID | None
    token: UUID
    attempt: int
    deadline: datetime
    terminal_error: JobError | None


def close_attempt(
    db: Session, job: Job, now: datetime, outcome: str, error: JobError | None = None
) -> None:
    db.execute(
        update(JobAttempt)
        .where(
            JobAttempt.job_id == job.id,
            JobAttempt.user_id == job.user_id,
            JobAttempt.number == job.attempt_count,
            JobAttempt.outcome == "running",
        )
        .values(finished_at=now, outcome=outcome, error_class=error)
    )
    db.execute(
        update(ModelCall)
        .where(
            ModelCall.job_id == job.id,
            ModelCall.user_id == job.user_id,
            ModelCall.attempt_number == job.attempt_count,
            ModelCall.outcome == "running",
        )
        .values(outcome=outcome)
    )


def claim_job(db: Session, now: datetime) -> Claim | None:
    job = db.scalar(
        select(Job)
        .where(
            or_(
                and_(Job.state == "queued", or_(Job.run_after <= now, Job.deadline <= now)),
                and_(
                    Job.state == "running",
                    or_(
                        Job.lease_until <= now,
                        and_(
                            Job.deadline <= now, Job.error_class.is_distinct_from(JobError.DEADLINE)
                        ),
                    ),
                ),
            )
        )
        .order_by(Job.run_after, Job.id)
        .limit(1)
        .with_for_update(skip_locked=True)
    )
    if job is None:
        return None
    terminal_error = None
    if job.deadline <= now:
        terminal_error = JobError.DEADLINE
    elif job.attempt_count >= MAX_ATTEMPTS:
        terminal_error = JobError.LEASE_EXPIRED

    if job.state == "running":
        close_attempt(db, job, now, "failed", terminal_error or JobError.LEASE_EXPIRED)

    job.state = "running"
    # A terminal deadline claim keeps its cleanup lease even after the job deadline.
    job.error_class = terminal_error
    token = job.lease_token = uuid4()
    job.lease_until = now + LEASE
    if terminal_error is None:
        job.attempt_count += 1
        db.add(
            JobAttempt(user_id=job.user_id, job_id=job.id, number=job.attempt_count, started_at=now)
        )

    return Claim(
        job.id,
        job.user_id,
        job.revision_id,
        job.version_id,
        token,
        job.attempt_count,
        job.deadline,
        terminal_error,
    )


def owned_job(db: Session, claim: Claim) -> Job | None:
    return db.scalar(
        select(Job)
        .where(
            Job.id == claim.id,
            Job.user_id == claim.user_id,
            Job.state == "running",
            Job.lease_token == claim.token,
            Job.lease_until > func.clock_timestamp(),
        )
        .with_for_update()
    )


def renew_lease(db: Session, claim: Claim) -> bool:
    job = owned_job(db, claim)
    now = datetime.now(UTC)
    if job is None or now >= job.deadline:
        return False
    job.lease_until = now + LEASE
    return True


def end_job(
    db: Session,
    job: Job,
    now: datetime,
    outcome: str,
    error: JobError | None = None,
) -> None:
    close_attempt(db, job, now, outcome, error)
    job.state = outcome
    job.error_class = error
    job.lease_until = None
    job.lease_token = None


def retry_or_fail(
    db: Session,
    job: Job,
    now: datetime,
    error: JobError,
    retry_after: float = 0,
) -> None:
    if error in TRANSIENT_ERRORS and job.attempt_count < MAX_ATTEMPTS:
        base = 5 * 2 ** (job.attempt_count - 1)
        delay = max(retry_after, base + SystemRandom().uniform(0, base))
        if delay < (job.deadline - now).total_seconds():
            end_job(db, job, now, "retry", error)
            job.state = "queued"
            job.run_after = now + timedelta(seconds=delay)
            return
    end_job(db, job, now, "failed", error)


def cancel_verdict_jobs(db: Session, user_id: UUID, revisions: Select[UUID]) -> None:
    for job in db.scalars(
        select(Job)
        .where(
            Job.user_id == user_id,
            Job.revision_id.in_(revisions),
            Job.state.in_(("queued", "running")),
        )
        .order_by(Job.id)
        .with_for_update()
    ):
        end_job(db, job, datetime.now(UTC), "cancelled")
