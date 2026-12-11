"""Builders for meal API tests on top of the synthetic plan."""

import json
from dataclasses import dataclass
from datetime import date
from typing import Any

from fastapi.testclient import TestClient
from httpx2 import Response
from sqlalchemy.orm import Session

from bitelens.accounts.schemas import AccountView
from bitelens.plans import service as plans
from bitelens.plans.schemas import PlanVersionInput
from bitelens.seed import EXAMPLES, _plan_fixture
from tests.setup_api import API, csrf_headers, sign_in

PLAN_START = date(2026, 10, 5)
REST_DAY = "2026-10-06"


@dataclass
class Signed:
    account: AccountView
    headers: dict[str, str]


def signed(client: TestClient, handle: str) -> Signed:
    body = sign_in(client, handle).json()
    return Signed(AccountView.model_validate(body["user"]), csrf_headers(body["csrf_token"]))


def synthetic_plan() -> PlanVersionInput:
    raw = json.loads((EXAMPLES / "synthetic-plan.json").read_text(encoding="utf-8"))
    return _plan_fixture(raw)


def install_plan(db: Session, account: AccountView, plan: PlanVersionInput | None = None) -> None:
    """Plans cannot start in the past through the API, so tests install one directly."""
    command = plan or synthetic_plan()
    plans.create_plan(db, account, command, today=command.effective_from)


def two_slot_plan() -> PlanVersionInput:
    one = {"min": 1, "max": 1, "weight": 1}
    targets = {"breakfast": {"PROT": one}, "lunch": {"PROT": one, "CHO": one}}
    return PlanVersionInput.model_validate(
        {
            "effective_from": PLAN_START.isoformat(),
            "source": "self_defined",
            "meal_slots": [
                {
                    "key": "breakfast",
                    "label": "Desayuno de prueba",
                    "local_time": "08:00",
                    "required": True,
                    "position": 0,
                },
                {
                    "key": "lunch",
                    "label": "Almuerzo de prueba",
                    "local_time": "13:00",
                    "required": True,
                    "position": 1,
                },
                {
                    "key": "dinner",
                    "label": "Cena de prueba",
                    "local_time": "21:00",
                    "required": True,
                    "position": 2,
                },
                {
                    "key": "dessert",
                    "label": "Postre de prueba",
                    "local_time": "21:30",
                    "required": False,
                    "position": 3,
                },
            ],
            "variants": {
                "training": {"targets_by_slot": targets | {"dinner": {"PROT": one}}},
                "rest": {"targets_by_slot": targets | {"dinner": {"PROT": one}}},
            },
        }
    )


def create_equivalence(
    client: TestClient,
    headers: dict[str, str],
    name: str,
    blocks: dict[str, str | None] | None,
    *,
    amount: str = "100",
    unit: str = "g",
    scaling: str = "linear",
    composite_method: str = "not_compound",
    ingredients: list[dict[str, Any]] | None = None,
    preparation: str = "cocida",
) -> dict[str, Any]:
    body: dict[str, Any] = {
        "name": name,
        "preparation": preparation,
        "reference_quantity": {"amount": amount, "unit": unit},
        "scaling": scaling,
        "composite_method": composite_method,
        "source": "user_defined",
    }
    if ingredients is not None:
        body["ingredients"] = ingredients
    else:
        body["blocks"] = blocks
    response = client.post(f"{API}/equivalences", headers=headers, json=body)
    assert response.status_code == 201, response.text
    version: dict[str, Any] = response.json()["current_version"]
    return version


def equivalence_item(version: dict[str, Any], amount: str, unit: str = "g") -> dict[str, Any]:
    return {
        "kind": "equivalence",
        "equivalence_version_id": version["id"],
        "quantity": {"amount": amount, "unit": unit},
    }


def create_draft(
    client: TestClient, headers: dict[str, str], items: list[dict[str, Any]], **extra: Any
) -> dict[str, Any]:
    body = {"date": REST_DAY, "slot": "lunch", "items": items} | extra
    response = client.post(f"{API}/meal-drafts", headers=headers, json=body)
    assert response.status_code == 201, response.text
    draft: dict[str, Any] = response.json()
    return draft


def confirm(client: TestClient, headers: dict[str, str], draft_id: str, key: str) -> Response:
    return client.post(
        f"{API}/meal-drafts/{draft_id}/confirm",
        headers=headers | {"Idempotency-Key": key},
    )


def comparison(view: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {row["block"]: row for row in view["comparison"]}


def log_records(client: TestClient, headers: dict[str, str], records: list[dict[str, Any]]) -> None:
    """Confirm or skip each fixture record through the API."""
    for index, record in enumerate(records):
        key = f"record-{index}"
        if record.get("skip"):
            response = client.post(
                f"{API}/skips",
                headers=headers | {"Idempotency-Key": key},
                json={"date": record["date"], "slot": record["slot"]},
            )
        else:
            items = [{"kind": "blocks", "blocks": record["blocks"]}]
            draft = create_draft(client, headers, items, date=record["date"], slot=record["slot"])
            response = confirm(client, headers, draft["id"], key)
        assert response.status_code == 200, response.text
