"""Question rules and draft evaluation, without I/O."""

from decimal import Decimal
from typing import Any
from uuid import UUID, uuid4

import pytest

from bitelens.engine.blocks import ZERO, Block, normalize_vector
from bitelens.engine.difference import BlockState, Target
from bitelens.engine.scaling import Scaling
from bitelens.equivalences.reference import EquivalenceRef
from bitelens.equivalences.schemas import CompositeMethod, ReferenceUnit
from bitelens.meals.evaluation import Evaluation, InvalidAnswerError, evaluate
from bitelens.meals.schemas import DraftState, StoredAnswer
from bitelens.questions.policy import AnswerState, QuestionCode, ResolutionKind
from bitelens.verdict.baseline import baseline_score
from bitelens.verdict.pending import MealMode, PendingReason

ONE = Target(Decimal(1), Decimal(1))
# The rest-day lunch of contracts/examples/synthetic-plan.json.
LUNCH: dict[Block, Target | None] = {
    Block.PROT: ONE,
    Block.CHO: ONE,
    Block.VEG_A: None,
    Block.VEG_B: ONE,
    Block.FAT: ONE,
    Block.FRUIT: None,
}
NO_FAT = LUNCH | {Block.FAT: None}


def ref(
    name: str,
    blocks: dict[str, str | None],
    *,
    amount: str = "100",
    unit: ReferenceUnit = ReferenceUnit.GRAM,
    scaling: Scaling = Scaling.LINEAR,
    preparation: str = "cocida",
    composite: CompositeMethod = CompositeMethod.NOT_COMPOUND,
    household_mass_g: str | None = None,
    added_oil: bool = False,
    current: bool = True,
) -> EquivalenceRef:
    return EquivalenceRef(
        version_id=uuid4(),
        equivalence_id=uuid4(),
        revision=1,
        name=name,
        preparation=preparation,
        reference_amount=Decimal(amount),
        reference_unit=unit,
        household_mass_g=Decimal(household_mass_g) if household_mass_g else None,
        scaling=scaling,
        composite_method=composite,
        blocks=normalize_vector(blocks),
        added_oil=added_oil,
        current=current,
    )


PROTEIN = ref("Proteína sintética", {"PROT": "1"})
CEREAL = ref(
    "Cereal sintético", {"CHO": "1"}, amount="1", unit=ReferenceUnit.UNIT, scaling=Scaling.DISCRETE
)
SQUASH = ref("Zapallo sintético", {"VEG_B": "1"})


def equivalence(item: EquivalenceRef, amount: str, unit: str = "g", **extra: Any) -> dict[str, Any]:
    return {
        "kind": "equivalence",
        "equivalence_version_id": str(item.version_id),
        "quantity": {"amount": amount, "unit": unit},
        **extra,
    }


def run(
    items: list[dict[str, Any]],
    refs: list[EquivalenceRef],
    *,
    targets: dict[Block, Target | None] = LUNCH,
    candidates: dict[int, list[EquivalenceRef]] | None = None,
    answers: dict[str, dict[str, Any]] | None = None,
    confirmed: bool = True,
    **state: Any,
) -> Evaluation:
    seq = iter(range(1, 100))
    draft = DraftState.model_validate(
        {
            "items": items,
            "candidates": {
                position: [str(item.version_id) for item in found]
                for position, found in (candidates or {}).items()
            },
            "answers": {
                key: StoredAnswer.model_validate(answer | {"seq": next(seq)})
                for key, answer in (answers or {}).items()
            },
            **state,
        }
    )
    pool = [*refs, *(item for found in (candidates or {}).values() for item in found)]
    by_id: dict[UUID, EquivalenceRef] = {item.version_id: item for item in pool}
    return evaluate(draft, by_id, targets, mode=MealMode.CONSUMED, confirmed=confirmed)


def codes(evaluation: Evaluation) -> list[tuple[str, QuestionCode]]:
    return [(question.key, question.code) for question in evaluation.questions]


def worked_example(answers: dict[str, dict[str, Any]] | None = None, **state: Any) -> Evaluation:
    return run(
        [equivalence(PROTEIN, "100"), equivalence(CEREAL, "2", "unit"), equivalence(SQUASH, "50")],
        [PROTEIN, CEREAL, SQUASH],
        answers=answers,
        **state,
    )


def test_block_counts_keep_fractions_unknown_and_fold_veg_c_once() -> None:
    result = run(
        [{"kind": "blocks", "blocks": {"PROT": "1.5", "VEG_C": "1", "CHO": "0.5", "FAT": None}}],
        [],
    )
    assert result.blocks[Block.PROT] == Decimal("1.5")
    assert result.blocks[Block.CHO] == Decimal("1.5")
    assert result.blocks[Block.FAT] is None
    assert result.questions == ()
    assert result.reasons == (PendingReason.MISSING_BLOCKS,)


def test_worked_example_oil_unknown_then_manual_fat() -> None:
    proposed = worked_example()
    assert codes(proposed) == [("OIL_UNKNOWN", QuestionCode.OIL_UNKNOWN)]
    oil = proposed.questions[0]
    assert oil.affected == (Block.FAT,)
    assert oil.blocking
    assert proposed.blocks[Block.FAT] is None

    unknown = {"OIL_UNKNOWN": {"state": "unknown", "text": "No sé"}}
    pending = worked_example(unknown)
    assert pending.questions[0].answer_state is AnswerState.UNKNOWN
    assert pending.questions[0].resolution is None
    assert pending.reasons == (PendingReason.MISSING_BLOCKS, PendingReason.UNRESOLVED_QUESTIONS)
    assert baseline_score(pending.results) is None

    resolved = worked_example(unknown, manual_blocks={"FAT": "1"}, manual_resolves=["OIL_UNKNOWN"])
    question = resolved.questions[0]
    assert question.answer_state is AnswerState.UNKNOWN
    assert question.answer_text == "No sé"
    assert question.resolution is ResolutionKind.MANUAL_BLOCKS
    assert question.covered_blocks == (Block.FAT,)
    assert resolved.reasons == ()
    states = {result.block: result.state for result in resolved.results}
    assert states[Block.CHO] is BlockState.ABOVE
    assert states[Block.VEG_B] is BlockState.BELOW
    assert baseline_score(resolved.results) == 63


def test_skipped_question_stays_open_and_unknown() -> None:
    result = worked_example({"OIL_UNKNOWN": {"state": "skipped"}})
    assert result.blocks[Block.FAT] is None
    assert PendingReason.UNRESOLVED_QUESTIONS in result.reasons


@pytest.mark.parametrize(
    ("items", "refs", "state", "targets"),
    [
        pytest.param(
            [equivalence(PROTEIN, "100")], [PROTEIN], {"added_oil": "none"}, LUNCH, id="no"
        ),
        pytest.param(
            [{"kind": "blocks", "blocks": {"PROT": "1"}}], [], {}, LUNCH, id="block-counts"
        ),
        pytest.param([equivalence(PROTEIN, "100")], [PROTEIN], {}, NO_FAT, id="fat-not-prescribed"),
        pytest.param(
            [
                equivalence(PROTEIN, "100"),
                {"kind": "blocks", "role": "added_oil", "blocks": {"FAT": "1"}},
            ],
            [PROTEIN],
            {},
            LUNCH,
            id="added-oil-item",
        ),
    ],
)
def test_oil_question_skipped_when_answered_in_advance(
    items: list[dict[str, Any]],
    refs: list[EquivalenceRef],
    state: dict[str, Any],
    targets: dict[Block, Target | None],
) -> None:
    result = run(items, refs, targets=targets, **state)
    assert QuestionCode.OIL_UNKNOWN not in {question.code for question in result.questions}


def test_oil_answers_no_or_an_added_amount() -> None:
    none = worked_example({"OIL_UNKNOWN": {"state": "answered", "text": "No"}})
    assert none.blocks[Block.FAT] == ZERO
    assert none.questions[0].resolution is ResolutionKind.ANSWER
    oil = ref(
        "Aceite sintético",
        {"FAT": "1"},
        amount="1",
        unit=ReferenceUnit.HOUSEHOLD,
        household_mass_g="5",
    )
    added = run(
        [equivalence(PROTEIN, "100")],
        [PROTEIN, oil],
        answers={"OIL_UNKNOWN": {"state": "answered", "item": equivalence(oil, "10")}},
    )
    assert added.oil_item is not None
    assert added.blocks[Block.FAT] == Decimal("2.00")


def test_recipes_count_once_and_added_oil_in_recipe_answers_the_oil_question() -> None:
    included = ref(
        "Tarta sintética",
        {"CHO": "1", "VEG_A": "1", "FAT": "0.5"},
        amount="1",
        unit=ReferenceUnit.UNIT,
        scaling=Scaling.DISCRETE,
        composite=CompositeMethod.RECIPE_INGREDIENTS,
    )
    result = run(
        [equivalence(included, "1", "unit")],
        [included],
        answers={"OIL_UNKNOWN": {"state": "answered"}},
    )
    assert result.blocks == normalize_vector({"CHO": "1.00", "VEG_A": "1.00", "FAT": "0.50"})
    assert codes(run([equivalence(included, "1", "unit")], [included])) == [
        ("OIL_UNKNOWN", QuestionCode.OIL_UNKNOWN)
    ]
    added = ref(
        "Ensalada sintética",
        {"VEG_A": "1", "FAT": "1"},
        amount="1",
        unit=ReferenceUnit.UNIT,
        scaling=Scaling.DISCRETE,
        composite=CompositeMethod.RECIPE_INGREDIENTS,
        added_oil=True,
    )
    assert run([equivalence(added, "1", "unit")], [added]).questions == ()


def test_unmatched_text_is_unknown_never_zero() -> None:
    result = run([{"kind": "text", "text": "comida sin equivalencia"}], [], targets=NO_FAT)
    assert codes(result) == [("EQUIVALENCE_MISSING:0", QuestionCode.EQUIVALENCE_MISSING)]
    assert all(value is None for value in result.blocks.values())
    assert {result.block: result.state for result in result.results}[Block.PROT] is (
        BlockState.UNKNOWN
    )
    unknown = run(
        [{"kind": "text", "text": "comida sin equivalencia"}],
        [],
        targets=NO_FAT,
        answers={"EQUIVALENCE_MISSING:0": {"state": "unknown"}},
    )
    assert all(value is None for value in unknown.blocks.values())


def test_text_rules_choose_a_question_from_the_candidates() -> None:
    boiled = ref("Papa sintética", {"CHO": "1"}, preparation="hervida")
    fried = ref("Papa sintética", {"CHO": "1", "FAT": "1"}, preparation="frita")
    squash = ref("Calabaza sintética", {"VEG_B": "1"})
    text = {"kind": "text", "text": "papa", "quantity": {"amount": "100", "unit": "g"}}
    assert codes(run([text], [], candidates={0: [boiled, fried]}, added_oil="none")) == [
        ("PREPARATION_UNKNOWN:0", QuestionCode.PREPARATION_UNKNOWN)
    ]
    ambiguous = run([text], [], candidates={0: [boiled, squash]}, added_oil="none")
    assert codes(ambiguous) == [
        ("CLASSIFICATION_AMBIGUOUS:0", QuestionCode.CLASSIFICATION_AMBIGUOUS)
    ]
    assert ambiguous.questions[0].affected == (Block.CHO, Block.VEG_B)
    single = run([text], [], candidates={0: [boiled]}, added_oil="none")
    assert single.questions == ()
    assert single.blocks[Block.CHO] == Decimal("1.00")
    assert codes(
        run([text | {"composite": True}], [], candidates={0: [boiled]}, added_oil="none")
    ) == [("HIDDEN_INGREDIENTS:0", QuestionCode.HIDDEN_INGREDIENTS)]
    no_quantity = run(
        [{"kind": "text", "text": "papa"}], [], candidates={0: [boiled]}, added_oil="none"
    )
    assert codes(no_quantity) == [("PORTION_UNKNOWN:0", QuestionCode.PORTION_UNKNOWN)]
    assert no_quantity.blocks[Block.CHO] is None
    assert no_quantity.blocks[Block.PROT] == ZERO


def test_answer_with_an_item_resolves_text_and_keeps_the_question() -> None:
    recipe = ref(
        "Empanada sintética",
        {"PROT": "1", "CHO": "1"},
        amount="1",
        unit=ReferenceUnit.UNIT,
        scaling=Scaling.DISCRETE,
        composite=CompositeMethod.RECIPE_INGREDIENTS,
    )
    result = run(
        [{"kind": "text", "text": "empanada", "composite": True}],
        [recipe],
        added_oil="none",
        answers={
            "HIDDEN_INGREDIENTS:0": {"state": "answered", "item": equivalence(recipe, "2", "unit")}
        },
    )
    assert result.questions[0].resolution is ResolutionKind.VERIFIED_RECIPE
    assert result.blocks[Block.PROT] == Decimal("2.00")
    assert result.items[0].effective.kind == "equivalence"
    assert result.items[0].original.kind == "text"
    with pytest.raises(InvalidAnswerError, match="Choose an equivalence"):
        run(
            [{"kind": "text", "text": "empanada", "composite": True}],
            [],
            answers={"HIDDEN_INGREDIENTS:0": {"state": "answered"}},
        )


def test_units_scale_only_through_declared_references() -> None:
    oil = ref(
        "Aceite sintético",
        {"FAT": "1"},
        amount="1",
        unit=ReferenceUnit.HOUSEHOLD,
        household_mass_g="5",
    )
    grams = run([equivalence(oil, "7.5")], [oil], added_oil="none")
    assert grams.blocks[Block.FAT] == Decimal("1.50")
    discrete = run([equivalence(CEREAL, "30")], [CEREAL], added_oil="none")
    assert codes(discrete) == [("PORTION_UNKNOWN:0", QuestionCode.PORTION_UNKNOWN)]
    assert discrete.blocks[Block.CHO] is None
    assert discrete.blocks[Block.PROT] == ZERO
    linear = run([equivalence(PROTEIN, "150")], [PROTEIN], added_oil="none")
    assert linear.blocks[Block.PROT] == Decimal("1.50")


def test_deep_container_and_leftovers_ask_before_counting() -> None:
    deep = equivalence(SQUASH, "200", container="deep")
    asked = run([deep], [SQUASH], added_oil="none")
    assert codes(asked) == [("DEPTH_UNKNOWN:0", QuestionCode.DEPTH_UNKNOWN)]
    assert asked.blocks[Block.VEG_B] is None
    assert asked.items[0].proposed[Block.VEG_B] == Decimal("2.00")
    confirmed = run(
        [deep], [SQUASH], added_oil="none", answers={"DEPTH_UNKNOWN:0": {"state": "answered"}}
    )
    assert confirmed.blocks[Block.VEG_B] == Decimal("2.00")
    assert run([deep | {"evidence": "measured"}], [SQUASH], added_oil="none").questions == ()

    leftovers = equivalence(SQUASH, "200", leftovers=True)
    assert run([leftovers], [SQUASH], added_oil="none").blocks[Block.VEG_B] is None
    half = run(
        [leftovers],
        [SQUASH],
        added_oil="none",
        answers={"CONSUMED_AMOUNT:0": {"state": "answered", "consumed_fraction": "0.5"}},
    )
    assert half.blocks[Block.VEG_B] == Decimal("1.00")
    with pytest.raises(InvalidAnswerError, match="fraction"):
        run(
            [leftovers],
            [SQUASH],
            added_oil="none",
            answers={"CONSUMED_AMOUNT:0": {"state": "answered"}},
        )


@pytest.mark.parametrize(
    ("answer", "manual", "message"),
    [
        (None, {"FAT": "1"}, "answered unknown"),
        ({"state": "unknown"}, {"PROT": "1"}, "cover every affected block"),
    ],
)
def test_manual_resolution_rules(
    answer: dict[str, Any] | None, manual: dict[str, str], message: str
) -> None:
    with pytest.raises(InvalidAnswerError, match=message):
        worked_example(
            {"OIL_UNKNOWN": answer} if answer else None,
            manual_blocks=manual,
            manual_resolves=["OIL_UNKNOWN"],
        )


def test_manual_blocks_without_resolution_leave_the_question_open() -> None:
    result = worked_example(manual_blocks={"FAT": "1"})
    assert result.blocks[Block.FAT] == Decimal(1)
    assert result.reasons == (PendingReason.UNRESOLVED_QUESTIONS,)
