import datetime

from fastapi import APIRouter

from bitelens.api.dependencies import API_PREFIX, Account, AuditRoute, Db, Writer
from bitelens.api.errors import documented_errors
from bitelens.plans import service
from bitelens.plans.schemas import CalendarInput, CalendarView, DayOverrideInput, DayVariantView

router = APIRouter(prefix=API_PREFIX, tags=["training calendar"], responses=documented_errors(401))


@router.get("/training-calendar")
def get_calendar(db: Db, account: Account) -> CalendarView:
    return service.get_calendar(db, account)


@router.put("/training-calendar", responses=documented_errors(403, 422))
def update_calendar(
    data: CalendarInput, db: Db, account: Writer, route: AuditRoute
) -> CalendarView:
    return service.update_calendar(db, account, data, route=route)


@router.get("/days/{date}/variant", responses=documented_errors(422))
def get_day_variant(date: datetime.date, db: Db, account: Account) -> DayVariantView:
    return service.get_day_variant(db, account, date)


@router.put("/days/{date}/variant", responses=documented_errors(403, 422))
def set_day_override(
    date: datetime.date,
    data: DayOverrideInput,
    db: Db,
    account: Writer,
    route: AuditRoute,
) -> DayVariantView:
    return service.set_day_override(db, account, date, data, route=route)
