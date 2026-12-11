from typing import Any
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from bitelens.audit.models import AuditEntry
from bitelens.equivalences.models import EquivalenceVersion
from tests.setup_api import API, assert_error, equivalence_body, signed_headers

EQUIVALENCES = f"{API}/equivalences"


def create(client: TestClient, headers: dict[str, str], body: dict[str, Any]) -> dict[str, Any]:
    response = client.post(EQUIVALENCES, headers=headers, json=body)
    assert response.status_code == 201, response.text
    result: dict[str, Any] = response.json()
    return result


@pytest.mark.db
def test_equivalence_versions_exact_decimals_and_archive(
    db_client: TestClient,
    db_session: Session,
) -> None:
    headers = signed_headers(db_client, "equivalence-account")
    created = create(db_client, headers, equivalence_body())
    original = created["current_version"]
    path = f"{EQUIVALENCES}/{created['id']}"
    assert original["revision"] == 1
    assert original["reference_quantity"]["amount"] == "11.123456789013"
    assert original["blocks"] == {
        "PROT": None,
        "CHO": "1.223456789013",
        "VEG_A": "0",
        "VEG_B": "0",
        "FAT": "0",
        "FRUIT": "0",
    }
    assert original["nutrients_per_100g"] == {
        "fat_g": {"amount": None, "source": "Synthetic test values"},
        "fiber_g": {"amount": "1.123456789012", "source": "Synthetic test values"},
    }
    assert db_client.get(path).json() == created
    assert db_client.get(EQUIVALENCES).json()[0]["current_version_id"] == original["id"]
    new_body = equivalence_body(
        "Porción revisada",
        blocks={"VEG_C": None, "CHO": "1"},
        base_revision=1,
    )
    revised = db_client.post(f"{path}/versions", headers=headers, json=new_body)
    assert revised.status_code == 201, revised.text
    successor = revised.json()["current_version"]
    assert successor["revision"] == 2
    assert successor["blocks"]["CHO"] is None
    assert db_client.get(f"{path}/versions/{original['id']}").json() == original
    assert [row["id"] for row in db_client.get(f"{path}/versions").json()] == [
        successor["id"],
        original["id"],
    ]
    assert_error(
        db_client.post(f"{path}/versions", headers=headers, json=new_body),
        409,
        "conflict",
    )
    assert db_client.post(f"{path}/archive", headers=headers).status_code == 204
    assert db_client.post(f"{path}/archive", headers=headers).status_code == 204
    assert db_client.get(EQUIVALENCES).json() == []
    assert db_client.get(f"{EQUIVALENCES}/search?q=porción").json() == []
    archived = db_client.get(f"{EQUIVALENCES}?include_archived=true").json()
    assert archived[0]["id"] == created["id"]
    assert archived[0]["archived_at"] is not None
    assert db_client.get(f"{path}/versions/{original['id']}").json() == original
    assert_error(
        db_client.post(f"{path}/versions", headers=headers, json=new_body | {"base_revision": 2}),
        409,
        "conflict",
    )
    with db_session.begin():
        rows = list(db_session.scalars(select(EquivalenceVersion)))
        assert len(rows) == 2
        assert all(row.user_id == rows[0].user_id for row in rows)
        archive = db_session.scalars(
            select(AuditEntry).where(
                AuditEntry.route == "POST /api/v1/equivalences/{ident}/archive",
            )
        ).one()
        assert archive.affected_ids == [UUID(created["id"])]


@pytest.mark.db
def test_search_stems_and_removes_accents_and_filters_current_positive_blocks(
    db_client: TestClient,
) -> None:
    headers = signed_headers(db_client, "search-account")
    first = create(db_client, headers, equivalence_body("Ñandú sintético"))
    second = create(db_client, headers, equivalence_body("Ñandú alterno", blocks={"FAT": "1"}))
    search = f"{EQUIVALENCES}/search"
    assert {row["id"] for row in db_client.get(f"{search}?q=nandu").json()} == {
        first["id"],
        second["id"],
    }
    assert [row["id"] for row in db_client.get(f"{search}?q=nandu&block=CHO").json()] == [
        first["id"]
    ]
    assert db_client.get(f"{search}?q=nandu&block=PROT").json() == []
    assert db_client.get(f"{search}?q=cocciones").json()
    assert db_client.get(f"{search}?q=desconocido").json() == []
    response = db_client.post(
        f"{EQUIVALENCES}/{second['id']}/versions",
        headers=headers,
        json=equivalence_body("Porción renombrada", base_revision=1),
    )
    assert response.status_code == 201, response.text
    assert [row["id"] for row in db_client.get(f"{search}?q=nandu").json()] == [first["id"]]


@pytest.mark.db
def test_owner_scoping_for_equivalences_search_and_recipe_refs(db_client: TestClient) -> None:
    owner = signed_headers(db_client, "food-owner")
    body = equivalence_body("Insumo sintético")
    food = create(db_client, owner, body)
    headers = signed_headers(db_client, "other-food-owner")
    path = f"{EQUIVALENCES}/{food['id']}"
    assert db_client.get(EQUIVALENCES).json() == []
    assert db_client.get(f"{EQUIVALENCES}/search?q=insumo").json() == []
    assert_error(db_client.get(path), 404, "not_found")
    assert_error(db_client.get(f"{path}/versions"), 404, "not_found")
    assert_error(
        db_client.get(f"{path}/versions/{food['current_version']['id']}"),
        404,
        "not_found",
    )
    assert_error(db_client.post(f"{path}/archive", headers=headers), 404, "not_found")
    assert_error(
        db_client.post(f"{path}/versions", headers=headers, json=body | {"base_revision": 1}),
        404,
        "not_found",
    )
    recipe = equivalence_body(
        composite_method="recipe_ingredients",
        blocks=None,
        ingredients=[{"equivalence_version_id": food["current_version"]["id"], "quantity": 1}],
    )
    assert_error(db_client.post(EQUIVALENCES, headers=headers, json=recipe), 404, "not_found")
    assert db_client.get(EQUIVALENCES).json() == []


@pytest.mark.db
def test_recipe_uses_pinned_ingredients_and_keeps_oil_markers(db_client: TestClient) -> None:
    headers = signed_headers(db_client, "recipe-account")
    quantity = {"amount": "10", "unit": "g"}
    oil_body = equivalence_body(
        "Aceite sintético",
        reference_quantity=quantity,
        blocks={"FAT": "0.75", "CHO": None},
    )
    oil = create(db_client, headers, oil_body)
    version = oil["current_version"]["id"]
    recipe = create(
        db_client,
        headers,
        equivalence_body(
            "Receta sintética",
            composite_method="recipe_ingredients",
            blocks=None,
            ingredients=[
                {"equivalence_version_id": version, "quantity": "5", "oil": "included"},
                {"equivalence_version_id": version, "quantity": "10", "oil": "added"},
            ],
        ),
    )
    assert recipe["current_version"]["blocks"]["FAT"] == "1.13"
    assert recipe["current_version"]["blocks"]["CHO"] is None
    assert [row["oil"] for row in recipe["current_version"]["ingredients"]] == ["included", "added"]
    oil_path = f"{EQUIVALENCES}/{oil['id']}"
    response = db_client.post(
        f"{oil_path}/versions",
        headers=headers,
        json=oil_body | {"blocks": {}, "base_revision": 1},
    )
    assert response.status_code == 201, response.text
    assert db_client.post(f"{oil_path}/archive", headers=headers).status_code == 204
    assert db_client.get(f"{EQUIVALENCES}/{recipe['id']}").json() == recipe
    assert db_client.get(f"{oil_path}/versions/{version}").json()["blocks"]["FAT"] == "0.75"


@pytest.mark.db
def test_household_reference_round_trips(db_client: TestClient) -> None:
    headers = signed_headers(db_client, "measure-account")
    measure = {
        "amount": "1",
        "unit": "household",
        "household_description": "taza de prueba",
        "household_mass_g": "123.123456789012",
    }
    created = create(
        db_client,
        headers,
        equivalence_body(
            reference_quantity=measure,
            scaling="discrete",
            composite_method="direct_equivalence",
        ),
    )
    current = db_client.get(f"{EQUIVALENCES}/{created['id']}").json()["current_version"]
    assert current["reference_quantity"] == measure
    assert current["scaling"] == "discrete"
    assert current["composite_method"] == "direct_equivalence"


@pytest.mark.db
@pytest.mark.parametrize(
    "changes",
    [
        {"reference_quantity": {"amount": -1, "unit": "g"}},
        {"reference_quantity": {"amount": 1, "unit": "household"}},
        {"reference_quantity": {"amount": 1, "unit": "g", "household_mass_g": 1}},
        {"reference_quantity": {"amount": True, "unit": "unit"}},
        {"reference_quantity": {"amount": "NaN", "unit": "g"}},
        {"blocks": {"VEG_C": -1}},
        {"blocks": {"PROT": 0.125}},
        {"blocks": {"FRUTA": 1}},
        {"composite_method": "recipe_ingredients"},
        {"composite_method": "recipe_ingredients", "blocks": None},
        {"composite_method": "direct_equivalence", "blocks": None},
    ],
)
def test_invalid_equivalence_inputs_leave_no_data(
    db_client: TestClient,
    db_session: Session,
    changes: dict[str, Any],
) -> None:
    headers = signed_headers(db_client, "invalid-equivalence")
    response = db_client.post(EQUIVALENCES, headers=headers, json=equivalence_body(**changes))
    assert_error(response, 422, "validation_error")
    with db_session.begin():
        assert db_session.scalar(select(func.count()).select_from(EquivalenceVersion)) == 0
        assert db_session.scalar(select(func.count()).select_from(AuditEntry)) == 1
