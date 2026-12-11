"""The M2 flow through the MCP tools, checked against the REST API on the same data."""

from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from bitelens.audit.models import AuditEntry
from tests.mcp.conftest import ClientFactory, error_of, structured, text_of
from tests.meal_api import REST_DAY, Signed, create_equivalence, equivalence_item
from tests.setup_api import API

pytestmark = [pytest.mark.db, pytest.mark.anyio]


def lunch_items(client: TestClient, headers: dict[str, str]) -> list[dict[str, Any]]:
    """The worked example: PROT 1, CHO 2 and VEG_B 0.5 from equivalences, with no FAT."""
    protein = create_equivalence(client, headers, "Proteína sintética", {"PROT": "1"})
    cereal = create_equivalence(
        client,
        headers,
        "Cereal sintético",
        {"CHO": "1"},
        amount="1",
        unit="unit",
        scaling="discrete",
    )
    squash = create_equivalence(client, headers, "Zapallo sintético", {"VEG_B": "1"})
    return [
        equivalence_item(protein, "100"),
        equivalence_item(cereal, "2", "unit"),
        equivalence_item(squash, "50"),
    ]


async def test_log_with_unknown_oil_and_manual_resolution_matches_the_api(
    db_client: TestClient, owner: Signed, mcp_client: ClientFactory, db_session: Session
) -> None:
    items = lunch_items(db_client, owner.headers)
    async with mcp_client() as client:
        proposed = await client.call_tool(
            "propose_meal",
            {
                "date": REST_DAY,
                "slot": "lunch",
                "items": items,
                "evidence": "A plate with chicken, two rolls and squash",
            },
        )
        draft = structured(proposed)
        assert draft["origin"] == "mcp:claude-code"
        assert draft["evidence_type"] == "agent_description"
        [oil] = draft["questions"]
        assert (oil["code"], oil["blocking"], oil["answer_state"]) == (
            "OIL_UNKNOWN",
            True,
            "unanswered",
        )
        assert draft["blocks"]["FAT"] is None
        summary = text_of(proposed)
        assert summary.index("Per-block facts") < summary.index("OIL_UNKNOWN")
        assert "- FAT: unknown of target 1, unknown" in summary
        assert summary.endswith("get an explicit yes.")

        # The agent must ask before confirming: an unasked blocking question refuses the call.
        refused = error_of(
            await client.call_tool(
                "confirm_meal", {"draft_id": draft["id"], "idempotency_key": "e2e-1"}
            )
        )
        assert refused["code"] == "question_pending"
        assert refused["fields"] == {oil["id"]: "OIL_UNKNOWN"}

        unknown = structured(
            await client.call_tool(
                "answer_meal_questions",
                {
                    "draft_id": draft["id"],
                    "answers": [{"question_id": oil["id"], "state": "unknown", "text": "No sé"}],
                },
            )
        )
        assert unknown["questions"][0]["answer_state"] == "unknown"
        assert unknown["blocks"]["FAT"] is None

        resolved = structured(
            await client.call_tool(
                "answer_meal_questions",
                {
                    "draft_id": draft["id"],
                    "manual_blocks": {"FAT": "1"},
                    "resolve_question_ids": [oil["id"]],
                },
            )
        )
        assert resolved["pending_reasons"] == ["unconfirmed"]
        assert resolved["questions"][0]["resolution"]["kind"] == "manual_blocks"

        confirmed = await client.call_tool(
            "confirm_meal", {"draft_id": draft["id"], "idempotency_key": "e2e-1"}
        )
        meal = structured(confirmed)
        assert meal["origin"] == "mcp:claude-code"
        [revision] = meal["revisions"]
        assert revision["origin"] == "mcp:claude-code"
        assert revision["data_source"] == "manual_blocks"
        assert revision["verdict"]["state"] == "computing"
        facts = text_of(confirmed)
        assert facts.index("Per-block facts") < facts.index("Verdict: computing")

        again = await client.call_tool(
            "confirm_meal", {"draft_id": draft["id"], "idempotency_key": "e2e-1"}
        )
        assert structured(again) == meal

        day = structured(await client.call_tool("get_day_status", {"date": REST_DAY}))
        stored = structured(await client.call_tool("get_meal", {"meal_id": meal["id"]}))

    assert day == db_client.get(f"{API}/days/{REST_DAY}").json()
    assert stored == db_client.get(f"{API}/meals/{meal['id']}").json() == meal
    assert day["slots"][0]["origin"] == "mcp:claude-code"
    assert day["coverage"] == {"numerator": 1, "denominator": 1, "complete": True}

    with db_session.begin():
        entries = db_session.scalars(
            select(AuditEntry)
            .where(AuditEntry.user_id == owner.account.id, AuditEntry.client.is_not(None))
            .order_by(AuditEntry.route)
        ).all()
        calls = [(entry.route, entry.client, entry.outcome) for entry in entries]
        confirmations = [
            [str(ident) for ident in entry.affected_ids]
            for entry in entries
            if entry.route == "tool confirm_meal" and entry.outcome == "ok"
        ]
    assert sorted(calls) == sorted(
        [
            ("tool propose_meal", "mcp:claude-code", "ok"),
            ("tool confirm_meal", "mcp:claude-code", "question_pending"),
            ("tool answer_meal_questions", "mcp:claude-code", "ok"),
            ("tool answer_meal_questions", "mcp:claude-code", "ok"),
            ("tool confirm_meal", "mcp:claude-code", "ok"),
            ("tool confirm_meal", "mcp:claude-code", "ok"),
            ("tool get_day_status", "mcp:claude-code", "ok"),
            ("tool get_meal", "mcp:claude-code", "ok"),
        ]
    )
    assert confirmations == [[draft["id"], meal["id"]]] * 2
