from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Query

from bitelens.api.dependencies import API_PREFIX, Account, AuditRoute, Db, Writer
from bitelens.api.errors import documented_errors
from bitelens.engine.blocks import Block
from bitelens.equivalences import service
from bitelens.equivalences.schemas import (
    EquivalenceInput,
    EquivalenceRevisionInput,
    EquivalenceSummary,
    EquivalenceVersionSummary,
    EquivalenceVersionView,
    EquivalenceView,
)

router = APIRouter(
    prefix=f"{API_PREFIX}/equivalences", tags=["equivalences"], responses=documented_errors(401)
)


@router.get("", responses=documented_errors(422))
def list_equivalences(
    db: Db,
    account: Account,
    include_archived: bool = False,
) -> list[EquivalenceSummary]:
    return service.list_equivalences(db, account, include_archived=include_archived)


@router.post("", status_code=201, responses=documented_errors(403, 404, 422))
def create_equivalence(
    data: EquivalenceInput, db: Db, account: Writer, route: AuditRoute
) -> EquivalenceView:
    return service.create_equivalence(db, account, data, route=route)


@router.get("/search", responses=documented_errors(422))
def search_equivalences(
    q: Annotated[str, Query(min_length=1, max_length=200)],
    db: Db,
    account: Account,
    block: Block | None = None,
) -> list[EquivalenceSummary]:
    return service.search_equivalences(db, account, q, block)


@router.get("/{ident}", responses=documented_errors(404, 422))
def get_equivalence(ident: UUID, db: Db, account: Account) -> EquivalenceView:
    return service.get_equivalence(db, account, ident)


@router.post("/{ident}/archive", status_code=204, responses=documented_errors(403, 404, 422))
def archive_equivalence(ident: UUID, db: Db, account: Writer, route: AuditRoute) -> None:
    service.archive(db, account, ident, route=route)


@router.get("/{ident}/versions", responses=documented_errors(404, 422))
def list_equivalence_versions(
    ident: UUID,
    db: Db,
    account: Account,
) -> list[EquivalenceVersionSummary]:
    return service.list_versions(db, account, ident)


@router.post("/{ident}/versions", status_code=201, responses=documented_errors(403, 404, 409, 422))
def append_equivalence_version(
    ident: UUID,
    data: EquivalenceRevisionInput,
    db: Db,
    account: Writer,
    route: AuditRoute,
) -> EquivalenceView:
    return service.append_version(db, account, ident, data, route=route)


@router.get("/{ident}/versions/{version_id}", responses=documented_errors(404, 422))
def get_equivalence_version(
    ident: UUID,
    version_id: UUID,
    db: Db,
    account: Account,
) -> EquivalenceVersionView:
    return service.get_version(db, account, ident, version_id)
