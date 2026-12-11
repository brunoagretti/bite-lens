"""Build the judge's input from pinned facts, omitting identity and free-form notes."""

from uuid import UUID

from sqlalchemy import and_, select
from sqlalchemy.orm import Session

from bitelens.engine.blocks import Block
from bitelens.equivalences.models import EquivalenceVersion
from bitelens.meals.models import BlockResultRow, Meal, MealItem, MealRevision, Question, Verdict
from bitelens.meals.views import result_view, row_result
from bitelens.plans.models import MealSlot
from bitelens.verdict.judge import BlockFact, ItemFact, JudgeFacts, QuestionFact


def judge_facts(db: Session, revision: MealRevision) -> JudgeFacts:
    owner = revision.user_id
    revision_id = revision.id
    slot = db.scalars(
        select(MealSlot).where(MealSlot.user_id == owner, MealSlot.id == revision.meal_slot_id)
    ).one()
    item_rows = db.execute(
        select(MealItem, EquivalenceVersion.name)
        .outerjoin(
            EquivalenceVersion,
            and_(
                EquivalenceVersion.user_id == MealItem.user_id,
                EquivalenceVersion.id == MealItem.equivalence_version_id,
            ),
        )
        .where(MealItem.user_id == owner, MealItem.revision_id == revision_id)
        .order_by(MealItem.position)
    ).all()
    questions = db.scalars(
        select(Question)
        .where(Question.user_id == owner, Question.revision_id == revision_id)
        .order_by(Question.key)
    )
    rows = {
        row.block: row
        for row in db.scalars(
            select(BlockResultRow).where(
                BlockResultRow.user_id == owner,
                BlockResultRow.revision_id == revision_id,
            )
        )
    }
    blocks = []
    for block in Block:
        row = rows[block]
        evidence = {
            item.evidence
            for item, _ in item_rows
            if item.evidence is not None and getattr(item, block.lower()) is not None
        }
        if not evidence and revision.evidence_type is not None and row.observed is not None:
            evidence.add(revision.evidence_type)
        blocks.append(
            BlockFact(**result_view(row_result(row)).model_dump(), evidence=sorted(evidence))
        )

    return JudgeFacts(
        blocks=blocks,
        slot=slot.key,
        required=slot.required,
        variant=revision.variant,
        plan_version=revision.plan_version_id,
        items=[
            ItemFact(
                name=name, equivalence_version=item.equivalence_version_id, evidence=item.evidence
            )
            for item, name in item_rows
        ],
        questions=[
            QuestionFact(
                code=row.code,
                blocks=row.affected_blocks,
                answer=row.answer_state,
                resolution=row.resolution_kind,
                covered_blocks=row.covered_blocks or [],
            )
            for row in questions
        ],
        rules_version=revision.rules_version,
    )


def lock_verdict_target(db: Session, user_id: UUID, revision_id: UUID) -> VerdictTarget | None:
    row = db.execute(
        select(Meal, MealRevision, Verdict)
        .join(
            MealRevision,
            and_(MealRevision.user_id == Meal.user_id, MealRevision.meal_id == Meal.id),
        )
        .join(
            Verdict,
            and_(Verdict.user_id == MealRevision.user_id, Verdict.revision_id == MealRevision.id),
        )
        .where(Meal.user_id == user_id, MealRevision.id == revision_id)
        .with_for_update(of=Meal)
    ).one_or_none()
    return (row[0], row[1], row[2]) if row is not None else None


type VerdictTarget = tuple[Meal, MealRevision, Verdict]
