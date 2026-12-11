"""Evaluate a meal draft: items to blocks, questions, totals and the per-block difference.

Pure Python, no I/O. The service loads equivalence versions and targets, and this module is
the single place that turns a stored draft state into facts, for drafts, simulations,
confirmations and re-evaluations alike.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from decimal import Decimal
from uuid import UUID

from bitelens.engine.blocks import (
    ZERO,
    Block,
    BlockVector,
    add_vectors,
    normalize_vector,
)
from bitelens.engine.difference import BlockResult, Target, compare
from bitelens.engine.scaling import quantize_block
from bitelens.equivalences.reference import EquivalenceRef, scale_reference
from bitelens.equivalences.schemas import CompositeMethod
from bitelens.meals.schemas import (
    AddedOil,
    BlocksItem,
    Container,
    DraftState,
    EquivalenceItem,
    FoodItem,
    ItemInput,
    ItemRole,
    QuantityEvidence,
    StoredAnswer,
    TextItem,
)
from bitelens.questions.policy import (
    IDENTITY_CODES,
    AnswerState,
    QuestionCode,
    ResolutionKind,
    Trigger,
    contributing_blocks,
    is_blocking,
    oil_trigger,
    text_identity,
)
from bitelens.verdict.pending import MealMode, PendingReason, pending_reasons

OIL_KEY = QuestionCode.OIL_UNKNOWN.value


class InvalidAnswerError(ValueError):
    """An answer or manual resolution that the rules cannot accept."""

    def __init__(self, key: str, message: str) -> None:
        super().__init__(message)
        self.key = key


@dataclass(frozen=True, slots=True)
class Question:
    key: str
    code: QuestionCode
    item_position: int | None
    affected: tuple[Block, ...]
    blocking: bool
    answer_state: AnswerState
    answer_text: str | None
    resolution: ResolutionKind | None
    covered_blocks: tuple[Block, ...] = ()

    @property
    def open(self) -> bool:
        return self.resolution is None


@dataclass(frozen=True, slots=True)
class ItemOutcome:
    position: int | None
    original: ItemInput
    effective: ItemInput
    equivalence: EquivalenceRef | None
    candidates: tuple[EquivalenceRef, ...]
    consumed_fraction: Decimal | None
    proposed: BlockVector
    blocks: BlockVector


@dataclass(frozen=True, slots=True)
class Evaluation:
    items: tuple[ItemOutcome, ...]
    oil_item: ItemOutcome | None
    questions: tuple[Question, ...]
    blocks: BlockVector
    results: tuple[BlockResult, ...]
    reasons: tuple[PendingReason, ...]
    manual_blocks: Mapping[Block, Decimal] = field(default_factory=dict)


def item_key(code: QuestionCode, position: int) -> str:
    return f"{code.value}:{position}"


def _unknown_on(vector: Mapping[Block, Decimal | None], blocks: Sequence[Block]) -> BlockVector:
    return {block: None if block in blocks else vector.get(block, ZERO) for block in Block}


def _base(
    item: ItemInput,
    original: ItemInput,
    refs: Mapping[UUID, EquivalenceRef],
    candidates: Sequence[EquivalenceRef],
) -> tuple[BlockVector, list[Trigger], EquivalenceRef | None]:
    """Blocks before consumed-amount rules, the triggers raised and the equivalence used."""
    if isinstance(item, BlocksItem):
        return normalize_vector({str(k): v for k, v in item.blocks.items()}), [], None
    if isinstance(item, TextItem):
        trigger = text_identity(candidates, composite=item.composite)
        if trigger is not None:
            return _unknown_on({}, trigger.affected), [trigger], None
        ref = candidates[0]
        if item.quantity is None:
            affected = contributing_blocks(ref.blocks)
            trigger = Trigger(QuestionCode.PORTION_UNKNOWN, affected)
            return _unknown_on(ref.blocks, affected), [trigger], ref
        amount, unit, evidence = item.quantity.amount, item.quantity.unit, item.evidence
    else:
        ref = refs[item.equivalence_version_id]
        amount, unit, evidence = item.quantity.amount, item.quantity.unit, item.evidence
    affected = contributing_blocks(ref.blocks)
    scaled = scale_reference(ref, amount, unit)
    if scaled is None:
        trigger = Trigger(QuestionCode.PORTION_UNKNOWN, affected)
        return _unknown_on(ref.blocks, affected), [trigger], ref
    triggers = []
    deep = isinstance(original, FoodItem) and original.container is Container.DEEP
    if deep and evidence is not QuantityEvidence.MEASURED:
        triggers.append(Trigger(QuestionCode.DEPTH_UNKNOWN, affected))
    return scaled, triggers, ref


def _answered(answer: StoredAnswer | None) -> bool:
    return answer is not None and answer.state is AnswerState.ANSWERED


def _resolve_item(
    position: int,
    original: ItemInput,
    refs: Mapping[UUID, EquivalenceRef],
    candidates: Sequence[EquivalenceRef],
    answers: Mapping[str, StoredAnswer],
    raised: dict[str, Trigger],
    replaced_by: dict[str, EquivalenceRef | None],
) -> ItemOutcome:
    """Walk the item through its answers. Each answer with an item replaces the item and the
    replacement goes through the rules again, so earlier questions stay in the history."""
    current: ItemInput = original
    applied: set[str] = set()
    while True:
        vector, triggers, ref = _base(current, original, refs, candidates)
        if isinstance(original, FoodItem) and original.leftovers:
            triggers.append(Trigger(QuestionCode.CONSUMED_AMOUNT, contributing_blocks(vector)))
        stage = {item_key(trigger.code, position): trigger for trigger in triggers}
        for key in applied & stage.keys():
            if stage[key].code in IDENTITY_CODES:
                raise InvalidAnswerError(key, "The answer does not resolve the question")
        for key, trigger in stage.items():
            raised.setdefault(key, trigger)
        pending: list[tuple[int, str, BlocksItem | EquivalenceItem]] = [
            (answer.seq, key, answer.item)
            for key in stage.keys() - applied
            if (answer := answers.get(key)) is not None
            and answer.state is AnswerState.ANSWERED
            and answer.item is not None
        ]
        if not pending:
            break
        _, key, replacement = max(pending, key=lambda entry: entry[0])
        applied.add(key)
        replaced_by[key] = (
            refs[replacement.equivalence_version_id]
            if isinstance(replacement, EquivalenceItem)
            else None
        )
        current = replacement
    fraction_answer = answers.get(item_key(QuestionCode.CONSUMED_AMOUNT, position))
    fraction = (
        fraction_answer.consumed_fraction
        if _answered(fraction_answer) and fraction_answer is not None
        else None
    )
    proposed = vector
    if fraction is not None:
        proposed = {
            block: None if value is None else quantize_block(value * fraction)
            for block, value in vector.items()
        }
    unknown: set[Block] = set()
    for key, trigger in stage.items():
        if not _answered(answers.get(key)):
            unknown.update(trigger.affected)
    return ItemOutcome(
        position=position,
        original=original,
        effective=current,
        equivalence=ref,
        candidates=tuple(candidates),
        consumed_fraction=fraction,
        proposed=proposed,
        blocks=_unknown_on(proposed, tuple(unknown)),
    )


def _oil_item(
    answer: StoredAnswer | None, refs: Mapping[UUID, EquivalenceRef]
) -> ItemOutcome | None:
    if not _answered(answer) or answer is None or answer.item is None:
        return None
    vector, triggers, ref = _base(answer.item, answer.item, refs, ())
    if triggers:
        raise InvalidAnswerError(OIL_KEY, "The added oil needs a quantity in its reference unit")
    return ItemOutcome(None, answer.item, answer.item, ref, (), None, vector, vector)


def _resolution(
    key: str,
    answer: StoredAnswer | None,
    replaced_by: Mapping[str, EquivalenceRef | None],
    manual: Mapping[Block, Decimal],
    manual_resolves: Sequence[str],
) -> tuple[ResolutionKind | None, tuple[Block, ...]]:
    if answer is None:
        return None, ()
    if answer.state is AnswerState.ANSWERED:
        ref = replaced_by.get(key)
        if ref is not None and ref.composite_method is CompositeMethod.RECIPE_INGREDIENTS:
            return ResolutionKind.VERIFIED_RECIPE, ()
        return ResolutionKind.ANSWER, ()
    if key in manual_resolves:
        return ResolutionKind.MANUAL_BLOCKS, tuple(block for block in Block if block in manual)
    return None, ()


def _check_answer(key: str, trigger: Trigger, answer: StoredAnswer) -> None:
    if answer.state is not AnswerState.ANSWERED:
        return
    code = trigger.code
    if code in IDENTITY_CODES and answer.item is None:
        raise InvalidAnswerError(
            key, "Choose an equivalence with a quantity, or enter block counts"
        )
    if code is QuestionCode.CONSUMED_AMOUNT and answer.consumed_fraction is None:
        raise InvalidAnswerError(key, "Give the part eaten as a fraction from 0 to 1")
    if code is not QuestionCode.CONSUMED_AMOUNT and answer.consumed_fraction is not None:
        raise InvalidAnswerError(key, "Only the consumed amount question takes a fraction")
    if code is QuestionCode.CONSUMED_AMOUNT and answer.item is not None:
        raise InvalidAnswerError(key, "The consumed amount question takes a fraction, not an item")


def evaluate(
    state: DraftState,
    refs: Mapping[UUID, EquivalenceRef],
    targets: Mapping[Block, Target | None],
    *,
    mode: MealMode,
    confirmed: bool,
) -> Evaluation:
    """Facts for a draft state. Raises `InvalidAnswerError` for answers the rules reject."""
    raised: dict[str, Trigger] = {}
    replaced_by: dict[str, EquivalenceRef | None] = {}
    outcomes = tuple(
        _resolve_item(
            position,
            item,
            refs,
            tuple(refs[ident] for ident in state.candidates.get(position, [])),
            state.answers,
            raised,
            replaced_by,
        )
        for position, item in enumerate(state.items)
    )
    oil_answer = state.answers.get(OIL_KEY)
    oil_item = _oil_item(oil_answer, refs)
    declared = (
        state.added_oil is AddedOil.NONE
        or any(outcome.effective.role is ItemRole.ADDED_OIL for outcome in outcomes)
        or any(
            outcome.equivalence is not None and outcome.equivalence.added_oil
            for outcome in outcomes
        )
    )
    has_food_entries = any(
        not isinstance(outcome.effective, BlocksItem) and outcome.effective.role is ItemRole.FOOD
        for outcome in outcomes
    )
    oil = oil_trigger(targets, declared=declared, has_food_entries=has_food_entries)
    if oil is not None:
        raised[OIL_KEY] = oil
    elif oil_answer is not None:
        oil_item = None

    for key, trigger in raised.items():
        if (answer := state.answers.get(key)) is not None:
            _check_answer(key, trigger, answer)

    manual = dict(state.manual_blocks)
    questions: list[Question] = []
    for key, trigger in raised.items():
        answer = state.answers.get(key)
        kind, covered = _resolution(key, answer, replaced_by, manual, state.manual_resolves)
        position = None if key == OIL_KEY else int(key.rsplit(":", 1)[1])
        questions.append(
            Question(
                key=key,
                code=trigger.code,
                item_position=position,
                affected=trigger.affected,
                blocking=is_blocking(trigger.affected, targets),
                answer_state=answer.state if answer else AnswerState.UNANSWERED,
                answer_text=answer.text if answer else None,
                resolution=kind,
                covered_blocks=covered,
            )
        )
    by_key = {question.key: question for question in questions}
    for key in state.manual_resolves:
        question = by_key.get(key)
        if question is None:
            raise InvalidAnswerError(key, "The question to resolve is not part of this draft")
        if question.answer_state is not AnswerState.UNKNOWN:
            raise InvalidAnswerError(key, "Manual blocks resolve only a question answered unknown")
        if not set(question.affected) <= manual.keys():
            raise InvalidAnswerError(key, "The manual blocks must cover every affected block")

    parts = [outcome.blocks for outcome in outcomes]
    if oil_item is not None:
        parts.append(oil_item.blocks)
    total = add_vectors(*parts)
    if oil is not None and not _answered(oil_answer):
        total[Block.FAT] = None
    total.update(manual)
    results = compare(targets, total)
    open_blocking = sum(1 for question in questions if question.blocking and question.open)
    reasons = pending_reasons(
        results, mode=mode, confirmed=confirmed, open_blocking_questions=open_blocking
    )
    return Evaluation(
        items=outcomes,
        oil_item=oil_item,
        questions=tuple(questions),
        blocks=total,
        results=results,
        reasons=reasons,
        manual_blocks=manual,
    )
