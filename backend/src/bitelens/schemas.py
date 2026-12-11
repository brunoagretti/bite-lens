"""Common schema types for REST and other domain callers."""

from decimal import Decimal
from typing import Annotated

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field

from bitelens.engine.blocks import to_decimal

DECIMAL_PLACES = 12
INTEGER_DIGITS = 14
MAX_AMOUNT = Decimal(10) ** INTEGER_DIGITS
QUANTUM = Decimal(1).scaleb(-DECIMAL_PLACES)


def exact_decimal(value: object) -> Decimal:
    if isinstance(value, bool) or not isinstance(value, (Decimal, int, str)):
        raise ValueError("use a decimal string or an integer")
    result = to_decimal(value)
    exponent = result.as_tuple().exponent
    if isinstance(exponent, int) and exponent < -DECIMAL_PLACES and abs(result) < MAX_AMOUNT:
        trimmed = result.quantize(QUANTUM)
        if trimmed == result:
            return trimmed
    if not result and isinstance(exponent, int) and exponent > 0:
        return Decimal(0)
    return result


# Stay within the engine's default decimal precision even when adding two inputs.
type ExactDecimal = Annotated[
    Decimal,
    BeforeValidator(exact_decimal, json_schema_input_type=str | int),
    Field(max_digits=INTEGER_DIGITS + DECIMAL_PLACES, decimal_places=DECIMAL_PLACES),
]
type NonNegativeDecimal = Annotated[ExactDecimal, Field(ge=0)]
type PositiveDecimal = Annotated[ExactDecimal, Field(gt=0)]
type ShortText = Annotated[str, Field(min_length=1, max_length=200)]


class Command(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
