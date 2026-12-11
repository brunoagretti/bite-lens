"""Reasons a meal has no verdict yet. Set by the engine, without calling the judge."""

from enum import StrEnum

from bitelens.engine.difference import BlockResult, has_prescribed_blocks, missing_blocks


class MealMode(StrEnum):
    CONSUMED = "consumed"
    BEFORE_EATING = "before_eating"


class PendingReason(StrEnum):
    UNCONFIRMED = "unconfirmed"
    MISSING_BLOCKS = "missing_blocks"
    UNRESOLVED_QUESTIONS = "unresolved_questions"
    NO_TARGETS = "no_targets"
    PREVIEW = "preview"


def pending_reasons(
    results: tuple[BlockResult, ...],
    *,
    mode: MealMode,
    confirmed: bool,
    open_blocking_questions: int,
) -> tuple[PendingReason, ...]:
    """Every reason that blocks the verdict, in a stable order. Empty means the judge may run."""
    reasons: list[PendingReason] = []
    if mode is MealMode.BEFORE_EATING:
        reasons.append(PendingReason.PREVIEW)
    if not confirmed:
        reasons.append(PendingReason.UNCONFIRMED)
    if not has_prescribed_blocks(results):
        reasons.append(PendingReason.NO_TARGETS)
    if missing_blocks(results):
        reasons.append(PendingReason.MISSING_BLOCKS)
    if open_blocking_questions > 0:
        reasons.append(PendingReason.UNRESOLVED_QUESTIONS)
    return tuple(reasons)
