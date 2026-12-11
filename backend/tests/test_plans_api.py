from datetime import date, timedelta
from typing import Any
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from bitelens.accounts.schemas import AccountView
from bitelens.audit.models import AuditEntry
from bitelens.errors import DomainError, ErrorCode
from bitelens.plans import service
from bitelens.plans.models import DayOverride
from bitelens.plans.schemas import DayOverrideInput, PlanVersionInput, Variant, Weekday
from tests.setup_api import API, assert_error, plan_body, sign_in, signed_headers

FUTURE = "2090-02-06"
NEXT_DATE = "2090-02-08"


def test_effective_date_rule() -> None:
    today = date(2026, 12, 11)
    tomorrow = today + timedelta(days=1)
    assert service.next_effective_date(None, today, has_records=False) == today
    assert service.next_effective_date(None, today, has_records=True) == tomorrow
    assert service.next_effective_date(today, today, has_records=True) == tomorrow
    assert service.next_effective_date(tomorrow, today, has_records=True) == tomorrow
    with pytest.raises(DomainError, match="past"):
        service.next_effective_date(today, tomorrow, has_records=False)


def test_variant_resolution_prefers_date_override() -> None:
    monday = date(2026, 12, 7)
    assert service.resolve_variant(monday, [Weekday.MONDAY], None) is Variant.TRAINING
    assert service.resolve_variant(monday, [], None) is Variant.REST
    assert service.resolve_variant(monday, [Weekday.MONDAY], Variant.REST) is Variant.REST


@pytest.mark.db
def test_plan_versions_do_not_overlap_or_change_old_contents(
    db_client: TestClient,
    db_session: Session,
) -> None:
    headers = signed_headers(db_client, "plan-account")
    plans = f"{API}/plans"
    assert db_client.get(plans).json() == []
    assert_error(db_client.get(f"{plans}/active"), 404, "not_found")
    created = db_client.post(plans, headers=headers, json=plan_body(FUTURE))
    assert created.status_code == 201, created.text
    original = created.json()
    assert original["effective_until"] is None
    plan_id = original["plan_id"]
    versions = f"{plans}/{plan_id}/versions"
    assert db_client.get(plans).json() == [{"id": plan_id}]
    assert [slot["key"] for slot in original["meal_slots"]] == ["lunch", "dessert"]
    assert [slot["required"] for slot in original["meal_slots"]] == [True, False]
    targets = original["variants"]["training"]["targets_by_slot"]["lunch"]
    assert targets["PROT"] == {"min": "1.012345678901", "max": "2.987654321099", "weight": "0.125"}
    assert targets["FAT"] == {"min": "0", "max": "0", "weight": "1"}
    assert original["variants"]["rest"]["targets_by_slot"]["lunch"]["PROT"] is None
    assert_error(db_client.post(plans, headers=headers, json=plan_body(FUTURE)), 409, "conflict")
    assert_error(db_client.post(versions, headers=headers, json=plan_body(FUTURE)), 409, "conflict")
    assert_error(
        db_client.post(versions, headers=headers, json=plan_body("2090-02-05")),
        409,
        "conflict",
    )

    revised = db_client.post(
        versions,
        headers=headers,
        json=plan_body(NEXT_DATE) | {"instructions": "Second version"},
    )
    assert revised.status_code == 201, revised.text
    successor = revised.json()
    assert successor["id"] != original["id"]
    assert successor["meal_slots"][0]["key"] == original["meal_slots"][0]["key"]
    assert successor["meal_slots"][0]["id"] != original["meal_slots"][0]["id"]
    assert db_client.get(versions).json() == [
        {key: original[key] for key in ("id", "plan_id", "effective_from", "source")}
        | {"effective_until": NEXT_DATE},
        {key: successor[key] for key in ("id", "plan_id", "effective_from", "source")}
        | {"effective_until": None},
    ]
    assert db_client.get(f"{versions}/{original['id']}").json() == (
        original | {"effective_until": NEXT_DATE}
    )
    assert db_client.get(f"{plans}/active?date=2090-02-07").json()["id"] == original["id"]
    assert db_client.get(f"{plans}/active?date={NEXT_DATE}").json()["id"] == successor["id"]

    with db_session.begin():
        entry = db_session.scalars(
            select(AuditEntry).where(AuditEntry.route == "POST /api/v1/plans/{plan_id}/versions")
        ).one()
        assert set(entry.affected_ids) == {
            UUID(plan_id),
            UUID(successor["id"]),
            *(UUID(slot["id"]) for slot in successor["meal_slots"]),
        }


@pytest.mark.db
def test_plan_owner_only(db_client: TestClient) -> None:
    headers = signed_headers(db_client, "first-plan-owner")
    result = db_client.post(f"{API}/plans", headers=headers, json=plan_body(FUTURE)).json()
    headers = signed_headers(db_client, "second-plan-owner")
    assert db_client.get(f"{API}/plans").json() == []
    versions = f"{API}/plans/{result['plan_id']}/versions"
    assert_error(db_client.get(versions), 404, "not_found")
    assert_error(db_client.get(f"{versions}/{result['id']}"), 404, "not_found")
    assert_error(
        db_client.post(versions, headers=headers, json=plan_body(NEXT_DATE)), 404, "not_found"
    )


@pytest.mark.db
@pytest.mark.parametrize(
    "invalid", ["interval", "weight", "block", "slot", "position", "time", "float"]
)
def test_invalid_plan_commands_return_field_errors(db_client: TestClient, invalid: str) -> None:
    body = plan_body(FUTURE)
    slots = body["meal_slots"]
    targets = body["variants"]["training"]["targets_by_slot"]
    lunch = targets["lunch"]
    match invalid:
        case "interval":
            lunch["PROT"]["min"] = "3"
        case "weight":
            lunch["PROT"]["weight"] = 0
        case "block":
            lunch["PROTC"] = lunch.pop("PROT")
        case "slot":
            targets["unknown"] = targets.pop("lunch")
        case "position":
            slots[1]["position"] = slots[0]["position"]
        case "time":
            slots[0]["local_time"] = "19:00+03:00"
        case "float":
            lunch["PROT"]["min"] = 1.01

    headers = signed_headers(db_client, "invalid-plan-account")
    response = db_client.post(f"{API}/plans", headers=headers, json=body)
    assert_error(response, 422, "validation_error")
    assert response.json()["fields"]
    assert db_client.get(f"{API}/plans").json() == []


@pytest.mark.db
def test_plan_write_can_consult_meal_records(db_client: TestClient, db_session: Session) -> None:
    account = AccountView.model_validate(sign_in(db_client, "records-account").json()["user"])
    today = date.fromisoformat(FUTURE)
    first = service.create_plan(
        db_session,
        account,
        PlanVersionInput.model_validate(plan_body(FUTURE)),
        today=today - timedelta(days=1),
    )
    calls: list[tuple[UUID, date]] = []

    def has_records(db: Session, owner: AccountView, day: date) -> bool:
        assert db is db_session
        assert db.in_transaction()
        calls.append((owner.id, day))
        return True

    next_version = service.append_version(
        db_session,
        account,
        first.plan_id,
        PlanVersionInput.model_validate(plan_body(FUTURE)),
        has_records=has_records,
        today=today,
    )
    assert calls == [(account.id, today)]
    assert next_version.effective_from == today + timedelta(days=1)
    assert service.active_plan(db_session, account, today).id == first.id
    assert (
        service.active_plan(db_session, account, next_version.effective_from).id == next_version.id
    )


@pytest.mark.db
def test_calendar_overrides_can_be_cleared_and_are_account_scoped(db_client: TestClient) -> None:
    headers = signed_headers(db_client, "calendar-account")
    calendar = f"{API}/training-calendar"
    monday = f"{API}/days/2026-12-07/variant"
    tuesday = f"{API}/days/2026-12-08/variant"
    assert db_client.get(calendar).json() == {"training_weekdays": []}
    assert db_client.get(monday).json()["variant"] == "rest"
    for days in (["monday", "monday"], [1]):
        assert_error(
            db_client.put(
                calendar,
                headers=headers,
                json={"training_weekdays": days},
            ),
            422,
            "validation_error",
        )
    response = db_client.put(
        calendar, headers=headers, json={"training_weekdays": ["friday", "monday"]}
    )
    assert response.json() == {"training_weekdays": ["monday", "friday"]}
    assert db_client.get(monday).json()["variant"] == "training"
    assert db_client.get(tuesday).json()["variant"] == "rest"
    assert db_client.put(monday, headers=headers, json={"variant": "rest"}).json() == {
        "date": "2026-12-07",
        "variant": "rest",
        "overridden": True,
    }
    assert db_client.put(monday, headers=headers, json={"variant": None}).json() == {
        "date": "2026-12-07",
        "variant": "training",
        "overridden": False,
    }
    db_client.put(tuesday, headers=headers, json={"variant": "training"})
    signed_headers(db_client, "other-calendar")
    assert db_client.get(calendar).json() == {"training_weekdays": []}
    assert db_client.get(tuesday).json()["variant"] == "rest"
    assert not db_client.get(tuesday).json()["overridden"]


@pytest.mark.db
def test_override_hook_runs_on_each_write_and_rolls_back_on_failure(
    db_client: TestClient,
    db_session: Session,
) -> None:
    account = AccountView.model_validate(sign_in(db_client, "calendar-hooks").json()["user"])
    day = date.fromisoformat(FUTURE)
    calls: list[tuple[Variant, Variant]] = []

    def re_evaluate(
        db: Session,
        owner: AccountView,
        local_date: date,
        old: Variant,
        new: Variant,
    ) -> None:
        assert owner.id == account.id
        assert local_date == day
        proposed = db.scalar(
            select(DayOverride).where(
                DayOverride.user_id == owner.id, DayOverride.local_date == local_date
            )
        )
        assert proposed is not None
        assert proposed.variant == new
        calls.append((old, new))
        if old != new:
            raise DomainError(ErrorCode.CONFLICT, "Re-evaluation needs confirmation")

    kwargs: dict[str, Any] = {"on_variant_change": re_evaluate, "route": "test override"}
    service.set_day_override(
        db_session, account, day, DayOverrideInput(variant=Variant.REST), **kwargs
    )
    # The hook sees every write; the meals hook compares against the day snapshot.
    assert calls == [(Variant.REST, Variant.REST)]
    with pytest.raises(DomainError, match="needs confirmation"):
        service.set_day_override(
            db_session,
            account,
            day,
            DayOverrideInput(variant=Variant.TRAINING),
            **kwargs,
        )
    assert calls == [(Variant.REST, Variant.REST), (Variant.REST, Variant.TRAINING)]
    assert service.get_day_variant(db_session, account, day).variant is Variant.REST
    with db_session.begin():
        assert (
            len(
                list(
                    db_session.scalars(
                        select(AuditEntry).where(AuditEntry.route == "test override")
                    )
                )
            )
            == 1
        )
