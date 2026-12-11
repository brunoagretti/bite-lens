"""Per-call unit of work: account resolution, the use case, the audit entry and the result."""

import re
from collections.abc import Callable, Iterable, Sequence
from contextlib import AbstractContextManager
from dataclasses import dataclass, field
from typing import Any
from uuid import UUID

from mcp_types import CallToolResult, TextContent
from pydantic import BaseModel, ValidationError
from sqlalchemy import Connection
from sqlalchemy.orm import Session

from bitelens.accounts.schemas import AccountView
from bitelens.accounts.service import dev_account
from bitelens.audit.service import record_call
from bitelens.errors import DomainError
from bitelens.mcp.errors import ToolCallError, ToolErrorCode, from_domain, from_validation

type Connector = Callable[[], AbstractContextManager[Connection]]
"""Opens a connection inside a transaction that commits when the block exits cleanly."""

UNKNOWN_CLIENT = "unknown"
OK = "ok"


def client_origin(name: str | None) -> str:
    """`mcp:<client>` from the name the client reported, reduced to the stored origin pattern.

    The name is self-reported. It attributes a record and never grants access.
    """
    slug = re.sub(r"[^a-z0-9._-]+", "-", (name or "").strip().lower())
    slug = re.sub(r"^[^a-z0-9]+", "", slug)[:63].rstrip("-._")
    return f"mcp:{slug or UNKNOWN_CLIENT}"


@dataclass(frozen=True, slots=True)
class Reply:
    """A successful tool result: the structured view, its short text form and affected IDs."""

    view: BaseModel
    text: str
    affected: Sequence[UUID] = field(default_factory=tuple)


type Work = Callable[[Session, AccountView, str], Reply]
type Read[T] = Callable[[Session, AccountView], T]


def error_result(failure: ToolCallError) -> CallToolResult:
    view = failure.view()
    lines = [f"Error {view.code}: {view.message}", view.hint]
    lines.extend(f"- {name}: {value}" for name, value in view.fields.items())
    return CallToolResult(
        content=[TextContent(type="text", text="\n".join(lines))],
        structured_content={"error": view.model_dump(mode="json")},
        is_error=True,
    )


def ok_result(reply: Reply) -> CallToolResult:
    structured: dict[str, Any] = reply.view.model_dump(mode="json")
    return CallToolResult(
        content=[TextContent(type="text", text=reply.text)], structured_content=structured
    )


@dataclass(frozen=True, slots=True)
class Runtime:
    """The account and database the server acts on. Stdio binds one development account."""

    account_handle: str
    connect: Connector

    def check_account(self) -> None:
        with self.connect() as connection, Session(connection) as db:
            dev_account(db, self.account_handle)

    def call(
        self, tool: str, origin: str, work: Work, *, requested: Iterable[UUID] = ()
    ) -> CallToolResult:
        """Run one tool call and record exactly one audit entry for it.

        The use case keeps its own transaction, which becomes a savepoint inside the call's
        transaction. A failed use case rolls back to its savepoint, and the audit entry of the
        failure still commits. A successful write commits together with its audit entry.
        """
        requested = tuple(requested)
        with (
            self.connect() as connection,
            Session(connection, join_transaction_mode="create_savepoint") as db,
        ):
            try:
                account = dev_account(db, self.account_handle)
            except DomainError as exc:
                return error_result(ToolCallError(ToolErrorCode.ACCOUNT_UNAVAILABLE, str(exc)))
            try:
                reply = work(db, account, origin)
            except (DomainError, ToolCallError, ValidationError) as exc:
                failure = (
                    from_domain(exc)
                    if isinstance(exc, DomainError)
                    else from_validation(exc)
                    if isinstance(exc, ValidationError)
                    else exc
                )
                self._audit(db, account, tool, origin, failure.code, requested)
                return error_result(failure)
            self._audit(db, account, tool, origin, OK, (*requested, *reply.affected))
            return ok_result(reply)

    def read[T](self, read: Read[T]) -> T:
        """A resource read: same account and scoping, no audit entry."""
        with (
            self.connect() as connection,
            Session(connection, join_transaction_mode="create_savepoint") as db,
        ):
            return read(db, dev_account(db, self.account_handle))

    @staticmethod
    def _audit(
        db: Session,
        account: AccountView,
        tool: str,
        origin: str,
        outcome: str,
        affected: Iterable[UUID],
    ) -> None:
        with db.begin():
            record_call(
                db,
                account.id,
                f"tool {tool}",
                client=origin,
                outcome=outcome,
                affected_ids=affected,
            )
