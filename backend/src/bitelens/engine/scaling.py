"""Turning an equivalence and a consumed quantity into blocks."""

from collections.abc import Mapping
from decimal import ROUND_HALF_UP, Decimal
from enum import StrEnum

from bitelens.engine.blocks import Amount, Block, BlockVector, to_decimal

# Only linear scaling can produce non-terminating values. Each scaled item is quantized once,
# when it is computed, and that value is stored.
BLOCK_QUANTUM = Decimal("0.01")


class Scaling(StrEnum):
    LINEAR = "linear"
    """Blocks scale with the consumed quantity in the reference unit."""
    DISCRETE = "discrete"
    """Defined units or sizes. A unit is never extrapolated to another size."""


def quantize_block(value: Decimal) -> Decimal:
    return value.quantize(BLOCK_QUANTUM, rounding=ROUND_HALF_UP)


def scale_vector(
    vector: Mapping[Block, Amount],
    *,
    reference_quantity: Decimal,
    consumed_quantity: Decimal,
) -> BlockVector:
    """Blocks for a consumed quantity.

    Both kinds compute `reference_vector * consumed_quantity / reference_quantity`. The
    difference is the unit: a linear entry takes any quantity in its unit (g, ml), while a
    discrete entry takes a count of its defined unit (fractions record leftovers). Callers
    never map one discrete size onto another; that needs its own equivalence.
    """
    reference = to_decimal(reference_quantity)
    consumed = to_decimal(consumed_quantity)
    if reference <= 0:
        raise ValueError("reference quantity must be positive")
    if consumed < 0:
        raise ValueError("consumed quantity cannot be negative")
    factor = consumed / reference
    scaled: BlockVector = {}
    for block in Block:
        value = vector.get(block)
        scaled[block] = None if value is None else quantize_block(value * factor)
    return scaled
