import datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Query

from bitelens.api.dependencies import API_PREFIX, Account, Db
from bitelens.api.errors import documented_errors
from bitelens.meals.schemas import SlotKey
from bitelens.summaries.schemas import NextMealSuggestionsView
from bitelens.summaries.suggestions import DEFAULT_OPTIONS, MAX_OPTIONS, next_meal_suggestions

router = APIRouter(prefix=API_PREFIX, tags=["summaries"], responses=documented_errors(401))


@router.get("/next-meal-suggestions", responses=documented_errors(404, 409, 422))
def get_next_meal_suggestions(
    date: datetime.date,
    db: Db,
    account: Account,
    slot: Annotated[
        SlotKey | None,
        Query(description="Defaults to the first required slot of the date without a record"),
    ] = None,
    limit: Annotated[int, Query(ge=1, le=MAX_OPTIONS)] = DEFAULT_OPTIONS,
    exclude_equivalence_ids: Annotated[
        list[UUID] | None,
        Query(max_length=50, description="Equivalences to leave out, such as foods not at hand"),
    ] = None,
) -> NextMealSuggestionsView:
    """Options from the user's equivalences for one slot, each checked by the engine."""
    return next_meal_suggestions(
        db, account, date, slot, limit=limit, exclude=exclude_equivalence_ids or ()
    )
