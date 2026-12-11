from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from hmac import digest
from secrets import token_urlsafe
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from bitelens.accounts.models import BrowserSession, User
from bitelens.accounts.schemas import AccountView, ProfileInput, ProfileView
from bitelens.audit.service import record_write
from bitelens.errors import DomainError, ErrorCode

DEV_SUBJECT_PREFIX = "dev:"


@dataclass(frozen=True, slots=True)
class BrowserIdentity:
    user: AccountView
    session_id: UUID
    csrf_token: str


def token_hash(token: str) -> str:
    return sha256(token.encode()).hexdigest()


def csrf_for(token: str, purpose: str) -> str:
    return digest(token.encode(), f"bitelens/csrf/{purpose}/v1".encode(), "sha256").hex()


def account_view(user: User) -> AccountView:
    return AccountView(id=user.id, profile=ProfileView.model_validate(user))


def ensure_dev_user(db: Session, handle: str) -> User:
    """Get or insert a local identity inside the caller's transaction."""
    subject = f"{DEV_SUBJECT_PREFIX}{handle}"
    db.execute(
        insert(User).values(subject=subject).on_conflict_do_nothing(index_elements=["subject"])
    )
    user = db.scalars(select(User).where(User.subject == subject)).one()
    if not user.allowed:
        raise DomainError(ErrorCode.UNAUTHENTICATED, "This account is not allowed")
    return user


def dev_account(db: Session, handle: str) -> AccountView:
    """An existing, allowed local identity. Unlike sign-in, it never creates the account."""
    with db.begin():
        user = db.scalar(
            select(User).where(
                User.subject == f"{DEV_SUBJECT_PREFIX}{handle}", User.allowed.is_(True)
            )
        )
        if user is None:
            raise DomainError(
                ErrorCode.UNAUTHENTICATED, "The configured development account does not exist"
            )
        return account_view(user)


def dev_login(
    db: Session, handle: str, ttl: int, *, previous_token: str | None, route: str
) -> tuple[str, BrowserIdentity]:
    with db.begin():
        user = ensure_dev_user(db, handle)
        now = datetime.now(UTC)
        if previous_token:
            previous = db.scalar(
                select(BrowserSession)
                .where(
                    BrowserSession.token_hash == token_hash(previous_token),
                    BrowserSession.revoked_at.is_(None),
                )
                .with_for_update()
            )
            if previous:
                previous.revoked_at = now
                record_write(db, previous.user_id, route, previous.id)
        token = token_urlsafe(32)
        session = BrowserSession(
            user_id=user.id, token_hash=token_hash(token), expires_at=now + timedelta(seconds=ttl)
        )
        db.add(session)
        db.flush()
        record_write(db, user.id, route, user.id, session.id)
        return token, BrowserIdentity(account_view(user), session.id, csrf_for(token, "session"))


def get_session(db: Session, token: str, *, allow_dev: bool) -> BrowserIdentity:
    with db.begin():
        stmt = (
            select(BrowserSession, User)
            .join(User, User.id == BrowserSession.user_id)
            .where(
                BrowserSession.token_hash == token_hash(token),
                BrowserSession.revoked_at.is_(None),
                BrowserSession.expires_at > datetime.now(UTC),
                User.allowed.is_(True),
            )
        )
        if not allow_dev:
            stmt = stmt.where(~User.subject.startswith(DEV_SUBJECT_PREFIX))
        row = db.execute(stmt).one_or_none()
        if row is None:
            raise DomainError(ErrorCode.UNAUTHENTICATED, "Sign in to continue")
        session, user = row
        return BrowserIdentity(account_view(user), session.id, csrf_for(token, "session"))


def logout(db: Session, identity: BrowserIdentity, *, route: str) -> None:
    with db.begin():
        session = db.scalar(
            select(BrowserSession)
            .where(
                BrowserSession.user_id == identity.user.id,
                BrowserSession.id == identity.session_id,
            )
            .with_for_update()
        )
        if session and session.revoked_at is None:
            session.revoked_at = datetime.now(UTC)
            record_write(db, identity.user.id, route, session.id)


def update_profile(
    db: Session, account: AccountView, command: ProfileInput, *, route: str | None = None
) -> ProfileView:
    with db.begin():
        user = db.scalars(select(User).where(User.id == account.id).with_for_update()).one()
        user.locale = command.locale
        user.timezone = command.timezone
        user.units = command.units
        record_write(db, account.id, route, user.id)
        return ProfileView.model_validate(user)
