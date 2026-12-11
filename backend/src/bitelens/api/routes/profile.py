from fastapi import APIRouter

from bitelens.accounts import service
from bitelens.accounts.schemas import ProfileInput, ProfileView
from bitelens.api.dependencies import API_PREFIX, Account, AuditRoute, Db, Writer
from bitelens.api.errors import documented_errors

router = APIRouter(
    prefix=f"{API_PREFIX}/profile", tags=["profile"], responses=documented_errors(401)
)


@router.get("")
def get_profile(account: Account) -> ProfileView:
    return account.profile


@router.put("", responses=documented_errors(403, 422))
def update_profile(data: ProfileInput, account: Writer, db: Db, route: AuditRoute) -> ProfileView:
    return service.update_profile(db, account, data, route=route)
