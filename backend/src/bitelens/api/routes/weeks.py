import datetime

from fastapi import APIRouter

from bitelens.api.dependencies import API_PREFIX, Account, Db
from bitelens.api.errors import documented_errors
from bitelens.summaries.schemas import WeekSummaryView
from bitelens.summaries.week import week_summary

router = APIRouter(
    prefix=f"{API_PREFIX}/weeks", tags=["summaries"], responses=documented_errors(401)
)


@router.get("/{start_date}", responses=documented_errors(422))
def get_week_summary(start_date: datetime.date, db: Db, account: Account) -> WeekSummaryView:
    """Monday to Sunday in the account's time zone. Counts and sums, never averages."""
    return week_summary(db, account, start_date)
