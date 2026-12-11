"""Fixtures for building authenticated setup requests."""

from typing import Any

from fastapi.testclient import TestClient
from httpx2 import Response

ORIGIN = "https://bitelens.test"
API = "/api/v1"


def csrf_headers(token: str, origin: str = ORIGIN) -> dict[str, str]:
    return {"Origin": origin, "X-CSRF-Token": token}


def sign_in(client: TestClient, handle: str, origin: str = ORIGIN) -> Response:
    csrf = client.get("/auth/csrf").json()["csrf_token"]
    response = client.post(
        "/auth/dev-login", headers=csrf_headers(csrf, origin), json={"handle": handle}
    )
    assert response.status_code == 200, response.text
    return response


def signed_headers(client: TestClient, handle: str) -> dict[str, str]:
    return csrf_headers(sign_in(client, handle).json()["csrf_token"])


def assert_error(response: Response, status_code: int, code: str) -> None:
    assert response.status_code == status_code, response.text
    assert response.json() == {
        "code": code,
        "message": response.json()["message"],
        "fields": response.json()["fields"],
        "request_id": response.headers["x-request-id"],
    }


def plan_body(effective_from: str | None = None) -> dict[str, Any]:
    return {
        "effective_from": effective_from,
        "source": "professional",
        "instructions": "Synthetic instructions",
        "meal_slots": [
            {
                "key": "dessert",
                "label": "Postre de prueba",
                "local_time": "19:00",
                "required": False,
                "position": 1,
            },
            {
                "key": "lunch",
                "label": "Almuerzo de prueba",
                "local_time": "13:00",
                "required": True,
                "position": 0,
            },
        ],
        "variants": {
            "training": {
                "targets_by_slot": {
                    "lunch": {
                        "PROT": {
                            "min": "1.012345678901",
                            "max": "2.987654321099",
                            "weight": "0.125",
                        },
                        "FAT": {"min": 0, "max": 0, "weight": 1},
                    }
                }
            },
            "rest": {"targets_by_slot": {"lunch": {"PROT": None}}},
        },
    }


def equivalence_body(name: str = "Porción sintética", **changes: Any) -> dict[str, Any]:
    return {
        "name": name,
        "preparation": "cocción de prueba",
        "reference_quantity": {"amount": "11.123456789013", "unit": "g"},
        "blocks": {"CHO": "0.100000000001", "VEG_C": "1.123456789012", "PROT": None},
        "scaling": "linear",
        "composite_method": "not_compound",
        "source": "user_defined",
        "allergen_status": "unknown",
        "nutrients_per_100g": {
            "fiber_g": {"amount": "1.123456789012", "source": "Synthetic test values"},
            "fat_g": {"amount": None, "source": "Synthetic test values"},
        },
    } | changes
