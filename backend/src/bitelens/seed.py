"""Load the checked-in synthetic plan and equivalences into the local demo account."""

import json
from pathlib import Path
from typing import Any

from pydantic import TypeAdapter
from sqlalchemy import Connection, select
from sqlalchemy.orm import Session

# Embedding jobs reference meal revisions, even when the seed only creates equivalences.
import bitelens.meals.models  # noqa: F401
from bitelens.accounts.models import User
from bitelens.accounts.service import account_view, ensure_dev_user
from bitelens.db import get_engine
from bitelens.equivalences.schemas import EquivalenceInput
from bitelens.equivalences.service import create_equivalence
from bitelens.plans.schemas import CalendarInput, PlanVersionInput
from bitelens.plans.service import create_plan, list_plans, update_calendar
from bitelens.settings import get_settings

EXAMPLES = Path(__file__).resolve().parents[3] / "contracts" / "examples"
DEMO_HANDLE = "synthetic-demo"


def _plan_fixture(raw: dict[str, Any]) -> PlanVersionInput:
    # The engine fixture refers to slot UUIDs. The setup command uses stable slot keys.
    slots = [
        {key: value for key, value in slot.items() if key != "id"} | {"position": position}
        for position, slot in enumerate(raw["meal_slots"])
    ]
    keys = {slot["id"]: slot["key"] for slot in raw["meal_slots"]}
    return PlanVersionInput.model_validate(
        {
            "effective_from": raw["effective_from"],
            "source": raw["source"],
            "instructions": raw["instructions"],
            "meal_slots": slots,
            "variants": {
                variant: {
                    "targets_by_slot": {
                        keys[slot_id]: targets
                        for slot_id, targets in spec["targets_by_slot"].items()
                    }
                }
                for variant, spec in raw["variants"].items()
            },
        }
    )


def seed_demo(connection: Connection) -> bool:
    """Seed through an active outer transaction on connection."""
    raw = json.loads((EXAMPLES / "synthetic-plan.json").read_text(encoding="utf-8"))
    plan = _plan_fixture(raw)
    calendar = CalendarInput.model_validate({"training_weekdays": raw["training_weekdays"]})
    equivalences = TypeAdapter(list[EquivalenceInput]).validate_json(
        (EXAMPLES / "synthetic-equivalences.json").read_bytes()
    )
    # Use case commits release savepoints. The demo is installed as one outer transaction.
    with Session(connection, join_transaction_mode="create_savepoint") as db:
        with db.begin():
            user = ensure_dev_user(db, DEMO_HANDLE)
            db.execute(select(User.id).where(User.id == user.id).with_for_update())
            account = account_view(user)
        if list_plans(db, account):
            return False
        create_plan(db, account, plan, today=plan.effective_from)
        update_calendar(db, account, calendar)
        for equivalence in equivalences:
            create_equivalence(db, account, equivalence)
        return True


def main() -> None:
    if not get_settings().dev_sign_in:
        raise SystemExit("Set BITELENS_ENVIRONMENT=development or test to load synthetic data.")
    with get_engine().begin() as connection:
        seeded = seed_demo(connection)
    if seeded:
        print(f"Seeded the demo account. Use the handle {DEMO_HANDLE} to sign in.")
    else:
        print(f"The {DEMO_HANDLE} account already has a plan. Seed skipped.")


if __name__ == "__main__":
    main()
