"""Every tool called in process: ownership, idempotency, origin, refusals and error codes."""

from datetime import UTC, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from bitelens.audit.models import AuditEntry
from bitelens.meals.models import Meal, MealDraft, MealRevision
from tests.mcp.conftest import ClientFactory, error_of, structured, text_of
from tests.meal_api import REST_DAY, Signed, create_draft, install_plan, signed
from tests.setup_api import API

pytestmark = [pytest.mark.db, pytest.mark.anyio]

PROT = [{"kind": "blocks", "blocks": {"PROT": "1"}}]


async def propose(client_factory: ClientFactory, **arguments: Any) -> dict[str, Any]:
    async with client_factory() as client:
        result = await client.call_tool(
            "propose_meal", {"date": REST_DAY, "slot": "lunch", "items": PROT} | arguments
        )
    return structured(result)


async def test_get_plan_and_search_equivalences(
    db_client: TestClient, owner: Signed, mcp_client: ClientFactory
) -> None:
    rice = db_client.post(
        f"{API}/equivalences",
        headers=owner.headers,
        json={
            "name": "Arroz sintético",
            "preparation": "hervido",
            "reference_quantity": {
                "amount": "1",
                "unit": "household",
                "household_description": "taza de prueba",
                "household_mass_g": "150",
            },
            "scaling": "linear",
            "composite_method": "not_compound",
            "source": "user_defined",
            "blocks": {"CHO": "2"},
        },
    ).json()["current_version"]
    async with mcp_client() as client:
        plan_result = await client.call_tool("get_plan", {"date": REST_DAY})
        found = structured(
            await client.call_tool("search_equivalences", {"query": "arroz", "block": "CHO"})
        )
        none = await client.call_tool("search_equivalences", {"query": "arroz", "block": "PROT"})

    plan = structured(plan_result)
    assert plan["variant"] == "rest"
    [lunch] = plan["slots"]
    assert lunch["key"] == "lunch"
    assert lunch["targets"]["PROT"] == {"min": "1", "max": "1", "weight": "1"}
    assert lunch["targets"]["FRUIT"] is None
    assert "- lunch (Almuerzo de prueba, 13:00, required): PROT 1" in text_of(plan_result)

    [match] = found["results"]
    assert match["equivalence_version_id"] == rice["id"]
    assert match["accepted_units"] == ["household", "g"]
    assert match["blocks"]["CHO"] == "2"
    assert structured(none)["results"] == []
    assert "No equivalences match" in text_of(none)


async def test_propose_without_evidence_and_preview_mode(
    owner: Signed, mcp_client: ClientFactory
) -> None:
    draft = await propose(mcp_client)
    assert draft["evidence_type"] == "free_text"
    assert draft["label"] == "draft"
    preview = await propose(mcp_client, mode="before_eating")
    assert preview["label"] == "preview"
    async with mcp_client() as client:
        refused = error_of(
            await client.call_tool(
                "confirm_meal", {"draft_id": preview["id"], "idempotency_key": "preview"}
            )
        )
    assert refused["code"] == "draft_is_preview"


async def test_simulate_saves_nothing(
    db_client: TestClient, owner: Signed, mcp_client: ClientFactory, db_session: Session
) -> None:
    before = db_client.get(f"{API}/days/{REST_DAY}").json()
    async with mcp_client() as client:
        result = await client.call_tool(
            "simulate_meal",
            {
                "date": REST_DAY,
                "slot": "lunch",
                "items": [{"kind": "blocks", "blocks": {"PROT": "2"}}],
            },
        )
    simulation = structured(result)
    assert simulation["label"] == "preview"
    assert simulation["pending_reasons"][0] == "preview"
    assert "- PROT: 2 of target 1, above by 1" in text_of(result)
    assert db_client.get(f"{API}/days/{REST_DAY}").json() == before
    with db_session.begin():
        for model in (Meal, MealDraft, MealRevision):
            assert db_session.scalar(select(func.count()).select_from(model)) == 0


async def test_skip_is_idempotent_records_origin_and_counts_for_coverage(
    owner: Signed, mcp_client: ClientFactory
) -> None:
    async with mcp_client(name="Codex CLI") as client:
        arguments = {"date": REST_DAY, "slot": "lunch", "idempotency_key": "skip-1"}
        first = await client.call_tool("skip_meal", arguments)
        again = await client.call_tool("skip_meal", arguments)
        reused = error_of(await client.call_tool("skip_meal", arguments | {"date": "2026-10-07"}))
        day = structured(await client.call_tool("get_day_status", {"date": REST_DAY}))

    skipped = structured(first)
    assert structured(again) == skipped
    assert skipped["status"] == "skipped"
    assert skipped["origin"] == "mcp:codex-cli"
    assert "counts toward coverage, not adherence" in text_of(first)
    assert reused["code"] == "idempotency_key_reused"
    assert day["slots"][0]["state"] == "skipped"
    assert day["slots"][0]["origin"] == "mcp:codex-cli"
    assert day["coverage"]["complete"] is True


async def test_confirmation_idempotency_and_taken_slots(
    owner: Signed, mcp_client: ClientFactory
) -> None:
    first = await propose(mcp_client)
    second = await propose(mcp_client)
    async with mcp_client() as client:
        meal = structured(
            await client.call_tool(
                "confirm_meal", {"draft_id": first["id"], "idempotency_key": "c-1"}
            )
        )
        taken = error_of(
            await client.call_tool(
                "confirm_meal", {"draft_id": second["id"], "idempotency_key": "c-2"}
            )
        )
        confirmed = error_of(
            await client.call_tool(
                "confirm_meal", {"draft_id": first["id"], "idempotency_key": "c-3"}
            )
        )
        reused = error_of(
            await client.call_tool(
                "confirm_meal", {"draft_id": second["id"], "idempotency_key": "c-1"}
            )
        )
    assert meal["revisions"][0]["verdict"]["state"] == "computing"
    assert taken["code"] == "slot_taken"
    assert confirmed["code"] == "draft_already_confirmed"
    assert reused["code"] == "idempotency_key_reused"
    assert "get_day_status" in taken["hint"]


async def test_unknown_answers_keep_the_verdict_pending(
    owner: Signed, mcp_client: ClientFactory
) -> None:
    draft = await propose(mcp_client, items=[{"kind": "text", "text": "comida sin equivalencia"}])
    questions = draft["questions"]
    assert {question["code"] for question in questions} == {"EQUIVALENCE_MISSING", "OIL_UNKNOWN"}
    async with mcp_client() as client:
        await client.call_tool(
            "answer_meal_questions",
            {
                "draft_id": draft["id"],
                "answers": [
                    {"question_id": question["id"], "state": "unknown"} for question in questions
                ],
            },
        )
        result = await client.call_tool(
            "confirm_meal", {"draft_id": draft["id"], "idempotency_key": "unknown-1"}
        )
    verdict = structured(result)["revisions"][0]["verdict"]
    assert verdict["state"] == "pending"
    assert verdict["reasons"] == ["missing_blocks", "unresolved_questions"]
    assert text_of(result).endswith("Verdict: pending (missing_blocks, unresolved_questions)")


async def test_records_belong_to_the_bound_account(
    db_client: TestClient, owner: Signed, mcp_client: ClientFactory, db_session: Session
) -> None:
    draft = await propose(mcp_client)
    async with mcp_client() as client:
        meal = structured(
            await client.call_tool(
                "confirm_meal", {"draft_id": draft["id"], "idempotency_key": "own-1"}
            )
        )
    other = signed(db_client, "mcp-other")
    install_plan(db_session, other.account)
    async with mcp_client("mcp-other") as client:
        missing_meal = error_of(await client.call_tool("get_meal", {"meal_id": meal["id"]}))
        missing_draft = error_of(
            await client.call_tool(
                "answer_meal_questions", {"draft_id": draft["id"], "answers": []}
            )
        )
        replay = error_of(
            await client.call_tool(
                "confirm_meal", {"draft_id": draft["id"], "idempotency_key": "own-1"}
            )
        )
        day = structured(await client.call_tool("get_day_status", {"date": REST_DAY}))
    assert missing_meal["code"] == "meal_not_found"
    assert missing_draft["code"] == "draft_not_found"
    assert replay["code"] == "draft_not_found"
    assert day["slots"][0]["state"] == "without_information"

    with db_session.begin():
        refusals = db_session.execute(
            select(AuditEntry.route, AuditEntry.outcome, AuditEntry.affected_ids).where(
                AuditEntry.user_id == other.account.id, AuditEntry.outcome != "ok"
            )
        ).all()
    assert sorted((route, outcome) for route, outcome, _ in refusals) == [
        ("tool answer_meal_questions", "draft_not_found"),
        ("tool confirm_meal", "draft_not_found"),
        ("tool get_meal", "meal_not_found"),
    ]
    assert {str(ids[0]) for _, _, ids in refusals} == {draft["id"], meal["id"]}


async def test_agents_cannot_touch_edits_or_pwa_drafts(
    db_client: TestClient, owner: Signed, mcp_client: ClientFactory
) -> None:
    pwa_draft = create_draft(db_client, owner.headers, PROT)
    confirmed = db_client.post(
        f"{API}/meal-drafts/{pwa_draft['id']}/confirm",
        headers=owner.headers | {"Idempotency-Key": "pwa-1"},
    ).json()
    edit = db_client.post(
        f"{API}/meals/{confirmed['id']}/edits", headers=owner.headers, json={"base_revision": 1}
    ).json()
    other_pwa_draft = create_draft(db_client, owner.headers, PROT, date="2026-10-07")
    async with mcp_client() as client:
        results = [
            error_of(
                await client.call_tool(
                    "confirm_meal", {"draft_id": draft_id, "idempotency_key": f"d09-{draft_id}"}
                )
            )
            for draft_id in (edit["id"], other_pwa_draft["id"])
        ]
        answered = error_of(
            await client.call_tool("answer_meal_questions", {"draft_id": edit["id"]})
        )
    assert [error["code"] for error in [*results, answered]] == ["draft_not_allowed"] * 3
    assert [error["fields"] for error in results] == [{"draft": "edit"}, {"draft": "pwa"}]
    meal = db_client.get(f"{API}/meals/{confirmed['id']}").json()
    assert meal["current_revision"] == 1


async def test_errors_carry_a_code_and_a_hint(
    owner: Signed, mcp_client: ClientFactory, db_session: Session
) -> None:
    expiring = await propose(mcp_client, date="2026-10-07")
    with db_session.begin():
        db_session.execute(
            update(MealDraft)
            .where(MealDraft.id == expiring["id"])
            .values(expires_at=datetime.now(UTC) - timedelta(seconds=1))
        )
    tomorrow = datetime.now(ZoneInfo(owner.account.profile.timezone)).date() + timedelta(days=1)
    future = await propose(mcp_client, date=tomorrow.isoformat())
    async with mcp_client() as client:
        expired = error_of(
            await client.call_tool(
                "confirm_meal", {"draft_id": expiring["id"], "idempotency_key": "x-1"}
            )
        )
        future_date = error_of(
            await client.call_tool(
                "confirm_meal", {"draft_id": future["id"], "idempotency_key": "x-2"}
            )
        )
        wrong_slot = error_of(
            await client.call_tool(
                "propose_meal", {"date": REST_DAY, "slot": "dinner", "items": PROT}
            )
        )
        no_plan = error_of(await client.call_tool("get_plan", {"date": "2026-01-01"}))
        unknown_question = error_of(
            await client.call_tool(
                "answer_meal_questions",
                {
                    "draft_id": future["id"],
                    "answers": [{"question_id": expiring["id"], "state": "unknown"}],
                },
            )
        )
        float_amount = await client.call_tool(
            "propose_meal",
            {"slot": "lunch", "items": [{"kind": "blocks", "blocks": {"PROT": 1.5}}]},
        )
    assert expired["code"] == "draft_expired"
    assert "propose_meal again" in expired["hint"]
    assert future_date["code"] == "future_date"
    assert wrong_slot["code"] == "slot_not_in_plan"
    assert wrong_slot["fields"] == {"slot": "not_in_plan"}
    assert no_plan["code"] == "no_plan"
    assert unknown_question["code"] == "question_not_found"
    # Arguments that fail the input schema are rejected by the SDK before the tool runs.
    assert float_amount.is_error
    assert "decimal string" in text_of(float_amount)


async def test_an_unknown_account_is_reported(mcp_client: ClientFactory) -> None:
    async with mcp_client("nobody") as client:
        error = error_of(await client.call_tool("get_day_status", {}))
    assert error["code"] == "account_unavailable"
