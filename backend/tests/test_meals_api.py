from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from bitelens.engine.blocks import Block
from bitelens.engine.difference import BlockResult, BlockState, Target
from bitelens.meals.models import Answer, Meal, MealDraft, MealItem, MealRevision
from bitelens.verdict.baseline import baseline_score
from tests.meal_api import (
    REST_DAY,
    Signed,
    comparison,
    confirm,
    create_draft,
    create_equivalence,
    equivalence_item,
    install_plan,
    signed,
)
from tests.setup_api import API, assert_error

pytestmark = pytest.mark.db


@pytest.fixture
def owner(db_client: TestClient, db_session: Session) -> Signed:
    user = signed(db_client, "meal-owner")
    install_plan(db_session, user.account)
    return user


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


def results(view: dict[str, Any]) -> tuple[BlockResult, ...]:
    def target(raw: dict[str, str] | None) -> Target | None:
        if raw is None:
            return None
        return Target(Decimal(raw["min"]), Decimal(raw["max"]), Decimal(raw["weight"]))

    def amount(raw: str | None) -> Decimal | None:
        return None if raw is None else Decimal(raw)

    return tuple(
        BlockResult(
            Block(row["block"]),
            target(row["target"]),
            amount(row["observed"]),
            BlockState(row["state"]),
            amount(row["deficit"]),
            amount(row["excess"]),
        )
        for row in view["comparison"]
    )


def test_worked_example_oil_unknown_then_manual_resolution(
    db_client: TestClient, owner: Signed, db_session: Session
) -> None:
    headers = owner.headers
    draft = create_draft(db_client, headers, lunch_items(db_client, headers))
    assert draft["label"] == "draft"
    assert draft["variant"] == "rest"
    [oil] = draft["questions"]
    assert oil | {"id": None} == {
        "id": None,
        "key": "OIL_UNKNOWN",
        "code": "OIL_UNKNOWN",
        "item_position": None,
        "affected_blocks": ["FAT"],
        "blocking": True,
        "answer_state": "unanswered",
        "answer_text": None,
        "resolution": None,
    }
    assert draft["blocks"]["FAT"] is None
    assert draft["pending_reasons"] == ["unconfirmed", "missing_blocks", "unresolved_questions"]

    answered = db_client.post(
        f"{API}/meal-drafts/{draft['id']}/answers",
        headers=headers,
        json={"answers": [{"question_id": oil["id"], "state": "unknown", "text": "No sé"}]},
    )
    assert answered.status_code == 200, answered.text
    assert answered.json()["questions"][0]["answer_state"] == "unknown"
    assert answered.json()["blocks"]["FAT"] is None

    first = confirm(db_client, headers, draft["id"], "worked-1")
    assert first.status_code == 200, first.text
    meal = first.json()
    [revision_1] = meal["revisions"]
    assert revision_1["verdict"]["state"] == "pending"
    assert revision_1["verdict"]["reasons"] == ["missing_blocks", "unresolved_questions"]
    assert revision_1["blocks"]["FAT"] is None
    assert comparison(revision_1)["FAT"]["state"] == "unknown"
    assert baseline_score(results(revision_1)) is None
    assert (revision_1["variant"], revision_1["rules_version"]) == ("rest", "blocks-v1")
    assert revision_1["origin"] == "pwa"
    assert revision_1["actor_id"] == str(owner.account.id)

    edit = db_client.post(
        f"{API}/meals/{meal['id']}/edits", headers=headers, json={"base_revision": 1}
    )
    assert edit.status_code == 201, edit.text
    edit_draft = edit.json()
    [carried] = edit_draft["questions"]
    assert (carried["answer_state"], carried["answer_text"]) == ("unknown", "No sé")
    resolved = db_client.post(
        f"{API}/meal-drafts/{edit_draft['id']}/answers",
        headers=headers,
        json={"manual_blocks": {"FAT": "1"}, "resolve_question_ids": [carried["id"]]},
    )
    assert resolved.status_code == 200, resolved.text
    assert resolved.json()["pending_reasons"] == ["unconfirmed"]

    second = confirm(db_client, headers, edit_draft["id"], "worked-2")
    assert second.status_code == 200, second.text
    history = second.json()
    assert history["current_revision"] == 2
    revision_1_again, revision_2 = history["revisions"]
    assert revision_1_again == revision_1
    assert revision_2["reason"] == "edit"
    assert revision_2["data_source"] == "manual_blocks"
    [question] = revision_2["questions"]
    assert question["answer_state"] == "unknown"
    assert question["answer_text"] == "No sé"
    assert question["resolution"] == {
        "kind": "manual_blocks",
        "covered_blocks": ["FAT"],
        "meal_revision": 2,
        "actor_id": str(owner.account.id),
    }
    assert revision_2["verdict"] == {
        "state": "computing",
        "reasons": [],
        "explanation": None,
        "error_class": None,
        "prompt_version": None,
        "model_id": None,
        "rules_version": "blocks-v1",
    }
    assert baseline_score(results(revision_2)) == 63
    assert db_client.get(f"{API}/meals/{meal['id']}").json() == history

    with db_session.begin():
        answers = db_session.scalars(select(Answer).where(Answer.user_id == owner.account.id))
        assert sorted(answer.state for answer in answers) == ["unknown", "unknown"]


def test_confirmation_is_idempotent_per_key_and_body(db_client: TestClient, owner: Signed) -> None:
    items = [{"kind": "blocks", "blocks": {"PROT": "1"}}]
    draft = create_draft(db_client, owner.headers, items)
    first = confirm(db_client, owner.headers, draft["id"], "confirm-key")
    assert first.status_code == 200, first.text
    again = confirm(db_client, owner.headers, draft["id"], "confirm-key")
    assert again.status_code == 200
    assert again.json() == first.json()
    assert len(again.json()["revisions"]) == 1

    other = create_draft(db_client, owner.headers, items, slot="lunch", date="2026-10-07")
    assert_error(confirm(db_client, owner.headers, other["id"], "confirm-key"), 409, "conflict")
    assert_error(confirm(db_client, owner.headers, draft["id"], "new-key"), 409, "conflict")
    missing = db_client.post(f"{API}/meal-drafts/{other['id']}/confirm", headers=owner.headers)
    assert_error(missing, 422, "validation_error")


def test_skip_is_idempotent_and_counts_for_coverage_only(
    db_client: TestClient, owner: Signed
) -> None:
    body = {"date": REST_DAY, "slot": "lunch"}
    headers = owner.headers | {"Idempotency-Key": "skip-1"}
    skipped = db_client.post(f"{API}/skips", headers=headers, json=body)
    assert skipped.status_code == 200, skipped.text
    meal = skipped.json()
    assert meal["status"] == "skipped"
    assert meal["revisions"][0]["verdict"] is None
    assert meal["revisions"][0]["comparison"] == []
    assert db_client.post(f"{API}/skips", headers=headers, json=body).json() == meal
    second_key = owner.headers | {"Idempotency-Key": "skip-2"}
    assert db_client.post(f"{API}/skips", headers=second_key, json=body).json()["id"] == meal["id"]
    assert_error(
        db_client.post(f"{API}/skips", headers=headers, json=body | {"date": "2026-10-07"}),
        409,
        "conflict",
    )
    day = db_client.get(f"{API}/days/{REST_DAY}").json()
    assert day["slots"][0]["state"] == "skipped"
    assert day["coverage"] == {"numerator": 1, "denominator": 1, "complete": True}
    assert {row["block"]: row["deficit"] for row in day["blocks"]}["PROT"] is None


def test_editing_keeps_history_and_rejects_a_stale_base(
    db_client: TestClient, owner: Signed
) -> None:
    draft = create_draft(db_client, owner.headers, [{"kind": "blocks", "blocks": {"PROT": "1"}}])
    meal = confirm(db_client, owner.headers, draft["id"], "edit-1").json()
    edits = f"{API}/meals/{meal['id']}/edits"
    body = {"base_revision": 1, "items": [{"kind": "blocks", "blocks": {"PROT": "1.5"}}]}
    first = db_client.post(edits, headers=owner.headers, json=body).json()
    second = db_client.post(edits, headers=owner.headers, json=body).json()
    assert confirm(db_client, owner.headers, first["id"], "edit-2").status_code == 200
    assert_error(confirm(db_client, owner.headers, second["id"], "edit-3"), 409, "conflict")
    assert_error(db_client.post(edits, headers=owner.headers, json=body), 409, "conflict")
    history = db_client.get(f"{API}/meals/{meal['id']}").json()
    assert [revision["blocks"]["PROT"] for revision in history["revisions"]] == ["1", "1.5"]
    assert comparison(history["revisions"][1])["PROT"]["excess"] == "0.5"

    assert db_client.delete(f"{API}/meals/{meal['id']}", headers=owner.headers).status_code == 204
    deleted = db_client.get(f"{API}/meals/{meal['id']}").json()
    assert deleted["status"] == "deleted"
    assert len(deleted["revisions"]) == 2
    assert db_client.get(f"{API}/days/{REST_DAY}").json()["slots"][0]["state"] == (
        "without_information"
    )
    assert_error(
        db_client.post(edits, headers=owner.headers, json=body | {"base_revision": 2}),
        409,
        "conflict",
    )
    again = create_draft(db_client, owner.headers, [{"kind": "blocks", "blocks": {"PROT": "1"}}])
    assert confirm(db_client, owner.headers, again["id"], "edit-4").status_code == 200


def test_meals_are_owner_only(db_client: TestClient, owner: Signed) -> None:
    draft = create_draft(db_client, owner.headers, [{"kind": "blocks", "blocks": {"PROT": "1"}}])
    meal = confirm(db_client, owner.headers, draft["id"], "owner-1").json()
    other_draft = create_draft(
        db_client, owner.headers, [{"kind": "blocks", "blocks": {"PROT": "1"}}], date="2026-10-07"
    )
    intruder = signed(db_client, "meal-intruder")
    question = {"answers": [{"question_id": draft["id"], "state": "unknown"}]}
    for response in (
        db_client.get(f"{API}/meals/{meal['id']}"),
        db_client.get(f"{API}/meal-drafts/{draft['id']}"),
        db_client.post(
            f"{API}/meal-drafts/{other_draft['id']}/answers",
            headers=intruder.headers,
            json=question,
        ),
        confirm(db_client, intruder.headers, other_draft["id"], "intruder"),
        db_client.post(
            f"{API}/meals/{meal['id']}/edits", headers=intruder.headers, json={"base_revision": 1}
        ),
        db_client.delete(f"{API}/meals/{meal['id']}", headers=intruder.headers),
    ):
        assert_error(response, 404, "not_found")


def test_meal_writes_require_csrf(db_client: TestClient, owner: Signed) -> None:
    items: list[dict[str, Any]] = [{"kind": "blocks", "blocks": {}}]
    body = {"date": REST_DAY, "slot": "lunch", "items": items}
    assert_error(db_client.post(f"{API}/meal-drafts", json=body), 403, "csrf_rejected")
    draft = create_draft(db_client, owner.headers, items)
    wrong = owner.headers | {"X-CSRF-Token": "wrong", "Idempotency-Key": "csrf"}
    assert_error(
        db_client.post(f"{API}/meal-drafts/{draft['id']}/confirm", headers=wrong),
        403,
        "csrf_rejected",
    )
    skip = {"Idempotency-Key": "csrf", "Origin": owner.headers["Origin"]}
    assert_error(
        db_client.post(f"{API}/skips", headers=skip, json={"date": REST_DAY, "slot": "lunch"}),
        403,
        "csrf_rejected",
    )


def test_unmatched_text_stays_unknown_after_confirmation(
    db_client: TestClient, owner: Signed
) -> None:
    draft = create_draft(
        db_client,
        owner.headers,
        [{"kind": "text", "text": "plato inexistente"}],
        evidence_type="free_text",
        added_oil="none",
    )
    [question] = draft["questions"]
    assert question["code"] == "EQUIVALENCE_MISSING"
    assert question["affected_blocks"] == [block.value for block in Block]
    answered = db_client.post(
        f"{API}/meal-drafts/{draft['id']}/answers",
        headers=owner.headers,
        json={"answers": [{"question_id": question["id"], "state": "unknown"}]},
    ).json()
    assert set(answered["blocks"].values()) == {None}
    meal = confirm(db_client, owner.headers, draft["id"], "text-1").json()
    revision = meal["revisions"][0]
    assert set(revision["blocks"].values()) == {None}
    assert revision["items"][0]["text"] == "plato inexistente"
    assert comparison(revision)["PROT"] == {
        "block": "PROT",
        "target": {"min": "1", "max": "1", "weight": "1"},
        "observed": None,
        "state": "unknown",
        "deficit": None,
        "excess": None,
    }
    day = db_client.get(f"{API}/days/{REST_DAY}").json()
    prot = {row["block"]: row for row in day["blocks"]}["PROT"]
    assert (prot["complete"], prot["deficit"]) == (False, "0")
    assert [entry["question"]["code"] for entry in day["pending_questions"]] == [
        "EQUIVALENCE_MISSING"
    ]


def test_text_is_matched_against_equivalences_and_answers_choose_one(
    db_client: TestClient, owner: Signed
) -> None:
    squash = create_equivalence(db_client, owner.headers, "Zapallo sintético", {"VEG_B": "1"})
    create_equivalence(
        db_client, owner.headers, "Zapallo sintético", {"CHO": "1"}, preparation="frito"
    )
    draft = create_draft(
        db_client,
        owner.headers,
        [{"kind": "text", "text": "zapallo", "quantity": {"amount": "100", "unit": "g"}}],
        added_oil="none",
    )
    [question] = draft["questions"]
    assert question["code"] == "PREPARATION_UNKNOWN"
    assert len(draft["items"][0]["candidates"]) == 2
    answered = db_client.post(
        f"{API}/meal-drafts/{draft['id']}/answers",
        headers=owner.headers,
        json={
            "answers": [
                {
                    "question_id": question["id"],
                    "state": "answered",
                    "item": equivalence_item(squash, "100"),
                }
            ]
        },
    ).json()
    assert answered["questions"][0]["resolution"]["kind"] == "answer"
    assert answered["blocks"]["VEG_B"] == "1.00"
    revision = confirm(db_client, owner.headers, draft["id"], "text-2").json()["revisions"][0]
    assert revision["items"][0]["equivalence_version_id"] == squash["id"]
    assert revision["items"][0]["text"] == "zapallo"


def test_veg_c_counts_once_and_recipes_never_double_count(
    db_client: TestClient, owner: Signed, db_session: Session
) -> None:
    base = create_equivalence(
        db_client,
        owner.headers,
        "Masa sintética",
        {"VEG_C": "1"},
        amount="1",
        unit="unit",
        scaling="discrete",
    )
    oil = create_equivalence(db_client, owner.headers, "Aceite sintético", {"FAT": "1"}, amount="5")
    recipe = create_equivalence(
        db_client,
        owner.headers,
        "Tarta sintética",
        None,
        amount="1",
        unit="unit",
        scaling="discrete",
        composite_method="recipe_ingredients",
        ingredients=[
            {"equivalence_version_id": base["id"], "quantity": "1"},
            {"equivalence_version_id": oil["id"], "quantity": "5", "oil": "included"},
        ],
    )
    draft = create_draft(
        db_client,
        owner.headers,
        [
            equivalence_item(recipe, "1", "unit"),
            {"kind": "blocks", "blocks": {"VEG_C": "0.5", "CHO": "0.5"}},
        ],
        added_oil="none",
    )
    assert draft["blocks"]["CHO"] == "2.00"
    assert draft["blocks"]["FAT"] == "1.00"
    meal = confirm(db_client, owner.headers, draft["id"], "recipe-1").json()
    assert "VEG_C" not in meal["revisions"][0]["blocks"]
    with db_session.begin():
        count = db_session.scalar(
            select(func.count()).select_from(MealItem).where(MealItem.user_id == owner.account.id)
        )
    assert count == 2


def test_simulation_saves_nothing(
    db_client: TestClient, owner: Signed, db_session: Session
) -> None:
    before = db_client.get(f"{API}/days/{REST_DAY}").json()
    response = db_client.post(
        f"{API}/simulations",
        headers=owner.headers,
        json={
            "date": REST_DAY,
            "slot": "lunch",
            "items": [{"kind": "blocks", "blocks": {"PROT": "2"}}],
        },
    )
    assert response.status_code == 200, response.text
    simulation = response.json()
    assert simulation["label"] == "preview"
    assert simulation["pending_reasons"][0] == "preview"
    assert comparison(simulation)["PROT"]["excess"] == "1"
    assert db_client.get(f"{API}/days/{REST_DAY}").json() == before
    with db_session.begin():
        for model in (Meal, MealDraft, MealRevision):
            assert db_session.scalar(select(func.count()).select_from(model)) == 0


def test_drafts_reject_preview_confirmation_taken_slots_future_dates_and_expiry(
    db_client: TestClient, owner: Signed, db_session: Session
) -> None:
    items = [{"kind": "blocks", "blocks": {"PROT": "1"}}]
    preview = create_draft(db_client, owner.headers, items, mode="before_eating")
    assert preview["label"] == "preview"
    assert_error(confirm(db_client, owner.headers, preview["id"], "p-1"), 409, "conflict")

    first = create_draft(db_client, owner.headers, items)
    second = create_draft(db_client, owner.headers, items)
    assert confirm(db_client, owner.headers, first["id"], "p-2").status_code == 200
    assert_error(confirm(db_client, owner.headers, second["id"], "p-3"), 409, "conflict")
    assert_error(confirm(db_client, owner.headers, first["id"], "p-4"), 409, "conflict")

    tomorrow = datetime.now(ZoneInfo(owner.account.profile.timezone)).date() + timedelta(days=1)
    future = create_draft(db_client, owner.headers, items, date=tomorrow.isoformat())
    assert_error(confirm(db_client, owner.headers, future["id"], "p-5"), 422, "validation_error")

    expiring = create_draft(db_client, owner.headers, items, date="2026-10-07")
    with db_session.begin():
        db_session.execute(
            update(MealDraft)
            .where(MealDraft.id == expiring["id"])
            .values(expires_at=datetime.now(UTC) - timedelta(seconds=1))
        )
    assert_error(confirm(db_client, owner.headers, expiring["id"], "p-6"), 409, "conflict")

    assert_error(
        db_client.post(
            f"{API}/meal-drafts",
            headers=owner.headers,
            json={"date": REST_DAY, "slot": "dinner", "items": items},
        ),
        422,
        "validation_error",
    )
    assert_error(
        db_client.post(
            f"{API}/meal-drafts",
            headers=owner.headers,
            json={"date": "2026-01-01", "slot": "lunch", "items": items},
        ),
        404,
        "not_found",
    )


def test_same_as_yesterday_copies_items_only_under_todays_variant(
    db_client: TestClient, owner: Signed
) -> None:
    items = lunch_items(db_client, owner.headers)
    draft = create_draft(db_client, owner.headers, items, added_oil="none")
    confirm(db_client, owner.headers, draft["id"], "copy-1")
    copy = db_client.post(
        f"{API}/meal-drafts/same-as-yesterday",
        headers=owner.headers,
        json={"date": "2026-10-07", "slot": "lunch"},
    )
    assert copy.status_code == 201, copy.text
    copied = copy.json()
    assert (copied["date"], copied["evidence_type"], copied["status"]) == (
        "2026-10-07",
        "copied",
        "open",
    )
    assert [item["effective"] for item in copied["items"]] == [
        item | {"role": "food", "container": None, "leftovers": False, "evidence": "user_estimate"}
        for item in items
    ]
    # Oil is asked again: the copy keeps items, never answers or verdicts.
    assert [question["code"] for question in copied["questions"]] == ["OIL_UNKNOWN"]
    assert all(item["equivalence"]["current"] for item in copied["items"])
    missing = db_client.post(
        f"{API}/meal-drafts/same-as-yesterday",
        headers=owner.headers,
        json={"date": "2026-10-09", "slot": "lunch"},
    )
    assert_error(missing, 404, "not_found")
    chosen = db_client.post(
        f"{API}/meal-drafts/same-as-yesterday",
        headers=owner.headers,
        json={"date": "2026-10-09", "slot": "lunch", "source_date": REST_DAY},
    )
    assert chosen.status_code == 201


def test_a_new_plan_version_starts_tomorrow_when_today_has_records(
    db_client: TestClient, owner: Signed
) -> None:
    today = datetime.now(ZoneInfo(owner.account.profile.timezone)).date()
    plan_id = db_client.get(f"{API}/plans").json()[0]["id"]
    draft = create_draft(
        db_client,
        owner.headers,
        [{"kind": "blocks", "blocks": {"PROT": "1"}}],
        date=today.isoformat(),
    )
    assert confirm(db_client, owner.headers, draft["id"], "today-1").status_code == 200
    body = db_client.get(f"{API}/plans/active").json()
    command = {
        "source": body["source"],
        "instructions": body["instructions"],
        "meal_slots": [
            {key: slot[key] for key in ("key", "label", "local_time", "required", "position")}
            for slot in body["meal_slots"]
        ],
        "variants": body["variants"],
    }
    created = db_client.post(f"{API}/plans/{plan_id}/versions", headers=owner.headers, json=command)
    assert created.status_code == 201, created.text
    assert date.fromisoformat(created.json()["effective_from"]) == today + timedelta(days=1)
