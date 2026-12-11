import datetime

from fastapi import APIRouter

from bitelens.api.dependencies import API_PREFIX, Account, Db
from bitelens.api.errors import documented_errors
from bitelens.meals import service
from bitelens.meals.schemas import DayStatusView, ReEvaluationPreview
from bitelens.plans.schemas import Variant
from bitelens.summaries.day import day_status

router = APIRouter(prefix=f"{API_PREFIX}/days", tags=["days"], responses=documented_errors(401))


@router.get("/{date}", responses=documented_errors(422))
def get_day_status(date: datetime.date, db: Db, account: Account) -> DayStatusView:
    return day_status(db, account, date)


@router.get("/{date}/re-evaluation", responses=documented_errors(422))
def preview_re_evaluation(
    date: datetime.date, variant: Variant, db: Db, account: Account
) -> ReEvaluationPreview:
    return service.re_evaluation_preview(db, account, date, variant)
