"""Meal use cases: drafts, answers, confirmation, skips, edits, deletion and re-evaluation.

Each public function owns one transaction and takes the account, the command and the origin
(`pwa` or `mcp:<client>`), so the REST API and the MCP server share the same rules.
"""

import hashlib
import json
from collections.abc import Mapping, Sequence
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Literal
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

from pydantic import BaseModel
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from bitelens.accounts.schemas import AccountView
from bitelens.audit.service import record_write
from bitelens.engine import RULES_VERSION
from bitelens.engine.blocks import Block, BlockVector, normalize_vector, parse_block
from bitelens.equivalences.reference import EquivalenceRef
from bitelens.equivalences.schemas import ReferenceUnit
from bitelens.equivalences.service import load_refs, match_text
from bitelens.errors import DomainError, ErrorCode
from bitelens.jobs.queue import cancel_verdict_jobs
from bitelens.meals.context import SlotContext
from bitelens.meals.evaluation import (
    Evaluation,
    InvalidAnswerError,
    ItemOutcome,
    evaluate,
)
from bitelens.meals.models import (
    Answer,
    BlockResultRow,
    DaySnapshot,
    IdempotencyKey,
    Meal,
    MealDraft,
    MealItem,
    MealRevision,
    Verdict,
)
from bitelens.meals.models import Question as QuestionRow
from bitelens.meals.schemas import (
    PWA_ORIGIN,
    AnswersInput,
    BlocksItem,
    CopyDraftInput,
    DataSource,
    DraftInput,
    DraftState,
    DraftStatus,
    DraftView,
    EditDraftInput,
    EquivalenceItem,
    EvidenceType,
    FoodItem,
    ItemInput,
    ItemRole,
    MealStatus,
    MealView,
    QuantityInput,
    ReEvaluationMealView,
    ReEvaluationPreview,
    RevisionReason,
    SimulationInput,
    SimulationView,
    SkipInput,
    StoredAnswer,
    TextItem,
    VerdictState,
)
from bitelens.meals.views import (
    BLOCK_FIELDS,
    draft_view,
    evaluated_question_view,
    item_view,
    meal_view,
    resolution_view,
    result_view,
    revision_facts,
    row_result,
)
from bitelens.plans.models import MealSlot
from bitelens.plans.schemas import Variant
from bitelens.plans.service import (
    OnVariantChange,
    lock_account,
    resolve_day_variant,
    slot_targets,
    version_on,
    version_slots,
)
from bitelens.questions.policy import AnswerState
from bitelens.verdict.pending import MealMode
from bitelens.verdict.requests import request_verdict

DRAFT_TTL = timedelta(hours=24)
TEXT_CANDIDATES = 3
"""Top lexical matches kept for free text. More candidates mean more ambiguity questions."""


def local_today(account: AccountView) -> date:
    return datetime.now(ZoneInfo(account.profile.timezone)).date()


# Context: plan version, slot, variant and targets ----------------------------------------


def day_variant(db: Session, account: AccountView, day: date) -> tuple[Variant, bool]:
    """The day's variant and whether a record already froze it in a snapshot."""
    snapshot = db.get(DaySnapshot, (account.id, day))
    if snapshot is not None:
        return Variant(snapshot.variant), True
    return resolve_day_variant(db, account, day), False


def slot_context(
    db: Session, account: AccountView, day: date, slot_key: str, variant: Variant | None = None
) -> SlotContext:
    version = version_on(db, account, day)
    if version is None:
        raise DomainError(ErrorCode.NOT_FOUND, "No plan version covers this date", date="no_plan")
    slot = next(
        (row for row in version_slots(db, account, version.id) if row.key == slot_key), None
    )
    if slot is None:
        raise DomainError(
            ErrorCode.VALIDATION_ERROR, "The slot is not part of the plan", slot="not_in_plan"
        )
    if variant is None:
        variant, _ = day_variant(db, account, day)
    return SlotContext(version.id, slot, variant, slot_targets(db, account, slot.id, variant))


def _revision_context(
    db: Session, account: AccountView, revision: MealRevision, variant: Variant
) -> SlotContext:
    slot = db.scalars(
        select(MealSlot).where(MealSlot.user_id == account.id, MealSlot.id == revision.meal_slot_id)
    ).one()
    return SlotContext(
        revision.plan_version_id, slot, variant, slot_targets(db, account, slot.id, variant)
    )


def _freeze_day(db: Session, account: AccountView, day: date, context: SlotContext) -> None:
    if db.get(DaySnapshot, (account.id, day)) is None:
        db.add(
            DaySnapshot(
                user_id=account.id,
                local_date=day,
                variant=context.variant,
                plan_version_id=context.plan_version_id,
            )
        )


# Evaluation -------------------------------------------------------------------------------


def _candidates(
    db: Session, account: AccountView, items: Sequence[ItemInput]
) -> dict[int, list[UUID]]:
    return {
        position: match_text(db, account, item.text, TEXT_CANDIDATES)
        for position, item in enumerate(items)
        if isinstance(item, TextItem)
    }


def _refs(db: Session, account: AccountView, state: DraftState) -> dict[UUID, EquivalenceRef]:
    ids: set[UUID] = set()
    for item in [*state.items, *(answer.item for answer in state.answers.values())]:
        if isinstance(item, EquivalenceItem):
            ids.add(item.equivalence_version_id)
    for candidates in state.candidates.values():
        ids.update(candidates)
    return load_refs(db, account, ids)


def _evaluate(
    db: Session,
    account: AccountView,
    state: DraftState,
    context: SlotContext,
    *,
    mode: MealMode,
    confirmed: bool,
) -> Evaluation:
    try:
        evaluation = evaluate(
            state, _refs(db, account, state), context.targets, mode=mode, confirmed=confirmed
        )
    except InvalidAnswerError as exc:
        raise DomainError(ErrorCode.VALIDATION_ERROR, str(exc), question=exc.key) from None
    for question in evaluation.questions:
        state.question_ids.setdefault(question.key, uuid4())
    return evaluation


def _amounts_json(vector: BlockVector) -> dict[str, str | None]:
    return {block.value: None if value is None else str(value) for block, value in vector.items()}


# Drafts -----------------------------------------------------------------------------------


def _load_draft(db: Session, account: AccountView, ident: UUID, *, lock: bool = False) -> MealDraft:
    stmt = select(MealDraft).where(MealDraft.user_id == account.id, MealDraft.id == ident)
    row = db.scalar(stmt.with_for_update() if lock else stmt)
    if row is None:
        raise DomainError(ErrorCode.NOT_FOUND, "Draft not found", draft="not_found")
    return row


def _require_open(row: MealDraft) -> None:
    if row.status != DraftStatus.OPEN:
        raise DomainError(ErrorCode.CONFLICT, "The draft was already confirmed", draft="confirmed")
    if row.expires_at <= datetime.now(UTC):
        raise DomainError(ErrorCode.CONFLICT, "The draft expired", draft="expired")


def _new_draft(
    db: Session,
    account: AccountView,
    state: DraftState,
    context: SlotContext,
    *,
    day: date,
    mode: MealMode,
    evidence_type: EvidenceType,
    evidence_note: str | None,
    origin: str,
    route: str | None,
    base: Meal | None = None,
) -> DraftView:
    evaluation = _evaluate(db, account, state, context, mode=mode, confirmed=False)
    now = datetime.now(UTC)
    row = MealDraft(
        user_id=account.id,
        local_date=day,
        slot_key=context.slot.key,
        mode=mode,
        origin=origin,
        evidence_type=evidence_type,
        evidence_note=evidence_note,
        status=DraftStatus.OPEN,
        created_at=now,
        expires_at=now + DRAFT_TTL,
        base_meal_id=base.id if base else None,
        base_revision=base.current_revision if base else None,
        state=state.model_dump(mode="json"),
        blocks=_amounts_json(evaluation.blocks),
    )
    db.add(row)
    db.flush()
    record_write(db, account.id, route, row.id)
    return draft_view(row, state, context, evaluation, account)


def create_draft(
    db: Session,
    account: AccountView,
    command: DraftInput,
    *,
    origin: str = PWA_ORIGIN,
    route: str | None = None,
) -> DraftView:
    """Save a proposal at once, matched and evaluated. Commits no meal."""
    with db.begin():
        context = slot_context(db, account, command.date, command.slot)
        state = DraftState(
            items=command.items,
            added_oil=command.added_oil,
            candidates=_candidates(db, account, command.items),
        )
        return _new_draft(
            db,
            account,
            state,
            context,
            day=command.date,
            mode=command.mode,
            evidence_type=command.evidence_type,
            evidence_note=command.evidence_note,
            origin=origin,
            route=route,
        )


def _item_from_row(row: MealItem) -> ItemInput | None:
    """The item to log again: the equivalence and quantity used, or the block counts."""
    if row.role == ItemRole.ADDED_OIL:
        return None
    if (
        row.equivalence_version_id is not None
        and row.quantity_amount is not None
        and row.quantity_unit is not None
    ):
        return EquivalenceItem(
            kind="equivalence",
            equivalence_version_id=row.equivalence_version_id,
            quantity=QuantityInput(
                amount=row.quantity_amount, unit=ReferenceUnit(row.quantity_unit)
            ),
        )
    if row.kind == "blocks":
        return BlocksItem(
            kind="blocks",
            label=row.text[:200] if row.text else None,
            blocks={block: getattr(row, field) for block, field in BLOCK_FIELDS.items()},
        )
    if row.text:
        return TextItem(kind="text", text=row.text)
    return None


def copy_draft(
    db: Session,
    account: AccountView,
    command: CopyDraftInput,
    *,
    origin: str = PWA_ORIGIN,
    route: str | None = None,
) -> DraftView:
    """Same as yesterday: a draft for today from the source date's confirmed meal.

    Copies items only. Answers, oil, amounts eaten and the verdict are asked or computed again
    under today's plan version and variant.
    """
    source_date = command.source_date or command.date - timedelta(days=1)
    with db.begin():
        meal = db.scalar(
            select(Meal).where(
                Meal.user_id == account.id,
                Meal.local_date == source_date,
                Meal.slot_key == command.slot,
                Meal.status == MealStatus.CONFIRMED,
            )
        )
        if meal is None:
            raise DomainError(
                ErrorCode.NOT_FOUND,
                "No confirmed meal for this slot on the source date",
                source_date="no_meal",
            )
        revision = _revision(db, account, meal, meal.current_revision)
        rows = db.scalars(
            select(MealItem)
            .where(MealItem.user_id == account.id, MealItem.revision_id == revision.id)
            .order_by(MealItem.position)
        )
        items = [item for row in rows if (item := _item_from_row(row)) is not None]
        if not items:
            raise DomainError(
                ErrorCode.NOT_FOUND, "The source meal has no items to copy", source_date="no_items"
            )
        context = slot_context(db, account, command.date, command.slot)
        state = DraftState(items=items, candidates=_candidates(db, account, items))
        return _new_draft(
            db,
            account,
            state,
            context,
            day=command.date,
            mode=MealMode.CONSUMED,
            evidence_type=EvidenceType.COPIED,
            evidence_note=None,
            origin=origin,
            route=route,
        )


def create_edit_draft(
    db: Session,
    account: AccountView,
    meal_id: UUID,
    command: EditDraftInput,
    *,
    origin: str = PWA_ORIGIN,
    route: str | None = None,
) -> DraftView:
    """A draft that becomes the meal's next revision. Without items it copies the base revision
    with its answers and manual blocks, so answered questions are not asked again."""
    with db.begin():
        meal = _load_meal(db, account, meal_id)
        _require_base(meal, command.base_revision)
        if command.items is None:
            revision = _revision(db, account, meal, meal.current_revision)
            if revision.state is None:
                raise DomainError(
                    ErrorCode.VALIDATION_ERROR,
                    "A skipped meal has no items to copy",
                    items="required",
                )
            state = DraftState.model_validate(revision.state)
            state.question_ids = {}
            if command.added_oil is not None:
                state.added_oil = command.added_oil
        else:
            state = DraftState(
                items=command.items,
                added_oil=command.added_oil,
                candidates=_candidates(db, account, command.items),
            )
        context = slot_context(db, account, meal.local_date, meal.slot_key)
        return _new_draft(
            db,
            account,
            state,
            context,
            day=meal.local_date,
            mode=MealMode.CONSUMED,
            evidence_type=command.evidence_type,
            evidence_note=command.evidence_note,
            origin=origin,
            route=route,
            base=meal,
        )


def get_draft(db: Session, account: AccountView, ident: UUID) -> DraftView:
    with db.begin():
        row = _load_draft(db, account, ident)
        state = DraftState.model_validate(row.state)
        context = slot_context(db, account, row.local_date, row.slot_key)
        evaluation = _evaluate(
            db, account, state, context, mode=MealMode(row.mode), confirmed=False
        )
        return draft_view(row, state, context, evaluation, account)


def _manual_blocks(raw: Mapping[Block | Literal["VEG_C"], Decimal]) -> dict[Block, Decimal]:
    keys = {parse_block(str(code)) for code in raw}
    vector = normalize_vector({str(code): value for code, value in raw.items()})
    return {block: value for block, value in vector.items() if block in keys and value is not None}


def answer_questions(
    db: Session,
    account: AccountView,
    ident: UUID,
    command: AnswersInput,
    *,
    origin: str = PWA_ORIGIN,
    route: str | None = None,
) -> DraftView:
    """Record answers, `unknown` included, and manual block totals, then evaluate again."""
    with db.begin():
        row = _load_draft(db, account, ident, lock=True)
        _require_open(row)
        state = DraftState.model_validate(row.state)
        context = slot_context(db, account, row.local_date, row.slot_key)
        mode = MealMode(row.mode)
        shown = {
            state.question_ids[question.key]: question.key
            for question in _evaluate(
                db, account, state, context, mode=mode, confirmed=False
            ).questions
        }
        for answer in command.answers:
            key = shown.get(answer.question_id)
            if key is None:
                raise DomainError(ErrorCode.NOT_FOUND, "Question not found", question="not_found")
            state.answers[key] = StoredAnswer(
                state=answer.state,
                text=answer.text,
                item=answer.item,
                consumed_fraction=answer.consumed_fraction,
                seq=state.next_seq,
            )
            state.next_seq += 1
            if answer.state is not AnswerState.UNKNOWN and key in state.manual_resolves:
                state.manual_resolves.remove(key)
        if command.manual_blocks is not None:
            state.manual_blocks = _manual_blocks(command.manual_blocks)
            if not state.manual_blocks:
                state.manual_resolves = []
        for question_id in command.resolve_question_ids:
            key = shown.get(question_id)
            if key is None:
                raise DomainError(ErrorCode.NOT_FOUND, "Question not found", question="not_found")
            if key not in state.manual_resolves:
                state.manual_resolves.append(key)
        evaluation = _evaluate(db, account, state, context, mode=mode, confirmed=False)
        row.state = state.model_dump(mode="json")
        row.blocks = _amounts_json(evaluation.blocks)
        record_write(db, account.id, route, row.id)
        return draft_view(row, state, context, evaluation, account)


# Idempotency ------------------------------------------------------------------------------


def _request_hash(operation: str, *parts: str) -> str:
    return hashlib.sha256(json.dumps([operation, *parts]).encode()).hexdigest()


def _replay(
    db: Session, account: AccountView, key: str, operation: str, request_hash: str
) -> MealView | None:
    row = db.get(IdempotencyKey, (account.id, key))
    if row is None:
        return None
    if row.operation != operation or row.request_hash != request_hash:
        raise DomainError(
            ErrorCode.CONFLICT,
            "This idempotency key was used for a different request",
            idempotency_key="reused",
        )
    return MealView.model_validate(row.response)


def _remember(
    db: Session, account: AccountView, key: str, operation: str, request_hash: str, view: BaseModel
) -> None:
    db.add(
        IdempotencyKey(
            user_id=account.id,
            key=key,
            operation=operation,
            request_hash=request_hash,
            response=view.model_dump(mode="json"),
        )
    )


# Meals and revisions ----------------------------------------------------------------------


def _load_meal(db: Session, account: AccountView, ident: UUID, *, lock: bool = False) -> Meal:
    stmt = select(Meal).where(Meal.user_id == account.id, Meal.id == ident)
    meal = db.scalar(stmt.with_for_update() if lock else stmt)
    if meal is None:
        raise DomainError(ErrorCode.NOT_FOUND, "Meal not found", meal="not_found")
    return meal


def _require_base(meal: Meal, base_revision: int | None) -> None:
    if meal.status == MealStatus.DELETED:
        raise DomainError(ErrorCode.CONFLICT, "A deleted meal cannot be edited", meal="deleted")
    if base_revision != meal.current_revision:
        raise DomainError(
            ErrorCode.CONFLICT,
            "The meal has a newer revision",
            base_revision=f"Current revision is {meal.current_revision}",
        )


def _revision(db: Session, account: AccountView, meal: Meal, number: int) -> MealRevision:
    return db.scalars(
        select(MealRevision).where(
            MealRevision.user_id == account.id,
            MealRevision.meal_id == meal.id,
            MealRevision.revision == number,
        )
    ).one()


def _active_meal(db: Session, account: AccountView, day: date, slot_key: str) -> Meal | None:
    return db.scalar(
        select(Meal)
        .where(
            Meal.user_id == account.id,
            Meal.local_date == day,
            Meal.slot_key == slot_key,
            Meal.status != MealStatus.DELETED,
        )
        .with_for_update()
    )


def _require_past_or_today(account: AccountView, day: date, today: date | None) -> None:
    if day > (today or local_today(account)):
        raise DomainError(
            ErrorCode.VALIDATION_ERROR, "Meals cannot be recorded for a future date", date="future"
        )


def _item_row(
    account: AccountView, revision: MealRevision, position: int, outcome: ItemOutcome, *, oil: bool
) -> MealItem:
    item = outcome.effective
    quantity = item.quantity if isinstance(item, (EquivalenceItem, TextItem)) else None
    original = outcome.original
    text = (
        original.text
        if isinstance(original, TextItem)
        else original.label
        if isinstance(original, BlocksItem)
        else None
    )
    return MealItem(
        user_id=account.id,
        revision_id=revision.id,
        position=position,
        kind=item.kind,
        role=ItemRole.ADDED_OIL if oil else item.role,
        text=text,
        equivalence_version_id=outcome.equivalence.version_id if outcome.equivalence else None,
        quantity_amount=quantity.amount if quantity else None,
        quantity_unit=quantity.unit if quantity else None,
        consumed_fraction=outcome.consumed_fraction,
        evidence=item.evidence if isinstance(item, FoodItem) else None,
        **{field: outcome.blocks[block] for block, field in BLOCK_FIELDS.items()},
    )


def _write_revision(
    db: Session,
    account: AccountView,
    meal: Meal,
    *,
    number: int,
    reason: RevisionReason,
    context: SlotContext,
    origin: str,
    mode: MealMode,
    evidence_type: EvidenceType | None,
    evidence_note: str | None,
    draft_id: UUID | None,
    state: DraftState | None,
    evaluation: Evaluation | None,
) -> MealRevision:
    """Write an immutable revision with its items, questions, answers, facts and verdict."""
    if evaluation is None:
        data_source = DataSource.NONE
    elif evaluation.manual_blocks:
        data_source = DataSource.MANUAL_BLOCKS
    else:
        data_source = DataSource.ITEMS
    revision = MealRevision(
        user_id=account.id,
        meal_id=meal.id,
        revision=number,
        reason=reason,
        mode=mode,
        data_source=data_source,
        evidence_type=evidence_type,
        evidence_note=evidence_note,
        plan_version_id=context.plan_version_id,
        meal_slot_id=context.slot.id,
        variant=context.variant,
        rules_version=RULES_VERSION,
        actor_id=account.id,
        origin=origin,
        draft_id=draft_id,
        state=state.model_dump(mode="json") if state is not None else None,
    )
    db.add(revision)
    db.flush()
    if evaluation is None or state is None:
        return revision
    db.add_all(
        _item_row(account, revision, position, outcome, oil=False)
        for position, outcome in enumerate(evaluation.items)
    )
    if evaluation.oil_item is not None:
        db.add(_item_row(account, revision, len(evaluation.items), evaluation.oil_item, oil=True))
    answers: list[Answer] = []
    for question in evaluation.questions:
        row = QuestionRow(
            id=uuid4(),
            user_id=account.id,
            revision_id=revision.id,
            key=question.key,
            code=question.code,
            item_position=question.item_position,
            affected_blocks=list(question.affected),
            blocking=question.blocking,
            answer_state=question.answer_state,
            answer_text=question.answer_text,
            resolution_kind=question.resolution,
        )
        resolution = resolution_view(question, account.id, number)
        if resolution is not None:
            row.covered_blocks = list(resolution.covered_blocks)
            row.resolution_revision = resolution.meal_revision
            row.resolution_actor_id = resolution.actor_id
        db.add(row)
        if (answer := state.answers.get(question.key)) is not None:
            answers.append(
                Answer(
                    user_id=account.id,
                    question_id=row.id,
                    state=answer.state,
                    text=answer.text,
                    item=answer.item.model_dump(mode="json") if answer.item else None,
                    consumed_fraction=answer.consumed_fraction,
                    actor_id=account.id,
                    origin=origin,
                )
            )
    # Without ORM relationships, the unit of work does not order the two tables.
    db.flush()
    db.add_all(answers)
    db.add_all(
        BlockResultRow(
            user_id=account.id,
            revision_id=revision.id,
            block=result.block,
            target_min=result.target.minimum if result.target else None,
            target_max=result.target.maximum if result.target else None,
            target_weight=result.target.weight if result.target else None,
            observed=result.observed,
            state=result.state,
            deficit=result.deficit,
            excess=result.excess,
            rules_version=RULES_VERSION,
        )
        for result in evaluation.results
    )
    state_value = VerdictState.PENDING if evaluation.reasons else VerdictState.COMPUTING
    db.add(
        Verdict(
            user_id=account.id,
            revision_id=revision.id,
            state=state_value,
            reasons=list(evaluation.reasons),
            rules_version=RULES_VERSION,
        )
    )
    if state_value is VerdictState.COMPUTING:
        request_verdict(db, account.id, revision.id)
    return revision


def confirm_draft(
    db: Session,
    account: AccountView,
    ident: UUID,
    *,
    idempotency_key: str,
    origin: str = PWA_ORIGIN,
    route: str | None = None,
    today: date | None = None,
) -> MealView:
    """Save a consumed draft as a new meal or as the next revision of the meal it edits.

    The server evaluates the draft again with the day's variant. A repeated key with the same
    draft returns the stored result; the same key for another request is a conflict.
    """
    operation = "confirm_draft"
    request_hash = _request_hash(operation, str(ident))
    with db.begin():
        # The account lock also orders confirmations against plan activation (S02-08).
        lock_account(db, account)
        stored = _replay(db, account, idempotency_key, operation, request_hash)
        if stored is not None:
            return stored
        row = _load_draft(db, account, ident, lock=True)
        _require_open(row)
        if row.mode == MealMode.BEFORE_EATING:
            raise DomainError(
                ErrorCode.CONFLICT,
                "A before-eating draft is a preview and is never recorded",
                draft="preview",
            )
        _require_past_or_today(account, row.local_date, today)
        if row.base_meal_id is None:
            if _active_meal(db, account, row.local_date, row.slot_key) is not None:
                raise DomainError(
                    ErrorCode.CONFLICT,
                    "This slot already has a meal. Edit it instead",
                    slot="taken",
                )
            meal = Meal(
                user_id=account.id,
                local_date=row.local_date,
                slot_key=row.slot_key,
                timezone=account.profile.timezone,
                status=MealStatus.CONFIRMED,
                current_revision=1,
                origin=row.origin,
            )
            db.add(meal)
            db.flush()
            number, reason = 1, RevisionReason.CONFIRM
        else:
            meal = _load_meal(db, account, row.base_meal_id, lock=True)
            _require_base(meal, row.base_revision)
            number, reason = meal.current_revision + 1, RevisionReason.EDIT
            meal.status = MealStatus.CONFIRMED
            meal.current_revision = number
            meal.updated_at = datetime.now(UTC)
        context = slot_context(db, account, row.local_date, row.slot_key)
        _freeze_day(db, account, row.local_date, context)
        state = DraftState.model_validate(row.state)
        evaluation = _evaluate(db, account, state, context, mode=MealMode.CONSUMED, confirmed=True)
        revision = _write_revision(
            db,
            account,
            meal,
            number=number,
            reason=reason,
            context=context,
            origin=origin,
            mode=MealMode.CONSUMED,
            evidence_type=EvidenceType(row.evidence_type),
            evidence_note=row.evidence_note,
            draft_id=row.id,
            state=state,
            evaluation=evaluation,
        )
        row.status = DraftStatus.CONFIRMED
        row.meal_id = meal.id
        db.flush()
        view = meal_view(db, account, meal)
        _remember(db, account, idempotency_key, operation, request_hash, view)
        record_write(db, account.id, route, meal.id, revision.id, row.id)
        return view


def skip_meal(
    db: Session,
    account: AccountView,
    command: SkipInput,
    *,
    idempotency_key: str,
    origin: str = PWA_ORIGIN,
    route: str | None = None,
    today: date | None = None,
) -> MealView:
    """Record that the slot's meal was not eaten. It counts toward coverage, not adherence."""
    operation = "skip_meal"
    request_hash = _request_hash(operation, command.date.isoformat(), command.slot)
    with db.begin():
        lock_account(db, account)
        stored = _replay(db, account, idempotency_key, operation, request_hash)
        if stored is not None:
            return stored
        _require_past_or_today(account, command.date, today)
        context = slot_context(db, account, command.date, command.slot)
        meal = _active_meal(db, account, command.date, command.slot)
        if meal is not None and meal.status != MealStatus.SKIPPED:
            raise DomainError(
                ErrorCode.CONFLICT, "This slot already has a confirmed meal", slot="taken"
            )
        if meal is None:
            meal = Meal(
                user_id=account.id,
                local_date=command.date,
                slot_key=command.slot,
                timezone=account.profile.timezone,
                status=MealStatus.SKIPPED,
                current_revision=1,
                origin=origin,
            )
            db.add(meal)
            db.flush()
            _freeze_day(db, account, command.date, context)
            revision = _write_revision(
                db,
                account,
                meal,
                number=1,
                reason=RevisionReason.SKIP,
                context=context,
                origin=origin,
                mode=MealMode.CONSUMED,
                evidence_type=None,
                evidence_note=None,
                draft_id=None,
                state=None,
                evaluation=None,
            )
            record_write(db, account.id, route, meal.id, revision.id)
        view = meal_view(db, account, meal)
        _remember(db, account, idempotency_key, operation, request_hash, view)
        return view


def delete_meal(
    db: Session, account: AccountView, ident: UUID, *, route: str | None = None
) -> None:
    """Mark the meal deleted. Its revisions stay for history and the slot is free again."""
    with db.begin():
        meal = _load_meal(db, account, ident, lock=True)
        if meal.status != MealStatus.DELETED:
            revisions = select(MealRevision.id).where(
                MealRevision.user_id == account.id,
                MealRevision.meal_id == meal.id,
            )
            cancel_verdict_jobs(db, account.id, revisions)
            db.execute(
                update(Verdict)
                .where(
                    Verdict.user_id == account.id,
                    Verdict.revision_id.in_(revisions),
                    Verdict.state == VerdictState.COMPUTING,
                )
                .values(state=VerdictState.STALE)
            )
            meal.status = MealStatus.DELETED
            meal.updated_at = datetime.now(UTC)
            record_write(db, account.id, route, meal.id)


def retry_verdict(
    db: Session,
    account: AccountView,
    ident: UUID,
    *,
    route: str | None = None,
) -> MealView:
    with db.begin():
        meal = _load_meal(db, account, ident, lock=True)
        if meal.status != MealStatus.CONFIRMED:
            raise DomainError(ErrorCode.CONFLICT, "Only confirmed meals can be judged")
        verdict = db.scalar(
            select(Verdict)
            .join(
                MealRevision,
                (MealRevision.user_id == Verdict.user_id)
                & (MealRevision.id == Verdict.revision_id),
            )
            .where(
                Verdict.user_id == account.id,
                MealRevision.meal_id == meal.id,
                MealRevision.revision == meal.current_revision,
            )
        )
        if verdict is None or verdict.state not in {VerdictState.FAILED, VerdictState.COMPUTING}:
            raise DomainError(ErrorCode.CONFLICT, "Only a failed verdict can be retried")
        if verdict.state == VerdictState.FAILED:
            verdict.state = VerdictState.COMPUTING
            verdict.error_class = None
            verdict.model_id = None
            verdict.prompt_version = None
            verdict.model_call_id = None
            verdict.input_snapshot = None
            request_verdict(db, account.id, verdict.revision_id)
            record_write(db, account.id, route, meal.id, verdict.revision_id)
        return meal_view(db, account, meal)


def get_meal(db: Session, account: AccountView, ident: UUID) -> MealView:
    with db.begin():
        return meal_view(db, account, _load_meal(db, account, ident))


def has_records(db: Session, account: AccountView, day: date) -> bool:
    """Confirmed or skipped meals on a date. Supplies the plan rule that a new version takes
    effect tomorrow when today already has records."""
    return (
        db.scalar(
            select(Meal.id)
            .where(
                Meal.user_id == account.id,
                Meal.local_date == day,
                Meal.status != MealStatus.DELETED,
            )
            .limit(1)
        )
        is not None
    )


# Simulations ------------------------------------------------------------------------------


def simulate(db: Session, account: AccountView, command: SimulationInput) -> SimulationView:
    """Per-block difference of a served plate against the slot target. Saves nothing."""
    with db.begin():
        context = slot_context(db, account, command.date, command.slot)
        state = DraftState(
            items=command.items,
            added_oil=command.added_oil,
            candidates=_candidates(db, account, command.items),
        )
        evaluation = _evaluate(
            db, account, state, context, mode=MealMode.BEFORE_EATING, confirmed=False
        )
        return SimulationView(
            date=command.date,
            slot=context.slot.key,
            plan_version_id=context.plan_version_id,
            variant=context.variant,
            rules_version=RULES_VERSION,
            items=[item_view(outcome) for outcome in evaluation.items],
            blocks=evaluation.blocks,
            comparison=[result_view(result) for result in evaluation.results],
            questions=[
                evaluated_question_view(question, state.question_ids[question.key], account.id)
                for question in evaluation.questions
            ],
            pending_reasons=list(evaluation.reasons),
        )


# Variant changes --------------------------------------------------------------------------


def _confirmed_meals(db: Session, account: AccountView, day: date) -> list[Meal]:
    return list(
        db.scalars(
            select(Meal)
            .where(
                Meal.user_id == account.id,
                Meal.local_date == day,
                Meal.status == MealStatus.CONFIRMED,
            )
            .order_by(Meal.slot_key)
            .with_for_update()
        )
    )


def _re_evaluate(
    db: Session, account: AccountView, meal: Meal, variant: Variant, origin: str
) -> tuple[MealRevision, Evaluation, SlotContext]:
    current = _revision(db, account, meal, meal.current_revision)
    state = DraftState.model_validate(current.state)
    context = _revision_context(db, account, current, variant)
    evaluation = _evaluate(db, account, state, context, mode=MealMode(current.mode), confirmed=True)
    return current, evaluation, context


def re_evaluation_preview(
    db: Session, account: AccountView, day: date, variant: Variant
) -> ReEvaluationPreview:
    """What the day's confirmed meals would show under another variant. Saves nothing."""
    with db.begin():
        current_variant, _ = day_variant(db, account, day)
        meals = []
        for meal in _confirmed_meals(db, account, day):
            current, evaluation, _ = _re_evaluate(db, account, meal, variant, PWA_ORIGIN)
            facts = revision_facts(db, account, [current.id])
            meals.append(
                ReEvaluationMealView(
                    meal_id=meal.id,
                    slot=meal.slot_key,
                    current_variant=Variant(current.variant),
                    current=[
                        result_view(row_result(row)) for row in facts.results.get(current.id, [])
                    ],
                    proposed=[result_view(result) for result in evaluation.results],
                )
            )
        return ReEvaluationPreview(
            date=day, current_variant=current_variant, proposed_variant=variant, meals=meals
        )


def variant_change_hook(
    *, confirmed: bool, origin: str = PWA_ORIGIN, route: str | None = None
) -> OnVariantChange:
    """Hook for the day override write. A day whose records froze another variant needs an
    explicit re-evaluation, which appends a revision to each confirmed meal."""

    def on_change(db: Session, account: AccountView, day: date, old: Variant, new: Variant) -> None:
        snapshot = db.get(DaySnapshot, (account.id, day))
        if snapshot is None or snapshot.variant == new:
            return
        meals = _confirmed_meals(db, account, day)
        if meals and not confirmed:
            raise DomainError(
                ErrorCode.CONFLICT,
                "This day has confirmed meals. Review the re-evaluation and confirm it",
                re_evaluate="required",
            )
        snapshot.variant = new
        snapshot.updated_at = datetime.now(UTC)
        affected: list[UUID] = []
        for meal in meals:
            current, evaluation, context = _re_evaluate(db, account, meal, new, origin)
            number = meal.current_revision + 1
            revision = _write_revision(
                db,
                account,
                meal,
                number=number,
                reason=RevisionReason.RE_EVALUATION,
                context=context,
                origin=origin,
                mode=MealMode(current.mode),
                evidence_type=EvidenceType(current.evidence_type)
                if current.evidence_type
                else None,
                evidence_note=current.evidence_note,
                draft_id=None,
                state=DraftState.model_validate(current.state),
                evaluation=evaluation,
            )
            meal.current_revision = number
            meal.updated_at = datetime.now(UTC)
            affected.extend((meal.id, revision.id))
        if affected:
            record_write(db, account.id, route, *affected)

    return on_change
