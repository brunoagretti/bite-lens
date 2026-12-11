"""A pinned equivalence version as the meal engine sees it. Pure Python, no I/O."""

from dataclasses import dataclass
from decimal import Decimal
from uuid import UUID

from bitelens.engine.blocks import BlockVector
from bitelens.engine.scaling import Scaling, scale_vector
from bitelens.equivalences.schemas import CompositeMethod, ReferenceUnit


@dataclass(frozen=True, slots=True)
class EquivalenceRef:
    version_id: UUID
    equivalence_id: UUID
    revision: int
    name: str
    preparation: str
    reference_amount: Decimal
    reference_unit: ReferenceUnit
    household_mass_g: Decimal | None
    scaling: Scaling
    composite_method: CompositeMethod
    blocks: BlockVector
    added_oil: bool
    """A recipe with an ingredient marked as oil added at serving."""
    current: bool
    """Latest revision of an unarchived equivalence."""


def scale_reference(
    ref: EquivalenceRef, amount: Decimal, unit: ReferenceUnit
) -> BlockVector | None:
    """Blocks for a consumed quantity, or `None` when the unit matches no reference.

    Any entry takes a quantity in its own reference unit; a discrete entry reads it as a count
    of its defined unit. A linear household measure also takes grams through its declared
    mass. Nothing else converts: a discrete size is never extrapolated to another unit.
    """
    if unit is ref.reference_unit:
        reference = ref.reference_amount
    elif (
        ref.scaling is Scaling.LINEAR
        and ref.reference_unit is ReferenceUnit.HOUSEHOLD
        and unit is ReferenceUnit.GRAM
        and ref.household_mass_g is not None
    ):
        reference = ref.household_mass_g
    else:
        return None
    return scale_vector(ref.blocks, reference_quantity=reference, consumed_quantity=amount)
