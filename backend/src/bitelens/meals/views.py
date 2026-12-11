"""Views of drafts, evaluations and stored revisions."""

from collections import defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from bitelens.accounts.schemas import AccountView
from bitelens.engine import RULES_VERSION
from bitelens.engine.blocks import Amount, Block
from bitelens.engine.difference import BlockResult, BlockState, Target
from bitelens.equivalences.reference import EquivalenceRef
from bitelens.equivalences.schemas import ReferenceUnit
from bitelens.meals.context import SlotContext
from bitelens.meals.evaluation import Evaluation, ItemOutcome, Question
from bitelens.meals.models import BlockResultRow, Meal, MealDraft, MealItem, MealRevision, Verdict
from bitelens.meals.models import Question as QuestionRow
from bitelens.meals.schemas import (
    BlockResultView,
    DataSource,
    DraftItemView,
    DraftState,
    DraftStatus,
    DraftView,
    EquivalenceUsedView,
    EvidenceType,
    ItemRole,
    MealStatus,
    MealView,
    QuantityEvidence,
    QuantityView,
    QuestionView,
    ResolutionView,
    RevisionItemView,
    RevisionReason,
    RevisionView,
    TargetView,
    VerdictState,
    VerdictView,
)
from bitelens.plans.schemas import Variant
from bitelens.questions.policy import AnswerState, QuestionCode, ResolutionKind
from bitelens.verdict.pending import MealMode, PendingReason

BLOCK_FIELDS = {
    Block.PROT: "prot",
    Block.CHO: "cho",
    Block.VEG_A: "veg_a",
    Block.VEG_B: "veg_b",
    Block.FAT: "fat",
    Block.FRUIT: "fruit",
}


def target_view(target: Target | None) -> TargetView | None:
    if target is None:
        return None
    return TargetView(min=target.minimum, max=target.maximum, weight=target.weight)


def result_view(result: BlockResult) -> BlockResultView:
    return BlockResultView(
        block=result.block,
        target=target_view(result.target),
        observed=result.observed,
        state=result.state,
        deficit=result.deficit,
        excess=result.excess,
    )


def ref_view(ref: EquivalenceRef) -> EquivalenceUsedView:
    return EquivalenceUsedView(
        version_id=ref.version_id,
        equivalence_id=ref.equivalence_id,
        revision=ref.revision,
        name=ref.name,
        preparation=ref.preparation,
        reference_amount=ref.reference_amount,
        reference_unit=ref.reference_unit,
        scaling=ref.scaling,
        composite_method=ref.composite_method,
        current=ref.current,
    )


def item_view(outcome: ItemOutcome) -> DraftItemView:
    return DraftItemView(
        position=outcome.position,
        input=outcome.original,
        effective=outcome.effective,
        equivalence=ref_view(outcome.equivalence) if outcome.equivalence else None,
        candidates=[ref_view(ref) for ref in outcome.candidates],
        consumed_fraction=outcome.consumed_fraction,
        proposed_blocks=outcome.proposed,
        blocks=outcome.blocks,
    )


def resolution_view(
    question: Question, actor_id: UUID, meal_revision: int | None
) -> ResolutionView | None:
    if question.resolution is None:
        return None
    manual = question.resolution is ResolutionKind.MANUAL_BLOCKS
    return ResolutionView(
        kind=question.resolution,
        covered_blocks=list(question.covered_blocks if manual else question.affected),
        meal_revision=meal_revision if manual else None,
        actor_id=actor_id,
    )


def evaluated_question_view(
    question: Question, ident: UUID, actor_id: UUID, meal_revision: int | None = None
) -> QuestionView:
    return QuestionView(
        id=ident,
        key=question.key,
        code=question.code,
        item_position=question.item_position,
        affected_blocks=list(question.affected),
        blocking=question.blocking,
        answer_state=question.answer_state,
        answer_text=question.answer_text,
        resolution=resolution_view(question, actor_id, meal_revision),
    )


def draft_view(
    row: MealDraft,
    state: DraftState,
    context: SlotContext,
    evaluation: Evaluation,
    account: AccountView,
) -> DraftView:
    mode = MealMode(row.mode)
    return DraftView(
        id=row.id,
        label="preview" if mode is MealMode.BEFORE_EATING else "draft",
        status=DraftStatus(row.status),
        date=row.local_date,
        slot=row.slot_key,
        mode=mode,
        origin=row.origin,
        evidence_type=EvidenceType(row.evidence_type),
        evidence_note=row.evidence_note,
        created_at=row.created_at,
        expires_at=row.expires_at,
        base_meal_id=row.base_meal_id,
        base_revision=row.base_revision,
        meal_id=row.meal_id,
        plan_version_id=context.plan_version_id,
        variant=context.variant,
        rules_version=RULES_VERSION,
        added_oil=state.added_oil,
        items=[item_view(outcome) for outcome in evaluation.items],
        added_oil_item=item_view(evaluation.oil_item) if evaluation.oil_item else None,
        manual_blocks=dict(evaluation.manual_blocks),
        blocks=evaluation.blocks,
        comparison=[result_view(result) for result in evaluation.results],
        questions=[
            evaluated_question_view(question, state.question_ids[question.key], account.id)
            for question in evaluation.questions
        ],
        pending_reasons=list(evaluation.reasons),
    )


def _row_target(row: BlockResultRow) -> Target | None:
    if row.target_min is None or row.target_max is None or row.target_weight is None:
        return None
    return Target(row.target_min, row.target_max, row.target_weight)


def row_result(row: BlockResultRow) -> BlockResult:
    return BlockResult(
        block=Block(row.block),
        target=_row_target(row),
        observed=row.observed,
        state=BlockState(row.state),
        deficit=row.deficit,
        excess=row.excess,
    )


def _grouped[T](rows: Iterable[T], key: str) -> dict[UUID, list[T]]:
    groups: dict[UUID, list[T]] = defaultdict(list)
    for row in rows:
        groups[getattr(row, key)].append(row)
    return groups


@dataclass(frozen=True, slots=True)
class RevisionFacts:
    results: dict[UUID, list[BlockResultRow]]
    questions: dict[UUID, list[QuestionRow]]
    verdicts: dict[UUID, Verdict]
    items: dict[UUID, list[MealItem]]


def revision_facts(db: Session, account: AccountView, ids: Sequence[UUID]) -> RevisionFacts:
    order = {block.value: index for index, block in enumerate(Block)}
    results = _grouped(
        db.scalars(
            select(BlockResultRow).where(
                BlockResultRow.user_id == account.id, BlockResultRow.revision_id.in_(ids)
            )
        ),
        "revision_id",
    )
    for rows in results.values():
        rows.sort(key=lambda row: order[row.block])
    questions = _grouped(
        db.scalars(
            select(QuestionRow)
            .where(QuestionRow.user_id == account.id, QuestionRow.revision_id.in_(ids))
            .order_by(QuestionRow.item_position.asc().nulls_last(), QuestionRow.key)
        ),
        "revision_id",
    )
    verdicts = {
        row.revision_id: row
        for row in db.scalars(
            select(Verdict).where(Verdict.user_id == account.id, Verdict.revision_id.in_(ids))
        )
    }
    items = _grouped(
        db.scalars(
            select(MealItem)
            .where(MealItem.user_id == account.id, MealItem.revision_id.in_(ids))
            .order_by(MealItem.position)
        ),
        "revision_id",
    )
    return RevisionFacts(results, questions, verdicts, items)


def question_view(row: QuestionRow) -> QuestionView:
    resolution = None
    if row.resolution_kind is not None and row.resolution_actor_id is not None:
        resolution = ResolutionView(
            kind=ResolutionKind(row.resolution_kind),
            covered_blocks=[Block(block) for block in row.covered_blocks or []],
            meal_revision=row.resolution_revision,
            actor_id=row.resolution_actor_id,
        )
    return QuestionView(
        id=row.id,
        key=row.key,
        code=QuestionCode(row.code),
        item_position=row.item_position,
        affected_blocks=[Block(block) for block in row.affected_blocks],
        blocking=row.blocking,
        answer_state=AnswerState(row.answer_state),
        answer_text=row.answer_text,
        resolution=resolution,
    )


def verdict_view(row: Verdict | None) -> VerdictView | None:
    if row is None:
        return None
    return VerdictView(
        state=VerdictState(row.state),
        reasons=[PendingReason(reason) for reason in row.reasons],
        explanation=row.explanation,
        error_class=row.error_class,
        prompt_version=row.prompt_version,
        model_id=row.model_id,
        rules_version=row.rules_version,
    )


def _amounts(row: MealItem) -> dict[Block, Amount]:
    return {block: getattr(row, field) for block, field in BLOCK_FIELDS.items()}


def revision_view(revision: MealRevision, facts: RevisionFacts) -> RevisionView:
    results = [row_result(row) for row in facts.results.get(revision.id, [])]
    return RevisionView(
        revision=revision.revision,
        reason=RevisionReason(revision.reason),
        created_at=revision.created_at,
        mode=MealMode(revision.mode),
        data_source=DataSource(revision.data_source),
        evidence_type=EvidenceType(revision.evidence_type) if revision.evidence_type else None,
        evidence_note=revision.evidence_note,
        plan_version_id=revision.plan_version_id,
        slot_id=revision.meal_slot_id,
        variant=Variant(revision.variant),
        rules_version=revision.rules_version,
        actor_id=revision.actor_id,
        origin=revision.origin,
        draft_id=revision.draft_id,
        items=[
            RevisionItemView(
                position=row.position,
                kind=row.kind,
                role=ItemRole(row.role),
                text=row.text,
                equivalence_version_id=row.equivalence_version_id,
                quantity=(
                    QuantityView(amount=row.quantity_amount, unit=ReferenceUnit(row.quantity_unit))
                    if row.quantity_amount is not None and row.quantity_unit is not None
                    else None
                ),
                consumed_fraction=row.consumed_fraction,
                evidence=QuantityEvidence(row.evidence) if row.evidence else None,
                blocks=_amounts(row),
            )
            for row in facts.items.get(revision.id, [])
        ],
        blocks={result.block: result.observed for result in results} if results else None,
        comparison=[result_view(result) for result in results],
        questions=[question_view(row) for row in facts.questions.get(revision.id, [])],
        verdict=verdict_view(facts.verdicts.get(revision.id)),
    )


def meal_view(db: Session, account: AccountView, meal: Meal) -> MealView:
    revisions = list(
        db.scalars(
            select(MealRevision)
            .where(MealRevision.user_id == account.id, MealRevision.meal_id == meal.id)
            .order_by(MealRevision.revision)
        )
    )
    facts = revision_facts(db, account, [revision.id for revision in revisions])
    return MealView(
        id=meal.id,
        date=meal.local_date,
        slot=meal.slot_key,
        timezone=meal.timezone,
        status=MealStatus(meal.status),
        origin=meal.origin,
        current_revision=meal.current_revision,
        revisions=[revision_view(revision, facts) for revision in revisions],
    )
