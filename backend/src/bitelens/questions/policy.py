"""Question policy: visible, deterministic rules that detect missing information.

Pure Python, no I/O. Codes and effects follow docs/02-domain-and-scoring.md#triggers. A rule
names the blocks it leaves unknown; the meal evaluation keeps those blocks `None` until the
question is answered or resolved, so an open question can never read as zero.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal
from enum import StrEnum

from bitelens.engine.blocks import Amount, Block
from bitelens.engine.difference import Target
from bitelens.equivalences.reference import EquivalenceRef
from bitelens.equivalences.schemas import CompositeMethod

ALL_BLOCKS: tuple[Block, ...] = tuple(Block)


class QuestionCode(StrEnum):
    OIL_UNKNOWN = "OIL_UNKNOWN"
    DEPTH_UNKNOWN = "DEPTH_UNKNOWN"
    HIDDEN_INGREDIENTS = "HIDDEN_INGREDIENTS"
    PREPARATION_UNKNOWN = "PREPARATION_UNKNOWN"
    PORTION_UNKNOWN = "PORTION_UNKNOWN"
    CONSUMED_AMOUNT = "CONSUMED_AMOUNT"
    CLASSIFICATION_AMBIGUOUS = "CLASSIFICATION_AMBIGUOUS"
    EQUIVALENCE_MISSING = "EQUIVALENCE_MISSING"
    OUT_OF_DOMAIN = "OUT_OF_DOMAIN"


IDENTITY_CODES = frozenset(
    {
        QuestionCode.EQUIVALENCE_MISSING,
        QuestionCode.HIDDEN_INGREDIENTS,
        QuestionCode.CLASSIFICATION_AMBIGUOUS,
        QuestionCode.PREPARATION_UNKNOWN,
        QuestionCode.PORTION_UNKNOWN,
    }
)
"""Questions answered by choosing an item: an equivalence with a quantity, or block counts."""


class AnswerState(StrEnum):
    UNANSWERED = "unanswered"
    ANSWERED = "answered"
    UNKNOWN = "unknown"
    SKIPPED = "skipped"


class ResolutionKind(StrEnum):
    ANSWER = "answer"
    MANUAL_BLOCKS = "manual_blocks"
    VERIFIED_RECIPE = "verified_recipe"


@dataclass(frozen=True, slots=True)
class Trigger:
    code: QuestionCode
    affected: tuple[Block, ...]


def contributing_blocks(vector: Mapping[Block, Amount]) -> tuple[Block, ...]:
    """Blocks a quantity can change: unknown or positive. A zero stays zero at any quantity."""
    return tuple(
        block for block in Block if (value := vector.get(block)) is None or value > Decimal(0)
    )


def is_blocking(affected: Sequence[Block], targets: Mapping[Block, Target | None]) -> bool:
    """A question blocks the verdict when it leaves a prescribed block unknown."""
    return any(targets.get(block) is not None for block in affected)


def _signature(ref: EquivalenceRef) -> tuple[object, ...]:
    return (
        tuple(ref.blocks[block] for block in Block),
        ref.reference_amount,
        ref.reference_unit,
        ref.scaling,
    )


def text_identity(candidates: Sequence[EquivalenceRef], *, composite: bool) -> Trigger | None:
    """Rules for free text, applied in order to the top lexical matches.

    1. A dish flagged as composite with no composite candidate: HIDDEN_INGREDIENTS.
    2. No candidate: EQUIVALENCE_MISSING. Unmatched text is unknown in every block.
    3. Candidates with different vectors and one food name: PREPARATION_UNKNOWN.
    4. Candidates with different vectors and names: CLASSIFICATION_AMBIGUOUS.
    Candidates that agree on vector and reference quantity count as one.
    """
    if composite:
        candidates = [
            ref for ref in candidates if ref.composite_method is not CompositeMethod.NOT_COMPOUND
        ]
        if not candidates:
            return Trigger(QuestionCode.HIDDEN_INGREDIENTS, ALL_BLOCKS)
    if not candidates:
        return Trigger(QuestionCode.EQUIVALENCE_MISSING, ALL_BLOCKS)
    if len({_signature(ref) for ref in candidates}) == 1:
        return None
    affected = tuple(
        block
        for block in Block
        if any(block in contributing_blocks(ref.blocks) for ref in candidates)
    )
    if len({ref.name.casefold() for ref in candidates}) == 1:
        return Trigger(QuestionCode.PREPARATION_UNKNOWN, affected)
    return Trigger(QuestionCode.CLASSIFICATION_AMBIGUOUS, affected)


def oil_trigger(
    targets: Mapping[Block, Target | None],
    *,
    declared: bool,
    has_food_entries: bool,
) -> Trigger | None:
    """OIL_UNKNOWN when the slot prescribes FAT, the meal has foods logged from equivalences or
    text, and nothing states the oil added at serving. Block counts already state FAT, and a
    recipe with added oil, an added-oil item or an explicit "none" answer it in advance.
    """
    if targets.get(Block.FAT) is None or declared or not has_food_entries:
        return None
    return Trigger(QuestionCode.OIL_UNKNOWN, (Block.FAT,))
