"""The week and suggestion tools in process: same views as the API, text, audit and errors."""

from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from bitelens.audit.models import AuditEntry
from bitelens.meals.service import local_today
from bitelens.summaries.week import monday_of
from tests.fixtures import load_example
from tests.mcp.conftest import ClientFactory, error_of, structured, text_of
from tests.meal_api import REST_DAY, Signed, create_equivalence, log_records
from tests.setup_api import API

pytestmark = [pytest.mark.db, pytest.mark.anyio]


async def test_week_summary_matches_the_api(
    db_client: TestClient, owner: Signed, mcp_client: ClientFactory, db_session: Session
) -> None:
    case: dict[str, Any] = load_example("synthetic-week.json")
    log_records(db_client, owner.headers, case["records"])
    async with mcp_client() as client:
        result = await client.call_tool("get_week_summary", {"start_date": case["start_date"]})
        current = structured(await client.call_tool("get_week_summary", {}))
        refused = error_of(await client.call_tool("get_week_summary", {"start_date": REST_DAY}))

    week = structured(result)
    assert week == db_client.get(f"{API}/weeks/{case['start_date']}").json()
    summary = text_of(result)
    assert "Coverage 6 of 7 slots through 2026-10-11" in summary
    assert "- FAT below target in 3 of 4 evaluable lunch meals: 2026-10-05, 2026-10-06, " in summary
    assert "- VEG_B: 2 evaluable meals (below 2, within 0, above 0), unknown in 3" in summary
    assert "Verdicts: pending 3, computing 2." in summary
    # Coverage comes before tendencies, and tendencies before patterns.
    assert summary.index("Coverage") < summary.index("Per-block") < summary.index("Patterns")

    assert current["start_date"] == monday_of(local_today(owner.account)).isoformat()
    assert refused["code"] == "invalid_arguments"
    assert refused["fields"] == {"start_date": "not_monday"}

    with db_session.begin():
        entries = list(
            db_session.execute(
                select(AuditEntry.route, AuditEntry.outcome, AuditEntry.affected_ids)
                .where(AuditEntry.user_id == owner.account.id, AuditEntry.client.is_not(None))
                .order_by(AuditEntry.occurred_at, AuditEntry.id)
            )
        )
    routes = [(route, outcome) for route, outcome, _ in entries]
    assert routes.count(("tool get_week_summary", "ok")) == 2
    assert ("tool get_week_summary", "invalid_arguments") in routes
    meal_ids = {slot["meal_id"] for day in week["days"] for slot in day["slots"]} - {None}
    affected = {str(ident) for _, _, ids in entries for ident in ids or []}
    assert meal_ids <= affected


async def test_suggest_next_meal_matches_the_api(
    db_client: TestClient, owner: Signed, mcp_client: ClientFactory
) -> None:
    protein = create_equivalence(db_client, owner.headers, "Proteína sintética", {"PROT": "1"})
    create_equivalence(db_client, owner.headers, "Cereal sintético", {"CHO": "1"})
    create_equivalence(db_client, owner.headers, "Zapallo sintético", {"VEG_B": "1"})
    create_equivalence(db_client, owner.headers, "Aceite sintético", {"FAT": "1"}, amount="5")
    async with mcp_client() as client:
        result = await client.call_tool("suggest_next_meal", {"date": REST_DAY})
        view = structured(result)
        [option, *_] = view["options"]
        items = [entry["item"] for entry in option["items"]]
        simulated = structured(
            await client.call_tool(
                "simulate_meal", {"date": REST_DAY, "slot": "lunch", "items": items}
            )
        )
        excluded = structured(
            await client.call_tool(
                "suggest_next_meal",
                {
                    "date": REST_DAY,
                    "slot": "lunch",
                    "exclude_equivalence_ids": [protein["equivalence_id"]],
                },
            )
        )
        rest = db_client.get(f"{API}/next-meal-suggestions", params={"date": REST_DAY}).json()
        skipped = await client.call_tool(
            "skip_meal", {"date": REST_DAY, "slot": "lunch", "idempotency_key": "skip"}
        )
        assert not skipped.is_error
        taken = error_of(
            await client.call_tool("suggest_next_meal", {"date": REST_DAY, "slot": "lunch"})
        )
        none_open = error_of(await client.call_tool("suggest_next_meal", {"date": REST_DAY}))

    assert view == rest
    assert option["gaps"] == []
    text = text_of(result)
    assert text.index("Slot targets") < text.index("Option 1")
    assert "assumes no oil added beyond its items" in text
    assert "allergens not reviewed" in text
    # Without the declared oil, the chat's simulation asks about it: the plate is the same.
    assert [q["code"] for q in simulated["questions"]] == ["OIL_UNKNOWN"]
    same = [row for row in simulated["comparison"] if row["block"] != "FAT"]
    assert same == [row for row in option["comparison"] if row["block"] != "FAT"]

    assert excluded["uncovered_blocks"] == ["PROT"]
    assert all(gap["block"] == "PROT" for o in excluded["options"] for gap in o["gaps"])
    assert taken["code"] == "slot_taken"
    assert none_open["code"] == "no_open_slot"
    assert "Pass a slot or another date" in none_open["hint"]
