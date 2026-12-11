"""Enqueue verdict work in the transaction that makes the facts available."""

from uuid import UUID

from sqlalchemy.orm import Session

from bitelens.jobs.models import Job


def request_verdict(db: Session, user_id: UUID, revision_id: UUID) -> None:
    db.add(Job(user_id=user_id, kind="verdict", revision_id=revision_id))
