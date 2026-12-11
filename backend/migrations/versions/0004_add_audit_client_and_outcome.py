"""add audit client and outcome

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-11 12:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0004"
down_revision: str | Sequence[str] | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("audit_log", sa.Column("client", sa.String(length=70), nullable=True))
    op.add_column(
        "audit_log",
        sa.Column("outcome", sa.String(length=40), server_default="ok", nullable=False),
    )


def downgrade() -> None:
    op.drop_column("audit_log", "outcome")
    op.drop_column("audit_log", "client")
