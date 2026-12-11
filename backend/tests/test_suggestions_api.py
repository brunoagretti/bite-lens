"""Next-meal suggestions: known equivalences only, every option checked by the engine."""

from decimal import Decimal
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from tests.meal_api import (
    REST_DAY,
    Signed,
    comparison,
    confirm,
    create_draft,
    create_equivalence,
    install_plan,
    signed,
    two_slot_plan,
)
from tests.setup_api import API, assert_error

pytestmark = pytest.mark.db

SUGGESTIONS = f"{API}/next-meal-suggestions"


def table(client: TestClient, headers: dict[str, str]) -> dict[str, dict[str, Any]]:
    """Synthetic entries for the rest lunch target PROT 1, CHO 1, VEG_B 1, FAT 1."""
    protein = create_equivalence(client, headers, "Proteína sintética", {"PROT": "1"})
    squash = create_equivalence(client, headers, "Zapallo sintético", {"VEG_B": "1"})
    return {
        "protein": protein,
        "squash": squash,
        "portion": create_equivalence(
            client,
            headers,
            "Porción sintética",
            {"CHO": "1", "FAT": "0.25"},
            amount="1",
            unit="unit",
            scaling="discrete",
            composite_method="direct_equivalence",
        ),
        "oil": create_equivalence(client, headers, "Aceite sintético", {"FAT": "1"}, amount="5"),
        # Never suggested: one unit is already above the CHO target, and a unit never splits.
        "big": create_equivalence(
            client,
            headers,
            "Cereal grande sintético",
            {"CHO": "2"},
            amount="1",
            unit="unit",
            scaling="discrete",
        ),
        # Never suggested: FRUIT is not prescribed at lunch.
        "fruit": create_equivalence(
            client,
            headers,
            "Fruta sintética",
            {"FRUIT": "1"},
            amount="1",
            unit="unit",
            scaling="discrete",
        ),
        # Never suggested: an unknown block is never presented as compatible.
        "unknown": create_equivalence(
            client, headers, "Mezcla sintética", {"PROT": "1", "FAT": None}
        ),
        "recipe": create_equivalence(
            client,
            headers,
            "Guiso sintético",
            None,
            amount="1",
            unit="unit",
            scaling="discrete",
            composite_method="recipe_ingredients",
            ingredients=[
                {"equivalence_version_id": protein["id"], "quantity": "100"},
                {"equivalence_version_id": squash["id"], "quantity": "100"},
            ],
        ),
    }


@pytest.fixture
def owner(db_client: TestClient, db_session: Session) -> Signed:
    user = signed(db_client, "suggestion-owner")
    install_plan(db_session, user.account)
    return user


def test_every_option_passes_the_engine_and_stays_within_targets(
    db_client: TestClient, owner: Signed
) -> None:
    entries = table(db_client, owner.headers)
    response = db_client.get(SUGGESTIONS, params={"date": REST_DAY, "limit": 5})
    assert response.status_code == 200, response.text
    view = response.json()
    assert (view["slot"], view["slot_choice"], view["variant"]) == ("lunch", "next_open", "rest")
    assert view["label"] == "preview"
    # Five usable entries plus one that never fits: a unit of CHO 2 for a CHO target of 1.
    assert view["candidates"] == 6
    assert view["uncovered_blocks"] == []
    assert view["targets"]["FAT"] == {"min": "1", "max": "1", "weight": "1"}
    options = view["options"]
    assert 2 <= len(options) <= 5
    assert [option["rank"] for option in options] == list(range(1, len(options) + 1))

    never = {entries[name]["id"] for name in ("big", "fruit", "unknown")}
    for option in options:
        items = [entry["item"] for entry in option["items"]]
        assert never.isdisjoint(item["equivalence_version_id"] for item in items)
        # The same use case as the before-eating simulation gives the same facts.
        simulated = db_client.post(
            f"{API}/simulations",
            headers=owner.headers,
            json={"date": REST_DAY, "slot": "lunch", "items": items, "added_oil": "none"},
        ).json()
        assert simulated["comparison"] == option["comparison"]
        assert simulated["questions"] == []
        states = {row["block"]: row["state"] for row in option["comparison"]}
        assert "above" not in states.values()
        assert "unknown" not in states.values()
        assert {states["VEG_A"], states["FRUIT"]} == {"not_prescribed"}
        assert option["added_oil"] == "none"
        gaps = {gap["block"]: gap["deficit"] for gap in option["gaps"]}
        assert gaps == {
            block: row["deficit"]
            for block, row in comparison(option).items()
            if row["state"] == "below"
        }
        assert option["reason"].startswith(f"{len(items)} entr")

    best = options[0]
    assert best["gaps"] == []
    assert {row["state"] for row in best["comparison"] if row["target"]} == {"within"}
    # The recipe covers PROT and VEG_B in one entry, so the best option uses it.
    names = [entry["name"] for entry in best["items"]]
    assert "Guiso sintético" in names
    recipe = next(entry for entry in best["items"] if entry["name"] == "Guiso sintético")
    assert recipe["recipe"] is True
    assert recipe["allergen_status"] == "unknown"
    assert recipe["item"]["quantity"] == {"amount": "1", "unit": "unit"}
    ranks = [(len(o["gaps"]), len(o["items"])) for o in options]
    assert ranks == sorted(ranks)


def test_quantities_are_servable_and_never_split_a_discrete_unit(
    db_client: TestClient, owner: Signed
) -> None:
    entries = {version["id"]: version for version in table(db_client, owner.headers).values()}
    view = db_client.get(SUGGESTIONS, params={"date": REST_DAY, "slot": "lunch", "limit": 5})
    seen = set()
    for option in view.json()["options"]:
        for entry in option["items"]:
            quantity = entry["item"]["quantity"]
            version = entries[entry["item"]["equivalence_version_id"]]
            reference = version["reference_quantity"]
            assert quantity["unit"] == reference["unit"]
            share = Decimal(quantity["amount"]) / Decimal(reference["amount"])
            # Whole units for discrete entries, quarters of the reference for linear ones.
            step = Decimal(1) if version["scaling"] == "discrete" else Decimal("0.25")
            assert share % step == 0, (version["name"], quantity)
            assert "E" not in quantity["amount"]
            seen.add(version["name"])
    # Oil reaches the FAT left after the portion's 0.25 in quarters of 5 g.
    assert "Aceite sintético" in seen


def test_exclusions_only_remove_candidates(db_client: TestClient, owner: Signed) -> None:
    entries = table(db_client, owner.headers)
    excluded = [entries["recipe"]["equivalence_id"], entries["oil"]["equivalence_id"]]
    view = db_client.get(
        SUGGESTIONS, params={"date": REST_DAY, "exclude_equivalence_ids": excluded}
    ).json()
    assert view["candidates"] == 4
    assert sorted(view["excluded_equivalence_ids"]) == sorted(excluded)
    used = {item["equivalence_id"] for o in view["options"] for item in o["items"]}
    assert used.isdisjoint(excluded)
    # Without oil, FAT can only come from the portion's 0.25: the gap is shown, never filled.
    [best, *_] = view["options"]
    assert {gap["block"]: Decimal(gap["deficit"]) for gap in best["gaps"]} == {
        "FAT": Decimal("0.75")
    }
    assert "below it for FAT by 0.75" in best["reason"]


def test_targets_never_move_between_slots(db_client: TestClient, db_session: Session) -> None:
    user = signed(db_client, "suggestion-slots")
    install_plan(db_session, user.account, two_slot_plan())
    create_equivalence(db_client, user.headers, "Proteína sintética", {"PROT": "1"})
    create_equivalence(db_client, user.headers, "Cereal sintético", {"CHO": "1"})
    # Breakfast doubles its PROT target.
    breakfast = create_draft(
        db_client, user.headers, [{"kind": "blocks", "blocks": {"PROT": "2"}}], slot="breakfast"
    )
    confirm(db_client, user.headers, breakfast["id"], "breakfast")

    view = db_client.get(SUGGESTIONS, params={"date": REST_DAY}).json()
    assert view["slot"] == "lunch"
    assert view["targets"]["PROT"] == {"min": "1", "max": "1", "weight": "1"}
    accumulated = {row["block"]: row for row in view["accumulated"]}
    assert accumulated["PROT"]["excess"] == "1"
    best = view["options"][0]
    # The breakfast excess does not lower the lunch PROT target.
    assert Decimal(comparison(best)["PROT"]["observed"]) == 1
    assert best["gaps"] == []

    assert_error(
        db_client.get(SUGGESTIONS, params={"date": REST_DAY, "slot": "breakfast"}),
        409,
        "conflict",
    )
    wrong = db_client.get(SUGGESTIONS, params={"date": REST_DAY, "slot": "brunch"})
    assert_error(wrong, 422, "validation_error")
    assert wrong.json()["fields"] == {"slot": "not_in_plan"}
    no_plan = db_client.get(SUGGESTIONS, params={"date": "2026-01-01"})
    assert_error(no_plan, 404, "not_found")
    assert no_plan.json()["fields"] == {"date": "no_plan"}


def test_no_open_slot_and_no_candidates(db_client: TestClient, owner: Signed) -> None:
    empty = db_client.get(SUGGESTIONS, params={"date": REST_DAY}).json()
    assert (empty["options"], empty["candidates"]) == ([], 0)
    assert empty["uncovered_blocks"] == ["PROT", "CHO", "VEG_B", "FAT"]

    skip = db_client.post(
        f"{API}/skips",
        headers=owner.headers | {"Idempotency-Key": "skip"},
        json={"date": REST_DAY, "slot": "lunch"},
    )
    assert skip.status_code == 200, skip.text
    taken = db_client.get(SUGGESTIONS, params={"date": REST_DAY})
    assert_error(taken, 404, "not_found")
    assert taken.json()["fields"] == {"slot": "none_open"}
