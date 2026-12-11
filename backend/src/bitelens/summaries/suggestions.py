"""Next-meal suggestions from the account's own equivalences, each checked by the engine.

A suggestion fills one slot against that slot's own targets. The day's earlier differences are
shown apart and never move a target: a previous excess never lowers a later one, and a
deficit is never pushed onto the next slot. Candidates are current entries of the user's
table, including saved recipes, with every block known. Nothing is invented, and an option
that the engine finds above a target, unknown or in need of a question is dropped.
"""

from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from decimal import ROUND_FLOOR, Decimal
from uuid import UUID

from sqlalchemy.orm import Session

from bitelens.accounts.schemas import AccountView
from bitelens.engine import RULES_VERSION
from bitelens.engine.blocks import ZERO, Block, BlockVector
from bitelens.engine.difference import BlockState, Target
from bitelens.engine.scaling import Scaling
from bitelens.equivalences.reference import EquivalenceRef, scale_reference
from bitelens.equivalences.schemas import CompositeMethod, EquivalenceSource
from bitelens.equivalences.service import CatalogEntry, current_catalog
from bitelens.errors import DomainError, ErrorCode
from bitelens.meals.evaluation import Evaluation, evaluate
from bitelens.meals.schemas import (
    AddedOil,
    DraftState,
    EquivalenceItem,
    QuantityInput,
    SlotState,
)
from bitelens.meals.service import slot_context
from bitelens.meals.views import result_view, target_view
from bitelens.summaries.day import build_day_status
from bitelens.summaries.schemas import (
    GapView,
    NextMealSuggestionsView,
    SlotChoice,
    SuggestedItemView,
    SuggestionView,
)
from bitelens.verdict.pending import MealMode

DEFAULT_OPTIONS = 3
MAX_OPTIONS = 5
MAX_ITEMS = 5
"""Items in one option. A slot rarely prescribes more blocks than this."""

LINEAR_STEP = Decimal("0.25")
"""A linear entry moves in quarters of its reference amount, rounded down, so a suggestion is
a portion a person can serve. A discrete entry moves in whole multiples of its reference
amount, because a defined unit is never split or extrapolated."""


@dataclass(frozen=True, slots=True)
class Portion:
    entry: CatalogEntry
    quantity: Decimal
    blocks: BlockVector

    @property
    def item(self) -> EquivalenceItem:
        return EquivalenceItem(
            kind="equivalence",
            equivalence_version_id=self.entry.ref.version_id,
            quantity=QuantityInput(amount=self.quantity, unit=self.entry.ref.reference_unit),
        )


@dataclass(frozen=True, slots=True)
class Option:
    portions: tuple[Portion, ...]
    evaluation: Evaluation

    @property
    def gap(self) -> Decimal:
        return sum((result.deficit or ZERO for result in self.evaluation.results), ZERO)

    def rank_key(self) -> tuple[Decimal, int, int, tuple[str, ...]]:
        professional = sum(
            portion.entry.source is EquivalenceSource.PROFESSIONAL for portion in self.portions
        )
        names = tuple(portion.entry.ref.name for portion in self.portions)
        return (self.gap, len(self.portions), -professional, names)


def prescribed(targets: Mapping[Block, Target | None]) -> dict[Block, Target]:
    return {block: target for block, target in targets.items() if target is not None}


def eligible(entry: CatalogEntry, targets: Mapping[Block, Target | None]) -> bool:
    """Current, every block known, and adds only blocks the slot prescribes with room."""
    ref = entry.ref
    if not ref.current or any(value is None for value in ref.blocks.values()):
        return False
    positive = [block for block, value in ref.blocks.items() if value]
    slot = prescribed(targets)
    return bool(positive) and all(block in slot and slot[block].maximum > 0 for block in positive)


def _step(ref: EquivalenceRef) -> Decimal:
    """The smallest change in the number of reference amounts."""
    return Decimal(1) if ref.scaling is Scaling.DISCRETE else LINEAR_STEP


def _plain(value: Decimal) -> Decimal:
    """`75.00` as `75` and `3.750` as `3.75`, never in exponent form."""
    integral = value.to_integral_value()
    return integral.quantize(Decimal(1)) if value == integral else value.normalize()


def portion(
    entry: CatalogEntry, need: Mapping[Block, Decimal], room: Mapping[Block, Decimal]
) -> Portion | None:
    """The largest servable quantity that reaches the biggest open need of the entry's blocks
    without passing any upper bound. `None` when it adds nothing that is still needed."""
    ref = entry.ref
    positive = {block: value for block, value in ref.blocks.items() if value}
    reach = max(need.get(block, ZERO) / value for block, value in positive.items())
    limit = min(room.get(block, ZERO) / value for block, value in positive.items())
    factor = min(reach, limit)
    if factor <= 0:
        return None
    step = _step(ref)
    multiple = (factor / step).to_integral_value(ROUND_FLOOR) * step
    quantity = _plain(ref.reference_amount * multiple)
    if quantity <= 0:
        return None
    blocks = scale_reference(ref, quantity, ref.reference_unit)
    if blocks is None:
        return None
    added = {block: blocks[block] or ZERO for block in positive}
    if any(added[block] > room.get(block, ZERO) for block in added):
        return None
    if not any(min(need.get(block, ZERO), amount) > 0 for block, amount in added.items()):
        return None
    return Portion(entry, quantity, blocks)


def _gain(item: Portion, need: Mapping[Block, Decimal]) -> Decimal:
    return sum(
        (min(need.get(block, ZERO), value or ZERO) for block, value in item.blocks.items()), ZERO
    )


def _take(item: Portion, need: dict[Block, Decimal], room: dict[Block, Decimal]) -> None:
    for block, value in item.blocks.items():
        if value and block in room:
            need[block] = max(need[block] - value, ZERO)
            room[block] -= value


def compose(
    seed: CatalogEntry, pool: Sequence[CatalogEntry], targets: Mapping[Block, Target | None]
) -> tuple[Portion, ...] | None:
    """Start from `seed`, then keep adding the entry that covers most of what is still
    needed, until every minimum is reached or nothing more fits."""
    slot = prescribed(targets)
    need = {block: target.minimum for block, target in slot.items()}
    room = {block: target.maximum for block, target in slot.items()}
    first = portion(seed, need, room)
    if first is None:
        return None
    chosen = [first]
    _take(first, need, room)
    while any(need.values()) and len(chosen) < MAX_ITEMS:
        used = {item.entry.ref.equivalence_id for item in chosen}
        best: tuple[tuple[Decimal, Decimal, bool, str, str], Portion] | None = None
        for entry in pool:
            if entry.ref.equivalence_id in used:
                continue
            candidate = portion(entry, need, room)
            if candidate is None:
                continue
            gain = _gain(candidate, need)
            total = sum((value or ZERO for value in candidate.blocks.values()), ZERO)
            key = (
                -gain,
                total - gain,
                entry.source is not EquivalenceSource.PROFESSIONAL,
                entry.ref.name,
                str(entry.ref.version_id),
            )
            if best is None or key < best[0]:
                best = (key, candidate)
        if best is None:
            break
        chosen.append(best[1])
        _take(best[1], need, room)
    return tuple(chosen)


def check(portions: Sequence[Portion], targets: Mapping[Block, Target | None]) -> Evaluation | None:
    """Run the option through the same evaluation as a simulation. `None` when the engine
    finds a block above its target or unknown, or raises any question."""
    state = DraftState(items=[item.item for item in portions], added_oil=AddedOil.NONE)
    refs = {item.entry.ref.version_id: item.entry.ref for item in portions}
    evaluation = evaluate(state, refs, targets, mode=MealMode.BEFORE_EATING, confirmed=False)
    if evaluation.questions:
        return None
    if any(r.state in {BlockState.ABOVE, BlockState.UNKNOWN} for r in evaluation.results):
        return None
    return evaluation


def suggest(
    pool: Sequence[CatalogEntry], targets: Mapping[Block, Target | None], limit: int
) -> list[Option]:
    """Pure. Options built from every seed, checked by the engine, deduplicated and ranked:
    smallest total deficit left, then fewest items, then more professional entries."""
    options: dict[tuple[tuple[str, str], ...], Option] = {}
    for seed in pool:
        portions = compose(seed, pool, targets)
        if portions is None:
            continue
        key = tuple(
            sorted((str(item.entry.ref.version_id), str(item.quantity)) for item in portions)
        )
        if key in options:
            continue
        evaluation = check(portions, targets)
        if evaluation is not None:
            options[key] = Option(portions, evaluation)
    return sorted(options.values(), key=Option.rank_key)[:limit]


def uncovered(pool: Sequence[CatalogEntry], targets: Mapping[Block, Target | None]) -> list[Block]:
    """Prescribed blocks with a minimum above zero that no candidate adds."""
    return [
        block
        for block, target in prescribed(targets).items()
        if target.minimum > 0 and not any(entry.ref.blocks.get(block) for entry in pool)
    ]


def _number(value: Decimal | None) -> str:
    return "unknown" if value is None else f"{value.normalize():f}"


def _reason(option: Option, slot: str) -> str:
    results = [result for result in option.evaluation.results if result.target is not None]
    within = [str(result.block) for result in results if result.state is BlockState.WITHIN]
    below = [
        f"{result.block} by {_number(result.deficit)}"
        for result in results
        if result.state is BlockState.BELOW
    ]
    count = len(option.portions)
    parts = [f"{count} {'entry' if count == 1 else 'entries'} from the equivalence table"]
    if within:
        parts.append(f"within the {slot} target for {', '.join(within)}")
    if below:
        parts.append(f"below it for {', '.join(below)}")
    return "; ".join(parts) + "."


def option_view(option: Option, rank: int, slot: str) -> SuggestionView:
    return SuggestionView(
        rank=rank,
        items=[
            SuggestedItemView(
                item=item.item,
                equivalence_id=item.entry.ref.equivalence_id,
                name=item.entry.ref.name,
                preparation=item.entry.ref.preparation,
                recipe=item.entry.ref.composite_method is CompositeMethod.RECIPE_INGREDIENTS,
                source=item.entry.source,
                allergen_status=item.entry.allergen_status,
                blocks=item.blocks,
            )
            for item in option.portions
        ],
        blocks=option.evaluation.blocks,
        comparison=[result_view(result) for result in option.evaluation.results],
        gaps=[
            GapView(block=result.block, deficit=result.deficit)
            for result in option.evaluation.results
            if result.state is BlockState.BELOW and result.deficit is not None
        ],
        reason=_reason(option, slot),
    )


def next_meal_suggestions(
    db: Session,
    account: AccountView,
    day: date,
    slot_key: str | None = None,
    *,
    limit: int = DEFAULT_OPTIONS,
    exclude: Collection[UUID] = (),
) -> NextMealSuggestionsView:
    """Options for one slot of a date. Saves nothing.

    Without a slot, the first required slot in plan order that has no record is used. A slot
    that is already confirmed or skipped is refused: its meal is edited in the PWA.
    """
    with db.begin():
        status = build_day_status(db, account, day)
        if status.plan_version_id is None:
            raise DomainError(
                ErrorCode.NOT_FOUND, "No plan version covers this date", date="no_plan"
            )
        if slot_key is None:
            choice = SlotChoice.NEXT_OPEN
            chosen = next(
                (
                    slot
                    for slot in status.slots
                    if slot.required and slot.state is SlotState.WITHOUT_INFORMATION
                ),
                None,
            )
            if chosen is None:
                raise DomainError(
                    ErrorCode.NOT_FOUND,
                    "Every required slot of this date has a record",
                    slot="none_open",
                )
        else:
            choice = SlotChoice.REQUESTED
            chosen = next((slot for slot in status.slots if slot.key == slot_key), None)
            if chosen is None:
                raise DomainError(
                    ErrorCode.VALIDATION_ERROR,
                    "The slot is not part of the plan",
                    slot="not_in_plan",
                )
            if chosen.state in {SlotState.CONFIRMED, SlotState.SKIPPED}:
                raise DomainError(ErrorCode.CONFLICT, "The slot already has a meal", slot="taken")
        context = slot_context(db, account, day, chosen.key)
        catalog = current_catalog(db, account)
    excluded = set(exclude)
    pool = [
        entry
        for entry in catalog
        if entry.ref.equivalence_id not in excluded and eligible(entry, context.targets)
    ]
    options = suggest(pool, context.targets, limit)
    return NextMealSuggestionsView(
        date=day,
        slot=chosen.key,
        slot_label=chosen.label,
        slot_choice=choice,
        plan_version_id=context.plan_version_id,
        variant=context.variant,
        rules_version=RULES_VERSION,
        targets={block: target_view(target) for block, target in context.targets.items()},
        accumulated=status.blocks,
        options=[option_view(option, rank, chosen.key) for rank, option in enumerate(options, 1)],
        uncovered_blocks=uncovered(pool, context.targets),
        candidates=len(pool),
        excluded_equivalence_ids=sorted(excluded, key=str),
    )
