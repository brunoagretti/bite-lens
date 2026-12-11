"""Serialize paid attempt reservations against the service and per-account caps."""

from datetime import datetime, timedelta
from decimal import Decimal

from sqlalchemy import distinct, func, select
from sqlalchemy.orm import Session

from bitelens.jobs.models import Job, ModelCall
from bitelens.jobs.queue import JobError
from bitelens.verdict.judge import AttemptError

MONTHLY_CEILING = Decimal("15")
# Stable application-specific advisory lock key, shared by all worker processes.
BUDGET_LOCK = 0x42495445


def check_budget(
    db: Session,
    job: Job,
    now: datetime,
    estimate: Decimal,
) -> None:
    db.execute(select(func.pg_advisory_xact_lock(BUDGET_LOCK)))
    month = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    day = now.replace(hour=0, minute=0, second=0, microsecond=0)
    paid = (ModelCall.provider != "fake", ModelCall.started_at >= month)
    committed = db.scalar(
        select(func.sum(func.coalesce(ModelCall.cost_usd, ModelCall.reserved_usd))).where(*paid)
    ) or Decimal(0)
    if committed + estimate > MONTHLY_CEILING:
        raise AttemptError(JobError.QUOTA)

    account = (*paid, ModelCall.user_id == job.user_id, ModelCall.job_id != job.id)
    for since, limit in ((month, 120), (day, 6)):
        count = db.scalar(
            select(func.count(distinct(ModelCall.job_id))).where(
                *account, ModelCall.started_at >= since
            )
        )
        if count is not None and count >= limit:
            raise AttemptError(JobError.QUOTA)

    in_flight = db.scalar(
        select(func.count(distinct(ModelCall.job_id))).where(
            *account,
            ModelCall.outcome == "running",
            ModelCall.started_at >= now - timedelta(seconds=60),
        )
    )
    if in_flight is not None and in_flight >= 2:
        raise AttemptError(JobError.QUOTA)
