from decimal import Decimal
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from bitelens.engine.blocks import Block
from bitelens.engine.difference import BlockState, Target, compare
from bitelens.meals.schemas import SlotState
from bitelens.summaries.day import SlotEntry, daily_blocks
from tests.fixtures import load_example
from tests.meal_api import (
    REST_DAY,
    comparison,
    confirm,
    create_draft,
    install_plan,
    signed,
    two_slot_plan,
)
from tests.setup_api import API, assert_error

D0, D1, D2 = Decimal(0), Decimal(1), Decimal(2)


def test_daily_sums_never_compensate_and_pending_targets_stay_apart() -> None:
    targets: dict[Block, Target | None] = dict.fromkeys(Block) | {Block.PROT: Target(D1, D1)}
    breakfast = compare(targets, {Block.PROT: D0})
    lunch = compare(targets, {Block.PROT: D2, Block.FRUIT: D1})
    views = {
        view.block: view
        for view in daily_blocks(
            [
                SlotEntry(SlotState.CONFIRMED, targets, breakfast),
                SlotEntry(SlotState.CONFIRMED, targets, lunch),
                SlotEntry(SlotState.WITHOUT_INFORMATION, targets, ()),
                SlotEntry(SlotState.SKIPPED, targets, ()),
                SlotEntry(SlotState.NOT_APPLICABLE, targets, ()),
            ]
        )
    }
    prot = views[Block.PROT]
    assert (prot.deficit, prot.excess, prot.pending_min, prot.remaining_min) == (D1, D1, D1, D2)
    assert prot.complete
    fruit = views[Block.FRUIT]
    assert not fruit.prescribed
    assert (fruit.deficit, fruit.remaining_min, fruit.unprescribed_contribution) == (None, None, D1)
    unknown = compare(targets, {Block.PROT: None})
    assert unknown[0].state is BlockState.UNKNOWN
    partial = daily_blocks([SlotEntry(SlotState.CONFIRMED, targets, unknown)])[0]
    assert (partial.complete, partial.deficit) == (False, D0)


@pytest.mark.db
def test_day_status_per_slot_coverage_and_remaining(
    db_client: TestClient, db_session: Session
) -> None:
    user = signed(db_client, "day-owner")
    install_plan(db_session, user.account, two_slot_plan())
    breakfast = create_draft(
        db_client, user.headers, [{"kind": "blocks", "blocks": {"PROT": "0"}}], slot="breakfast"
    )
    lunch = create_draft(
        db_client, user.headers, [{"kind": "blocks", "blocks": {"PROT": "2", "CHO": "1"}}]
    )
    confirm(db_client, user.headers, breakfast["id"], "day-1")
    confirm(db_client, user.headers, lunch["id"], "day-2")
    create_draft(
        db_client, user.headers, [{"kind": "blocks", "blocks": {"PROT": "5"}}], slot="dinner"
    )

    day = db_client.get(f"{API}/days/{REST_DAY}").json()
    assert (day["variant"], day["variant_snapshot"]) == ("rest", True)
    assert [(slot["key"], slot["state"]) for slot in day["slots"]] == [
        ("breakfast", "confirmed"),
        ("lunch", "confirmed"),
        ("dinner", "without_information"),
        ("dessert", "not_applicable"),
    ]
    assert day["coverage"] == {"numerator": 2, "denominator": 3, "complete": False}
    blocks = {row["block"]: row for row in day["blocks"]}
    assert blocks["PROT"] == {
        "block": "PROT",
        "prescribed": True,
        "deficit": "1",
        "excess": "1",
        "complete": True,
        "pending_min": "1",
        "pending_max": "1",
        "remaining_min": "2",
        "unprescribed_contribution": "0",
    }
    assert blocks["FAT"]["prescribed"] is False
    assert blocks["FAT"]["remaining_min"] is None
    assert day["slots"][0]["verdict"]["state"] == "computing"
    assert day["slots"][2]["comparison"] == []
    assert day["slots"][2]["targets"]["PROT"] == {"min": "1", "max": "1", "weight": "1"}

    empty = db_client.get(f"{API}/days/2026-10-07").json()
    assert empty["variant_snapshot"] is False
    assert empty["coverage"] == {"numerator": 0, "denominator": 3, "complete": False}
    assert db_client.get(f"{API}/days/2026-01-01").json()["plan_version_id"] is None


@pytest.mark.db
def test_variant_change_needs_explicit_re_evaluation_and_keeps_history(
    db_client: TestClient, db_session: Session
) -> None:
    case: dict[str, Any] = load_example("variant-re-evaluation.json")
    user = signed(db_client, "variant-owner")
    install_plan(db_session, user.account)
    day = case["date"]
    draft = create_draft(db_client, user.headers, case["items"], date=day, slot=case["slot"])
    assert draft["variant"] == case["initial_variant"]
    meal = confirm(db_client, user.headers, draft["id"], "variant-1").json()

    variant = f"{API}/days/{day}/variant"
    new = case["new_variant"]
    preview = db_client.get(f"{API}/days/{day}/re-evaluation", params={"variant": new}).json()
    assert preview["current_variant"] == case["initial_variant"]
    [proposed] = preview["meals"]
    assert proposed["meal_id"] == meal["id"]
    assert comparison({"comparison": proposed["proposed"]})["CHO"]["state"] == "within"
    assert_error(
        db_client.put(variant, headers=user.headers, json={"variant": new}), 409, "conflict"
    )
    assert db_client.get(f"{API}/meals/{meal['id']}").json()["current_revision"] == 1

    changed = db_client.put(
        variant, headers=user.headers, json={"variant": new, "re_evaluate": True}
    )
    assert changed.status_code == 200, changed.text
    assert changed.json()["variant"] == new
    history = db_client.get(f"{API}/meals/{meal['id']}").json()
    assert [revision["variant"] for revision in history["revisions"]] == [
        case["initial_variant"],
        new,
    ]
    for revision in history["revisions"]:
        expected = case["expected"][revision["variant"]]
        assert revision["revision"] == expected["revision"]
        assert revision["reason"] == expected["reason"]
        assert revision["rules_version"] == case["rules_version"]
        assert {key: revision["verdict"][key] for key in ("state", "reasons")} == expected[
            "verdict"
        ]
        assert {
            block: {key: row[key] for key in ("state", "deficit", "excess")}
            for block, row in comparison(revision).items()
        } == expected["comparison"]
    status = db_client.get(f"{API}/days/{day}").json()
    assert (status["variant"], status["slots"][0]["revision"]) == (new, 2)

    # Clearing the override returns to the weekly calendar and needs confirmation again.
    assert_error(
        db_client.put(variant, headers=user.headers, json={"variant": None}), 409, "conflict"
    )
    # A calendar edit never changes a day that already has records.
    calendar = db_client.put(
        f"{API}/training-calendar", headers=user.headers, json={"training_weekdays": []}
    )
    assert calendar.status_code == 200
    assert db_client.get(f"{API}/days/{day}").json()["variant"] == new
