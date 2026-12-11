from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from bitelens.accounts.models import BrowserSession, User
from bitelens.accounts.service import token_hash
from bitelens.api.dependencies import LOCAL_SESSION_COOKIE, SESSION_COOKIE
from bitelens.audit.models import AuditEntry
from tests.setup_api import API, ORIGIN, assert_error, csrf_headers, sign_in


def test_production_omits_development_login(client: TestClient) -> None:
    assert "/auth/dev-login" not in client.get("/openapi.json").json()["paths"]
    assert_error(client.get("/auth/csrf"), 404, "not_found")
    assert_error(client.post("/auth/dev-login"), 404, "not_found")
    assert_error(client.get("/auth/session"), 401, "unauthenticated")


@pytest.mark.db
def test_secure_session_logout_and_audit(db_client: TestClient, db_session: Session) -> None:
    first = sign_in(db_client, "setup-account")
    cookie = first.headers.get_list("set-cookie")[0]
    assert cookie.startswith(f"{SESSION_COOKIE}=")
    assert all(flag in cookie for flag in ("Secure", "HttpOnly", "Path=/", "SameSite=lax"))
    expected = first.json()
    assert db_client.get("/auth/session").json() == expected
    assert db_client.get("/auth/session").headers["cache-control"] == "no-store"
    assert expected["user"]["profile"] == {
        "locale": "es-AR",
        "timezone": "America/Argentina/Buenos_Aires",
        "units": "metric",
    }
    raw = db_client.cookies[SESSION_COOKIE]
    assert raw != expected["csrf_token"]
    with db_session.begin():
        session = db_session.scalars(select(BrowserSession)).one()
        assert session.token_hash == token_hash(raw)
        assert session.expires_at > datetime.now(UTC)
        session_id = session.id

    response = db_client.post("/auth/logout", headers=csrf_headers(expected["csrf_token"]))
    assert response.status_code == 204
    assert response.content == b""
    assert "Max-Age=0" in response.headers["set-cookie"]
    db_client.cookies.set(SESSION_COOKIE, raw)
    assert_error(db_client.get("/auth/session"), 401, "unauthenticated")
    with db_session.begin():
        assert db_session.scalars(select(BrowserSession)).one().revoked_at is not None
        entries = {entry.route: entry for entry in db_session.scalars(select(AuditEntry))}
        uid = UUID(expected["user"]["id"])
        assert set(entries) == {"POST /auth/dev-login", "POST /auth/logout"}
        assert all(entry.user_id == uid for entry in entries.values())
        assert entries["POST /auth/dev-login"].affected_ids == [uid, session_id]
        assert entries["POST /auth/logout"].affected_ids == [session_id]


@pytest.mark.db
def test_csrf_and_origin_required_for_login_and_mutations(db_client: TestClient) -> None:
    login_body = {"handle": "csrf-account"}
    csrf = db_client.get("/auth/csrf").json()["csrf_token"]
    assert_error(
        db_client.post("/auth/dev-login", headers={"Origin": ORIGIN}, json=login_body),
        403,
        "csrf_rejected",
    )
    assert_error(
        db_client.post(
            "/auth/dev-login", headers=csrf_headers(csrf, "https://other.test"), json=login_body
        ),
        403,
        "csrf_rejected",
    )
    assert_error(
        db_client.post("/auth/dev-login", headers=csrf_headers("wrong"), json=login_body),
        403,
        "csrf_rejected",
    )
    response = db_client.post("/auth/dev-login", headers=csrf_headers(csrf), json=login_body)
    assert response.status_code == 200, response.text
    session_csrf = response.json()["csrf_token"]
    assert_error(
        db_client.put(f"{API}/profile", headers={"Origin": ORIGIN}, json={}), 403, "csrf_rejected"
    )
    assert_error(
        db_client.put(f"{API}/profile", headers={"X-CSRF-Token": session_csrf}, json={}),
        403,
        "csrf_rejected",
    )
    assert_error(
        db_client.put(f"{API}/profile", headers=csrf_headers(csrf), json={}), 403, "csrf_rejected"
    )
    assert db_client.put(f"{API}/profile", headers=csrf_headers(session_csrf), json={}).is_success


@pytest.mark.db
def test_signing_in_again_rotates_and_revokes_previous_session(db_client: TestClient) -> None:
    first = sign_in(db_client, "repeat-account").json()
    old = db_client.cookies[SESSION_COOKIE]
    second = sign_in(db_client, "repeat-account").json()
    assert second["user"] == first["user"]
    assert second["csrf_token"] != first["csrf_token"]
    assert db_client.cookies[SESSION_COOKIE] != old
    db_client.cookies.set(SESSION_COOKIE, old, domain="bitelens.test", path="/")
    assert_error(db_client.get("/auth/session"), 401, "unauthenticated")


@pytest.mark.db
def test_expired_disallowed_and_production_dev_sessions(
    db_client: TestClient,
    db_session: Session,
    make_db_client: Callable[..., TestClient],
) -> None:
    sign_in(db_client, "expire-account")
    raw = db_client.cookies[SESSION_COOKIE]
    with make_db_client(environment="production") as production_client:
        production_client.cookies.set(SESSION_COOKIE, raw)
        assert_error(production_client.get("/auth/session"), 401, "unauthenticated")

    with db_session.begin():
        db_session.execute(
            update(BrowserSession).values(expires_at=datetime.now(UTC) - timedelta(1))
        )
    assert_error(db_client.get("/auth/session"), 401, "unauthenticated")

    sign_in(db_client, "expire-account")
    with db_session.begin():
        db_session.execute(update(User).values(allowed=False))
    assert_error(db_client.get("/auth/session"), 401, "unauthenticated")


@pytest.mark.db
def test_loopback_http_fallback(make_db_client: Callable[..., TestClient]) -> None:
    local = "http://localhost:8000"
    with make_db_client(base_url=local, environment="development") as client:
        response = sign_in(client, "local-http", local)
        cookie = response.headers.get_list("set-cookie")[0]
        assert cookie.startswith(f"{LOCAL_SESSION_COOKIE}=")
        assert "Secure" not in cookie
        assert "HttpOnly" in cookie
        assert client.get("/auth/session").json() == response.json()


@pytest.mark.db
def test_profile_updates_and_invalid_timezone_error(db_client: TestClient) -> None:
    headers = csrf_headers(sign_in(db_client, "profile-account").json()["csrf_token"])
    data = {"locale": "es-AR", "timezone": "America/Argentina/Cordoba", "units": "imperial"}
    invalid = db_client.put(f"{API}/profile", headers=headers, json=data | {"timezone": "BAD"})
    assert_error(invalid, 422, "validation_error")
    assert "body.timezone" in invalid.json()["fields"]
    assert db_client.put(f"{API}/profile", headers=headers, json=data).json() == data
    assert db_client.get(f"{API}/profile").json() == data
    assert db_client.get("/auth/session").json()["user"]["profile"] == data
