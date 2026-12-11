import datetime
from uuid import UUID

from fastapi import APIRouter

from bitelens.api.dependencies import API_PREFIX, Account, AuditRoute, Db, Writer
from bitelens.api.errors import documented_errors
from bitelens.meals.service import has_records
from bitelens.plans import service
from bitelens.plans.schemas import (
    PlanVersionInput,
    PlanVersionView,
    PlanView,
    VersionSummary,
)

router = APIRouter(prefix=f"{API_PREFIX}/plans", tags=["plans"], responses=documented_errors(401))


@router.get("")
def list_plans(db: Db, account: Account) -> list[PlanView]:
    return service.list_plans(db, account)


@router.post("", status_code=201, responses=documented_errors(403, 409, 422))
def create_plan(
    data: PlanVersionInput, db: Db, account: Writer, route: AuditRoute
) -> PlanVersionView:
    return service.create_plan(db, account, data, has_records=has_records, route=route)


@router.get("/active", responses=documented_errors(404, 422))
def active_plan(db: Db, account: Account, date: datetime.date | None = None) -> PlanVersionView:
    return service.active_plan(db, account, date)


@router.get("/{plan_id}/versions", responses=documented_errors(404, 422))
def list_plan_versions(plan_id: UUID, db: Db, account: Account) -> list[VersionSummary]:
    return service.list_versions(db, account, plan_id)


@router.post(
    "/{plan_id}/versions", status_code=201, responses=documented_errors(403, 404, 409, 422)
)
def append_plan_version(
    plan_id: UUID,
    data: PlanVersionInput,
    db: Db,
    account: Writer,
    route: AuditRoute,
) -> PlanVersionView:
    return service.append_version(db, account, plan_id, data, has_records=has_records, route=route)


@router.get("/{plan_id}/versions/{version_id}", responses=documented_errors(404, 422))
def get_plan_version(plan_id: UUID, version_id: UUID, db: Db, account: Account) -> PlanVersionView:
    return service.get_version(db, account, plan_id, version_id)
