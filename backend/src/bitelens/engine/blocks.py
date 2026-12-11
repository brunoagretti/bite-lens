"""Block codes, exact decimal amounts and block vectors."""

from collections.abc import Mapping
from decimal import Decimal, InvalidOperation
from enum import StrEnum

type Amount = Decimal | None
"""A block amount. `None` means unknown, which is never the same as zero."""

type BlockVector = dict[Block, Amount]


class Block(StrEnum):
    PROT = "PROT"
    CHO = "CHO"
    VEG_A = "VEG_A"
    VEG_B = "VEG_B"
    FAT = "FAT"
    FRUIT = "FRUIT"


# Source labels accepted on input and normalized once. The canonical vector never has them.
BLOCK_ALIASES: Mapping[str, Block] = {"VEG_C": Block.CHO}

ZERO = Decimal(0)


def parse_block(code: str) -> Block:
    """Return the canonical block for a code or an accepted alias."""
    if code in BLOCK_ALIASES:
        return BLOCK_ALIASES[code]
    try:
        return Block(code)
    except ValueError:
        raise ValueError(f"unknown block code: {code!r}") from None


def to_decimal(value: Decimal | int | str) -> Decimal:
    """Parse an exact decimal. Floats are rejected because they are already rounded."""
    if isinstance(value, (bool, float)):
        raise TypeError("block amounts must be Decimal, int or decimal text, never float")
    try:
        result = value if isinstance(value, Decimal) else Decimal(value)
    except InvalidOperation:
        raise ValueError(f"not a decimal: {value!r}") from None
    if not result.is_finite():
        raise ValueError(f"not a finite decimal: {value!r}")
    return result


def to_amount(value: Decimal | int | str | None) -> Amount:
    """Parse a non-negative amount, keeping `None` as unknown."""
    if value is None:
        return None
    result = to_decimal(value)
    if result < 0:
        raise ValueError(f"block amounts cannot be negative: {value!r}")
    return result


def normalize_vector(raw: Mapping[str, Decimal | int | str | None]) -> BlockVector:
    """Build a canonical vector with every block.

    A block missing from `raw` is zero; unknown must be explicit (`None`). Aliases add into
    their canonical block once, and an unknown part makes the whole block unknown.
    """
    vector: BlockVector = dict.fromkeys(Block, ZERO)
    for code, value in raw.items():
        block = parse_block(code)
        amount = to_amount(value)
        current = vector[block]
        vector[block] = None if amount is None or current is None else current + amount
    return vector


def add_vectors(*vectors: Mapping[Block, Amount]) -> BlockVector:
    """Sum vectors block by block. Any unknown part makes that block unknown."""
    total: BlockVector = dict.fromkeys(Block, ZERO)
    for vector in vectors:
        for block in Block:
            part = vector.get(block, ZERO)
            current = total[block]
            total[block] = None if part is None or current is None else current + part
    return total
