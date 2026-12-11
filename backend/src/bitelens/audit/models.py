"""Metadata-only records of successful writes and MCP tool calls."""

from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import DateTime, ForeignKey, String, Uuid, func
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import Mapped, mapped_column

from bitelens.db import Base


class AuditEntry(Base):
    __tablename__ = "audit_log"

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    route: Mapped[str] = mapped_column(String(200))
    """HTTP method and route template, or `tool <name>` for an MCP tool call."""
    client: Mapped[str | None] = mapped_column(String(70))
    """The caller's origin for MCP tool calls, such as `mcp:claude-code`. `NULL` for REST writes."""
    outcome: Mapped[str] = mapped_column(String(40), server_default="ok")
    """`ok`, or the error code a failed MCP tool call returned."""
    occurred_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    affected_ids: Mapped[list[UUID]] = mapped_column(ARRAY(Uuid))
