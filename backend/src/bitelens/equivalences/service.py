from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import localcontext
from uuid import UUID

from sqlalchemy import and_, cast, func, select
from sqlalchemy.dialects.postgresql import REGCONFIG
from sqlalchemy.orm import Session
from sqlalchemy.sql import Select

from bitelens.accounts.schemas import AccountView
from bitelens.audit.service import record_write
from bitelens.engine.blocks import Block, BlockVector, add_vectors, normalize_vector
from bitelens.engine.scaling import Scaling, scale_vector
from bitelens.equivalences.models import (
    CompositeIngredient,
    Equivalence,
    EquivalenceVersion,
    NutrientValue,
)
from bitelens.equivalences.reference import EquivalenceRef
from bitelens.equivalences.schemas import (
    AllergenStatus,
    CompositeMethod,
    EquivalenceInput,
    EquivalenceRevisionInput,
    EquivalenceSource,
    EquivalenceSummary,
    EquivalenceVersionSummary,
    EquivalenceVersionView,
    EquivalenceView,
    IngredientInput,
    Nutrient,
    NutrientInput,
    Oil,
    ReferenceQuantity,
    ReferenceUnit,
)
from bitelens.errors import DomainError, ErrorCode
from bitelens.jobs.models import Job
from bitelens.retrieval.embeddings import MIN_SIMILARITY, FakeEmbedder
from bitelens.retrieval.models import EquivalenceEmbedding
from bitelens.schemas import MAX_AMOUNT

BLOCK_COLUMNS = {
    Block.PROT: EquivalenceVersion.prot,
    Block.CHO: EquivalenceVersion.cho,
    Block.VEG_A: EquivalenceVersion.veg_a,
    Block.VEG_B: EquivalenceVersion.veg_b,
    Block.FAT: EquivalenceVersion.fat,
    Block.FRUIT: EquivalenceVersion.fruit,
}

SPANISH_SEARCH_CONFIG = "public.bitelens_spanish"


def _blocks(row: EquivalenceVersion) -> BlockVector:
    return {
        Block.PROT: row.prot,
        Block.CHO: row.cho,
        Block.VEG_A: row.veg_a,
        Block.VEG_B: row.veg_b,
        Block.FAT: row.fat,
        Block.FRUIT: row.fruit,
    }


def _equivalence(
    db: Session, account: AccountView, ident: UUID, *, lock: bool = False
) -> Equivalence:
    stmt = select(Equivalence).where(Equivalence.user_id == account.id, Equivalence.id == ident)
    row = db.scalar(stmt.with_for_update() if lock else stmt)
    if row is None:
        raise DomainError(ErrorCode.NOT_FOUND, "Equivalence not found")
    return row


def _versions(account: AccountView, ident: UUID) -> Select[EquivalenceVersion]:
    return (
        select(EquivalenceVersion)
        .where(
            EquivalenceVersion.user_id == account.id,
            EquivalenceVersion.equivalence_id == ident,
        )
        .order_by(EquivalenceVersion.revision.desc())
    )


def _latest(db: Session, account: AccountView, ident: UUID) -> EquivalenceVersion:
    return db.scalars(_versions(account, ident).limit(1)).one()


def _summary(eq: Equivalence, version: EquivalenceVersion) -> EquivalenceSummary:
    return EquivalenceSummary(
        id=eq.id,
        archived_at=eq.archived_at,
        current_version_id=version.id,
        revision=version.revision,
        name=version.name,
        preparation=version.preparation,
        blocks=_blocks(version),
    )


def _version_view(
    db: Session, account: AccountView, row: EquivalenceVersion
) -> EquivalenceVersionView:
    ingredients = db.scalars(
        select(CompositeIngredient)
        .where(
            CompositeIngredient.user_id == account.id,
            CompositeIngredient.recipe_version_id == row.id,
        )
        .order_by(CompositeIngredient.position)
    )
    nutrients = db.scalars(
        select(NutrientValue)
        .where(
            NutrientValue.user_id == account.id,
            NutrientValue.version_id == row.id,
        )
        .order_by(NutrientValue.nutrient)
    )
    return EquivalenceVersionView(
        id=row.id,
        equivalence_id=row.equivalence_id,
        revision=row.revision,
        created_at=row.created_at,
        name=row.name,
        preparation=row.preparation,
        reference_quantity=ReferenceQuantity(
            amount=row.reference_amount,
            unit=ReferenceUnit(row.reference_unit),
            household_description=row.household_description,
            household_mass_g=row.household_mass_g,
        ),
        blocks=_blocks(row),
        scaling=Scaling(row.scaling),
        composite_method=CompositeMethod(row.composite_method),
        source=EquivalenceSource(row.source),
        source_note=row.source_note,
        allergen_status=AllergenStatus(row.allergen_status),
        ingredients=[
            IngredientInput(
                equivalence_version_id=ingredient.ingredient_version_id,
                quantity=ingredient.quantity,
                oil=Oil(ingredient.oil) if ingredient.oil else None,
            )
            for ingredient in ingredients
        ],
        nutrients_per_100g={
            Nutrient(nutrient.nutrient): NutrientInput(
                amount=nutrient.amount, source=nutrient.source
            )
            for nutrient in nutrients
        },
    )


def _recipe_blocks(
    db: Session, account: AccountView, ident: UUID, ingredients: list[IngredientInput]
) -> BlockVector:
    ids = {ingredient.equivalence_version_id for ingredient in ingredients}
    versions = {
        version.id: version
        for version in db.scalars(
            select(EquivalenceVersion).where(
                EquivalenceVersion.user_id == account.id,
                EquivalenceVersion.id.in_(ids),
            )
        )
    }
    if ids - versions.keys():
        raise DomainError(ErrorCode.NOT_FOUND, "Ingredient equivalence version not found")
    if any(version.equivalence_id == ident for version in versions.values()):
        raise DomainError(ErrorCode.VALIDATION_ERROR, "A recipe cannot include its own equivalence")
    # Quantize each ingredient at engine precision, with headroom for extreme ratios.
    with localcontext(prec=60):
        blocks = add_vectors(
            *(
                scale_vector(
                    _blocks(versions[ingredient.equivalence_version_id]),
                    reference_quantity=versions[ingredient.equivalence_version_id].reference_amount,
                    consumed_quantity=ingredient.quantity,
                )
                for ingredient in ingredients
            )
        )
    return blocks


def _append(
    db: Session,
    account: AccountView,
    eq: Equivalence,
    command: EquivalenceInput,
    revision: int,
    route: str | None,
) -> EquivalenceView:
    blocks = (
        normalize_vector({str(block): amount for block, amount in command.blocks.items()})
        if command.blocks is not None
        else _recipe_blocks(db, account, eq.id, command.ingredients)
    )
    if any(amount is not None and amount >= MAX_AMOUNT for amount in blocks.values()):
        raise DomainError(ErrorCode.VALIDATION_ERROR, "Block total is outside the supported range")
    quantity = command.reference_quantity
    row = EquivalenceVersion(
        user_id=account.id,
        equivalence_id=eq.id,
        revision=revision,
        name=command.name,
        preparation=command.preparation,
        reference_amount=quantity.amount,
        reference_unit=quantity.unit,
        household_description=quantity.household_description,
        household_mass_g=quantity.household_mass_g,
        scaling=command.scaling,
        composite_method=command.composite_method,
        source=command.source,
        source_note=command.source_note,
        allergen_status=command.allergen_status,
        prot=blocks[Block.PROT],
        cho=blocks[Block.CHO],
        veg_a=blocks[Block.VEG_A],
        veg_b=blocks[Block.VEG_B],
        fat=blocks[Block.FAT],
        fruit=blocks[Block.FRUIT],
    )
    db.add(row)
    db.flush()
    db.add_all(
        CompositeIngredient(
            user_id=account.id,
            recipe_version_id=row.id,
            position=position,
            ingredient_version_id=ingredient.equivalence_version_id,
            quantity=ingredient.quantity,
            oil=ingredient.oil,
        )
        for position, ingredient in enumerate(command.ingredients)
    )
    db.add_all(
        NutrientValue(
            user_id=account.id,
            version_id=row.id,
            nutrient=key,
            amount=nutrient.amount,
            source=nutrient.source,
        )
        for key, nutrient in command.nutrients_per_100g.items()
    )
    db.add(Job(user_id=account.id, kind="embed", version_id=row.id))
    record_write(db, account.id, route, eq.id, row.id)
    return EquivalenceView(
        id=eq.id,
        archived_at=eq.archived_at,
        current_version=_version_view(
            db,
            account,
            row,
        ),
    )


def create_equivalence(
    db: Session, account: AccountView, command: EquivalenceInput, *, route: str | None = None
) -> EquivalenceView:
    with db.begin():
        eq = Equivalence(user_id=account.id)
        db.add(eq)
        db.flush()
        return _append(db, account, eq, command, 1, route)


def append_version(
    db: Session,
    account: AccountView,
    ident: UUID,
    command: EquivalenceRevisionInput,
    *,
    route: str | None = None,
) -> EquivalenceView:
    with db.begin():
        eq = _equivalence(db, account, ident, lock=True)
        if eq.archived_at is not None:
            raise DomainError(ErrorCode.CONFLICT, "Archived equivalences cannot be revised")
        current = _latest(db, account, eq.id)
        if command.base_revision != current.revision:
            raise DomainError(ErrorCode.CONFLICT, "The equivalence has a newer revision")
        return _append(db, account, eq, command, current.revision + 1, route)


def archive(db: Session, account: AccountView, ident: UUID, *, route: str | None = None) -> None:
    with db.begin():
        eq = _equivalence(db, account, ident, lock=True)
        if eq.archived_at is None:
            eq.archived_at = datetime.now(UTC)
            record_write(db, account.id, route, eq.id)


def get_equivalence(db: Session, account: AccountView, ident: UUID) -> EquivalenceView:
    with db.begin():
        eq = _equivalence(db, account, ident)
        return EquivalenceView(
            id=eq.id,
            archived_at=eq.archived_at,
            current_version=_version_view(db, account, _latest(db, account, eq.id)),
        )


def get_version(
    db: Session,
    account: AccountView,
    ident: UUID,
    version_id: UUID,
) -> EquivalenceVersionView:
    with db.begin():
        version = db.scalar(_versions(account, ident).where(EquivalenceVersion.id == version_id))
        if version is None:
            raise DomainError(ErrorCode.NOT_FOUND, "Equivalence version not found")
        return _version_view(db, account, version)


def list_versions(
    db: Session,
    account: AccountView,
    ident: UUID,
) -> list[EquivalenceVersionSummary]:
    with db.begin():
        _equivalence(db, account, ident)
        return [
            EquivalenceVersionSummary(
                id=row.id,
                revision=row.revision,
                created_at=row.created_at,
                name=row.name,
                preparation=row.preparation,
            )
            for row in db.scalars(_versions(account, ident))
        ]


def _current_equivalences(
    account: AccountView,
    *,
    include_archived: bool = False,
) -> Select[Equivalence, EquivalenceVersion]:
    latest = (
        select(
            EquivalenceVersion.equivalence_id,
            func.max(EquivalenceVersion.revision).label("revision"),
        )
        .where(EquivalenceVersion.user_id == account.id)
        .group_by(EquivalenceVersion.equivalence_id)
        .subquery()
    )
    stmt = (
        select(Equivalence, EquivalenceVersion)
        .join(
            EquivalenceVersion,
            and_(
                EquivalenceVersion.equivalence_id == Equivalence.id,
                EquivalenceVersion.user_id == Equivalence.user_id,
            ),
        )
        .join(
            latest,
            and_(
                EquivalenceVersion.equivalence_id == latest.c.equivalence_id,
                EquivalenceVersion.revision == latest.c.revision,
            ),
        )
        .where(Equivalence.user_id == account.id)
    )
    return stmt if include_archived else stmt.where(Equivalence.archived_at.is_(None))


def list_equivalences(
    db: Session, account: AccountView, *, include_archived: bool = False
) -> list[EquivalenceSummary]:
    with db.begin():
        stmt = _current_equivalences(account, include_archived=include_archived).order_by(
            EquivalenceVersion.name,
            Equivalence.id,
        )
        return [_summary(eq, row) for eq, row in db.execute(stmt)]


def _search(
    db: Session,
    account: AccountView,
    query: str,
    block: Block | None,
    limit: int,
    *,
    hybrid: bool = True,
) -> list[tuple[Equivalence, EquivalenceVersion]]:
    tsquery = func.plainto_tsquery(cast(SPANISH_SEARCH_CONFIG, REGCONFIG), query)
    document = EquivalenceVersion.search_document
    candidates = _current_equivalences(account)
    if block is not None:
        candidates = candidates.where(BLOCK_COLUMNS[block] > 0)
    window = max(25, limit)
    lexical = [
        (eq, row)
        for eq, row in db.execute(
            candidates.where(document.bool_op("@@")(tsquery))
            .order_by(
                func.ts_rank_cd(document, tsquery).desc(), EquivalenceVersion.name, Equivalence.id
            )
            .limit(window)
        )
    ]
    if not hybrid:
        return lexical[:limit]

    embedder = FakeEmbedder()
    vector = embedder.embed(query)
    if not any(vector):
        return lexical[:limit]
    distance = EquivalenceEmbedding.embedding.cosine_distance(vector)
    semantic = [
        (eq, row)
        for eq, row in db.execute(
            candidates.join(
                EquivalenceEmbedding,
                and_(
                    EquivalenceEmbedding.user_id == EquivalenceVersion.user_id,
                    EquivalenceEmbedding.version_id == EquivalenceVersion.id,
                ),
            )
            .where(
                EquivalenceEmbedding.model_id == embedder.model_id, distance <= 1 - MIN_SIMILARITY
            )
            .order_by(distance, EquivalenceVersion.name, Equivalence.id)
            .limit(window)
        )
    ]
    if not semantic:
        return lexical[:limit]

    # Reciprocal rank fusion with lexical-first ties, retaining candidates from either side.
    scores: dict[UUID, float] = {}
    rows: dict[UUID, tuple[Equivalence, EquivalenceVersion]] = {}
    for ranking in (lexical, semantic):
        for rank, (eq, row) in enumerate(ranking, 1):
            scores[row.id] = scores.get(row.id, 0) + 1 / (60 + rank)
            rows[row.id] = (eq, row)
    return [rows[ident] for ident in sorted(scores, key=scores.__getitem__, reverse=True)[:limit]]


def search_equivalences(
    db: Session,
    account: AccountView,
    query: str,
    block: Block | None = None,
    *,
    hybrid: bool = True,
) -> list[EquivalenceSummary]:
    with db.begin():
        return [
            _summary(eq, row) for eq, row in _search(db, account, query, block, 25, hybrid=hybrid)
        ]


def match_text(db: Session, account: AccountView, text: str, limit: int) -> list[UUID]:
    """Lexical matches for automatic classification in the caller's transaction."""
    return [row.id for _, row in _search(db, account, text, None, limit, hybrid=False)]


@dataclass(frozen=True, slots=True)
class CatalogEntry:
    """A current equivalence as the engine sees it, with what is known about its source."""

    ref: EquivalenceRef
    source: EquivalenceSource
    allergen_status: AllergenStatus


def current_catalog(db: Session, account: AccountView) -> list[CatalogEntry]:
    """Every current, unarchived version, by name, in the caller's transaction."""
    rows = [
        row
        for _, row in db.execute(
            _current_equivalences(account).order_by(EquivalenceVersion.name, Equivalence.id)
        )
    ]
    refs = load_refs(db, account, [row.id for row in rows])
    return [
        CatalogEntry(
            refs[row.id], EquivalenceSource(row.source), AllergenStatus(row.allergen_status)
        )
        for row in rows
    ]


def load_refs(db: Session, account: AccountView, ids: Iterable[UUID]) -> dict[UUID, EquivalenceRef]:
    """Pinned versions owned by the account. A missing or foreign ID is not found."""
    wanted = set(ids)
    if not wanted:
        return {}
    latest = (
        select(
            EquivalenceVersion.equivalence_id,
            func.max(EquivalenceVersion.revision).label("revision"),
        )
        .where(EquivalenceVersion.user_id == account.id)
        .group_by(EquivalenceVersion.equivalence_id)
        .subquery()
    )
    rows = db.execute(
        select(EquivalenceVersion, Equivalence.archived_at, latest.c.revision)
        .join(
            Equivalence,
            and_(
                Equivalence.id == EquivalenceVersion.equivalence_id,
                Equivalence.user_id == EquivalenceVersion.user_id,
            ),
        )
        .join(latest, latest.c.equivalence_id == EquivalenceVersion.equivalence_id)
        .where(EquivalenceVersion.user_id == account.id, EquivalenceVersion.id.in_(wanted))
    )
    added_oil = set(
        db.scalars(
            select(CompositeIngredient.recipe_version_id).where(
                CompositeIngredient.user_id == account.id,
                CompositeIngredient.recipe_version_id.in_(wanted),
                CompositeIngredient.oil == Oil.ADDED,
            )
        )
    )
    refs = {
        row.id: EquivalenceRef(
            version_id=row.id,
            equivalence_id=row.equivalence_id,
            revision=row.revision,
            name=row.name,
            preparation=row.preparation,
            reference_amount=row.reference_amount,
            reference_unit=ReferenceUnit(row.reference_unit),
            household_mass_g=row.household_mass_g,
            scaling=Scaling(row.scaling),
            composite_method=CompositeMethod(row.composite_method),
            blocks=_blocks(row),
            added_oil=row.id in added_oil,
            current=archived_at is None and row.revision == latest_revision,
        )
        for row, archived_at, latest_revision in rows
    }
    if wanted - refs.keys():
        raise DomainError(ErrorCode.NOT_FOUND, "Equivalence version not found")
    return refs
