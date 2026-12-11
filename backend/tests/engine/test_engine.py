from decimal import Decimal

import pytest

from bitelens.engine.blocks import Block, add_vectors, normalize_vector, parse_block, to_amount
from bitelens.engine.difference import BlockState, Target, compare, compare_block
from bitelens.engine.scaling import scale_vector

D = Decimal


@pytest.mark.parametrize(
    ("observed", "state", "deficit", "excess"),
    [
        (D("0.5"), BlockState.BELOW, D("0.5"), D(0)),
        (D(1), BlockState.WITHIN, D(0), D(0)),
        (D("1.5"), BlockState.WITHIN, D(0), D(0)),
        (D(2), BlockState.WITHIN, D(0), D(0)),
        (D("2.25"), BlockState.ABOVE, D(0), D("0.25")),
        (None, BlockState.UNKNOWN, None, None),
    ],
)
def test_block_states_against_a_range(
    observed: Decimal | None, state: BlockState, deficit: Decimal | None, excess: Decimal | None
) -> None:
    result = compare_block(Block.VEG_B, Target(D(1), D(2)), observed)

    assert (result.state, result.deficit, result.excess) == (state, deficit, excess)


def test_not_prescribed_keeps_the_contribution_without_difference() -> None:
    result = compare_block(Block.FRUIT, None, D(1))

    assert result.state is BlockState.NOT_PRESCRIBED
    assert (result.observed, result.deficit, result.excess) == (D(1), None, None)


def test_explicit_zero_is_not_the_same_as_not_prescribed() -> None:
    result = compare_block(Block.CHO, Target(D(0), D(0)), D(1))

    assert result.state is BlockState.ABOVE
    assert result.excess == D(1)


def test_blocks_never_compensate_each_other() -> None:
    targets = {Block.PROT: Target(D(1), D(1)), Block.CHO: Target(D(1), D(1))}
    observed = normalize_vector({"PROT": 2, "CHO": 0})

    results = {r.block: r for r in compare(targets, observed)}

    assert results[Block.PROT].excess == D(1)
    assert results[Block.CHO].deficit == D(1)


def test_veg_c_is_normalized_once_into_cho() -> None:
    vector = normalize_vector({"CHO": "1", "VEG_C": "0.5"})

    assert vector[Block.CHO] == D("1.5")
    assert "VEG_C" not in {block.value for block in vector}
    assert parse_block("VEG_C") is Block.CHO


def test_unknown_part_makes_the_block_unknown() -> None:
    assert normalize_vector({"CHO": None, "VEG_C": 1})[Block.CHO] is None
    assert add_vectors({Block.FAT: D(1)}, {Block.FAT: None})[Block.FAT] is None


def test_missing_block_is_zero_but_unknown_must_be_explicit() -> None:
    vector = normalize_vector({"PROT": 1})

    assert vector[Block.FAT] == D(0)


@pytest.mark.parametrize("bad", [0.1, True, "NaN", "Infinity", "abc"])
def test_amounts_reject_floats_and_non_finite_values(bad: object) -> None:
    with pytest.raises((TypeError, ValueError)):
        to_amount(bad)  # type: ignore[arg-type]


def test_amounts_reject_negative_values() -> None:
    with pytest.raises(ValueError, match="negative"):
        to_amount("-1")


def test_unknown_block_codes_are_rejected() -> None:
    with pytest.raises(ValueError, match="unknown block code"):
        normalize_vector({"PT": 1})


@pytest.mark.parametrize(("minimum", "maximum"), [(D(2), D(1)), (D(-1), D(1))])
def test_target_rejects_invalid_intervals(minimum: Decimal, maximum: Decimal) -> None:
    with pytest.raises(ValueError, match="minimum"):
        Target(minimum, maximum)


def test_linear_scaling_matches_the_documented_example() -> None:
    # Synthetic entry: 100 g with {PROT: 1} gives 1.5 PROT for 150 g.
    reference = normalize_vector({"PROT": 1})

    scaled = scale_vector(reference, reference_quantity=D(100), consumed_quantity=D(150))

    assert scaled[Block.PROT] == D("1.50")
    assert scaled[Block.CHO] == D("0.00")


def test_scaling_quantizes_each_item_half_up_to_hundredths() -> None:
    reference = normalize_vector({"CHO": 1})

    scaled = scale_vector(reference, reference_quantity=D(3), consumed_quantity=D(1))

    assert scaled[Block.CHO] == D("0.33")
    assert scale_vector(
        normalize_vector({"CHO": "0.125"}), reference_quantity=D(1), consumed_quantity=D(1)
    )[Block.CHO] == D("0.13")


def test_scaling_keeps_unknown_values_unknown() -> None:
    scaled = scale_vector(
        normalize_vector({"FAT": None}), reference_quantity=D(1), consumed_quantity=D(2)
    )

    assert scaled[Block.FAT] is None
