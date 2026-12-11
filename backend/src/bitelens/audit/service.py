from collections.abc import Iterable
from uuid import UUID

from sqlalchemy.orm import Session

from bitelens.audit.models import AuditEntry


def record_write(db: Session, user_id: UUID, route: str | None, *affected_ids: UUID) -> None:
    """Join the caller's transaction so rolled-back writes have no audit entry."""
    if route is not None:
        db.add(AuditEntry(user_id=user_id, route=route, affected_ids=list(affected_ids)))


def record_call(
    db: Session,
    user_id: UUID,
    route: str,
    *,
    client: str,
    outcome: str,
    affected_ids: Iterable[UUID],
) -> None:
    """One entry per MCP tool call, successful or not. Stores no arguments or results."""
    db.add(
        AuditEntry(
            user_id=user_id,
            route=route,
            client=client,
            outcome=outcome,
            affected_ids=list(dict.fromkeys(affected_ids)),
        )
    )
