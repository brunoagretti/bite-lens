"""Requesting an AI verdict for a confirmed revision."""

from uuid import UUID

from sqlalchemy.orm import Session


def request_verdict(db: Session, user_id: UUID, revision_id: UUID) -> None:
    """Called in the confirming transaction when a revision may be judged.

    The judge worker does not exist yet, so the verdict stays `computing`. The worker step
    replaces this body with an insert into the jobs table in the same transaction, so a
    rolled-back confirmation never leaves a job behind (D23).
    """
