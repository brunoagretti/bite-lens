"""The v0.2 numeric score, kept only as an evaluation baseline for the judge (rules `blocks-v1`)."""

from decimal import ROUND_HALF_UP, Decimal

from bitelens.engine.blocks import ZERO
from bitelens.engine.difference import ONE, BlockResult

HUNDRED = Decimal(100)


def block_component(result: BlockResult) -> Decimal | None:
    """`max(0, 1 - (deficit + excess) / max(U, 1))` for a prescribed, known block."""
    if result.target is None or result.deficit is None or result.excess is None:
        return None
    normalizer = max(result.target.maximum, ONE)
    return max(ZERO, ONE - (result.deficit + result.excess) / normalizer)


def baseline_score(results: tuple[BlockResult, ...]) -> int | None:
    """Weighted mean of components, as a 0 to 100 integer rounded half up.

    Callers check `pending_reasons` first: the value exists only for a confirmed, consumed meal
    with prescribed blocks, all known, and no open blocking question. An unknown prescribed block
    is never dropped from the denominator, so it makes the score `None`.
    """
    numerator = ZERO
    denominator = ZERO
    for result in results:
        if result.target is None:
            continue
        component = block_component(result)
        if component is None:
            return None
        numerator += result.target.weight * component
        denominator += result.target.weight
    if denominator == 0:
        return None
    value = (HUNDRED * numerator / denominator).quantize(ONE, rounding=ROUND_HALF_UP)
    return int(value)
