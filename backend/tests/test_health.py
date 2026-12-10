from fastapi.testclient import TestClient

from bitelens.api.app import create_app
from bitelens.db import create_db_engine, get_engine


def test_live_needs_no_database(client: TestClient) -> None:
    response = client.get("/health/live")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_ready_reports_unavailable_when_database_is_unreachable() -> None:
    unreachable = create_db_engine("postgresql+psycopg://nobody:secret@127.0.0.1:1/none")
    app = create_app()
    app.dependency_overrides[get_engine] = lambda: unreachable

    with TestClient(app) as client:
        response = client.get("/health/ready")

    assert response.status_code == 503
    assert response.json() == {"status": "unavailable"}
