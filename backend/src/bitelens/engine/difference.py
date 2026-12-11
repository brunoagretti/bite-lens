"""Per-block difference between a slot target and the observed amounts."""

from collections.abc import Mapping
from dataclasses import dataclass
from decimal import Decimal
from enum import StrEnum

from bitelens.engine.blocks import ZERO, Amount, Block, to_decimal

ONE = Decimal(1)


@dataclass(frozen=True, slots=True)
class Target:
    """Prescribed interval [minimum, maximum] in blocks. An exact target has minimum == maximum."""

    minimum: Decimal
    maximum: Decimal
    weight: Decimal = ONE

    def __post_init__(self) -> None:
        for name in ("minimum", "maximum", "weight"):
            object.__setattr__(self, name, to_decimal(getattr(self, name)))
        if not ZERO <= self.minimum <= self.maximum:
            raise ValueError(f"target needs 0 <= minimum <= maximum, got {self}")
        if self.weight <= 0:
            raise ValueError(f"target weight must be positive, got {self.weight}")


type Targets = Mapping[Block, Target | None]
"""Targets for one slot and variant.

`None` means not prescribed; `Target(0, 0)` is an explicit zero limit.
"""


class BlockState(StrEnum):
    NOT_PRESCRIBED = "not_prescribed"
    UNKNOWN = "unknown"
    BELOW = "below"
    WITHIN = "within"
    ABOVE = "above"


@dataclass(frozen=True, slots=True)
class BlockResult:
    block: Block
    target: Target | None
    observed: Amount
    state: BlockState
    deficit: Amount
    excess: Amount


def compare_block(block: Block, target: Target | None, observed: Amount) -> BlockResult:
    if target is None:
        # Shown as a contribution with no target.
        return BlockResult(block, None, observed, BlockState.NOT_PRESCRIBED, None, None)
    if observed is None:
        return BlockResult(block, target, None, BlockState.UNKNOWN, None, None)
    deficit = max(target.minimum - observed, ZERO)
    excess = max(observed - target.maximum, ZERO)
    if deficit > 0:
        state = BlockState.BELOW
    elif excess > 0:
        state = BlockState.ABOVE
    else:
        state = BlockState.WITHIN
    return BlockResult(block, target, observed, state, deficit, excess)


def compare(targets: Targets, observed: Mapping[Block, Amount]) -> tuple[BlockResult, ...]:
    """Compare every block in canonical order. Blocks never compensate each other."""
    return tuple(
        compare_block(block, targets.get(block), observed.get(block, ZERO)) for block in Block
    )


def has_prescribed_blocks(results: tuple[BlockResult, ...]) -> bool:
    return any(result.target is not None for result in results)


def missing_blocks(results: tuple[BlockResult, ...]) -> tuple[Block, ...]:
    """Prescribed blocks whose amount is unknown."""
    return tuple(result.block for result in results if result.state is BlockState.UNKNOWN)
