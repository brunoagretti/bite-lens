import os
import subprocess
import sys

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Connection, Engine

from bitelens.seed import DEMO_HANDLE, seed_demo
from tests.setup_api import API, sign_in

pytestmark = pytest.mark.db


def test_seed_loads_models_in_a_standalone_process(migrated_engine: Engine) -> None:
    result = subprocess.run(
        [
            sys.executable,
            "-c",
            "from bitelens.db import get_engine\n"
            "from bitelens.seed import seed_demo\n"
            "with get_engine().connect() as connection:\n"
            "    connection.begin()\n"
            "    assert seed_demo(connection)\n",
        ],
        env={
            **os.environ,
            "BITELENS_DATABASE_URL": migrated_engine.url.render_as_string(hide_password=False),
        },
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    assert result.returncode == 0, result.stderr


def test_seed_loads_fixture_once(db_connection: Connection, db_client: TestClient) -> None:
    assert seed_demo(db_connection)
    assert not seed_demo(db_connection)
    sign_in(db_client, DEMO_HANDLE)
    plan = db_client.get(f"{API}/plans/active?date=2026-10-05")
    assert plan.status_code == 200, plan.text
    assert plan.json()["meal_slots"][0]["key"] == "lunch"
    assert plan.json()["variants"]["training"]["targets_by_slot"]["lunch"]["CHO"]["min"] == "2"
    assert db_client.get(f"{API}/training-calendar").json() == {
        "training_weekdays": ["monday", "wednesday", "friday"],
    }
    assert len(db_client.get(f"{API}/equivalences").json()) == 3
