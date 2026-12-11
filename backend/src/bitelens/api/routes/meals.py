from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Header

from bitelens.api.dependencies import API_PREFIX, Account, AuditRoute, Db, Writer
from bitelens.api.errors import documented_errors
from bitelens.meals import service
from bitelens.meals.schemas import (
    PWA_ORIGIN,
    AnswersInput,
    CopyDraftInput,
    DraftInput,
    DraftView,
    EditDraftInput,
    MealView,
    SimulationInput,
    SimulationView,
    SkipInput,
)

router = APIRouter(prefix=API_PREFIX, tags=["meals"], responses=documented_errors(401))

type IdempotencyKey = Annotated[
    str,
    Header(
        alias="Idempotency-Key",
        pattern=r"^[\x21-\x7e]{1,200}$",
        description="Repeating a key with the same request returns the stored result",
    ),
]


@router.post("/meal-drafts", status_code=201, responses=documented_errors(403, 404, 422))
def create_draft(data: DraftInput, db: Db, account: Writer, route: AuditRoute) -> DraftView:
    return service.create_draft(db, account, data, origin=PWA_ORIGIN, route=route)


@router.post(
    "/meal-drafts/same-as-yesterday", status_code=201, responses=documented_errors(403, 404, 422)
)
def copy_draft(data: CopyDraftInput, db: Db, account: Writer, route: AuditRoute) -> DraftView:
    return service.copy_draft(db, account, data, origin=PWA_ORIGIN, route=route)


@router.get("/meal-drafts/{draft_id}", responses=documented_errors(404, 422))
def get_draft(draft_id: UUID, db: Db, account: Account) -> DraftView:
    return service.get_draft(db, account, draft_id)


@router.post("/meal-drafts/{draft_id}/answers", responses=documented_errors(403, 404, 409, 422))
def answer_questions(
    draft_id: UUID, data: AnswersInput, db: Db, account: Writer, route: AuditRoute
) -> DraftView:
    return service.answer_questions(db, account, draft_id, data, origin=PWA_ORIGIN, route=route)


@router.post("/meal-drafts/{draft_id}/confirm", responses=documented_errors(403, 404, 409, 422))
def confirm_draft(
    draft_id: UUID, key: IdempotencyKey, db: Db, account: Writer, route: AuditRoute
) -> MealView:
    return service.confirm_draft(
        db, account, draft_id, idempotency_key=key, origin=PWA_ORIGIN, route=route
    )


@router.post("/skips", responses=documented_errors(403, 404, 409, 422))
def skip_meal(
    data: SkipInput, key: IdempotencyKey, db: Db, account: Writer, route: AuditRoute
) -> MealView:
    return service.skip_meal(db, account, data, idempotency_key=key, origin=PWA_ORIGIN, route=route)


@router.get("/meals/{meal_id}", responses=documented_errors(404, 422))
def get_meal(meal_id: UUID, db: Db, account: Account) -> MealView:
    return service.get_meal(db, account, meal_id)


@router.post(
    "/meals/{meal_id}/verdict/retry",
    status_code=202,
    responses=documented_errors(403, 404, 409, 422),
)
def retry_verdict(meal_id: UUID, db: Db, account: Writer, route: AuditRoute) -> MealView:
    return service.retry_verdict(db, account, meal_id, route=route)


@router.post(
    "/meals/{meal_id}/edits", status_code=201, responses=documented_errors(403, 404, 409, 422)
)
def create_edit_draft(
    meal_id: UUID, data: EditDraftInput, db: Db, account: Writer, route: AuditRoute
) -> DraftView:
    return service.create_edit_draft(db, account, meal_id, data, origin=PWA_ORIGIN, route=route)


@router.delete("/meals/{meal_id}", status_code=204, responses=documented_errors(403, 404, 422))
def delete_meal(meal_id: UUID, db: Db, account: Writer, route: AuditRoute) -> None:
    service.delete_meal(db, account, meal_id, route=route)


@router.post("/simulations", responses=documented_errors(403, 404, 422))
def simulate(data: SimulationInput, db: Db, account: Writer) -> SimulationView:
    return service.simulate(db, account, data)
