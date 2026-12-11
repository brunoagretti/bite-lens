"""Short text forms of tool results. Per-block facts always come before any verdict."""

from collections.abc import Iterable, Sequence
from decimal import Decimal

from bitelens.engine.blocks import Block
from bitelens.engine.difference import BlockState
from bitelens.mcp.schemas import DayPlanView, EquivalenceMatch, EquivalenceSearchView
from bitelens.meals.schemas import (
    BlockResultView,
    DailyBlockView,
    DayStatusView,
    DraftView,
    MealStatus,
    MealView,
    QuestionView,
    SimulationView,
    TargetView,
    VerdictView,
)
from bitelens.questions.policy import AnswerState

APPROVAL = (
    "Before confirm_meal: show the user these per-block facts and their answers, "
    "and get an explicit yes."
)


def number(value: Decimal | None) -> str:
    if value is None:
        return "unknown"
    text = f"{value.normalize():f}"
    return "0" if text in {"-0", "0"} else text


def span(low: Decimal | None, high: Decimal | None) -> str:
    return number(low) if low == high else f"{number(low)}-{number(high)}"


def target(view: TargetView | None) -> str:
    return "not prescribed" if view is None else f"target {span(view.min, view.max)}"


def block_line(row: BlockResultView) -> str | None:
    if row.state is BlockState.NOT_PRESCRIBED:
        if row.observed is not None and not row.observed:
            return None
        return f"- {row.block}: {number(row.observed)}, not prescribed"
    detail = row.state.value
    if row.state is BlockState.BELOW and row.deficit is not None:
        detail = f"below by {number(row.deficit)}"
    elif row.state is BlockState.ABOVE and row.excess is not None:
        detail = f"above by {number(row.excess)}"
    return f"- {row.block}: {number(row.observed)} of {target(row.target)}, {detail}"


def facts(rows: Sequence[BlockResultView]) -> list[str]:
    lines = [line for row in rows if (line := block_line(row)) is not None]
    return ["Per-block facts against the slot target:", *(lines or ["- no blocks"])]


def question_line(question: QuestionView) -> str:
    blocks = ", ".join(question.affected_blocks) or "no blocks"
    kind = "blocking" if question.blocking else "not blocking"
    state = question.answer_state.value
    if question.resolution is not None:
        state = f"{state}, resolved by {question.resolution.kind}"
    if question.answer_text:
        state = f"{state}: {question.answer_text}"
    return f"- {question.code} [{question.id}] about {blocks}, {kind}, {state}"


def questions(
    items: Iterable[QuestionView],
    title: str = "Questions and answers:",
    empty: str = "No questions.",
) -> list[str]:
    lines = [question_line(question) for question in items]
    return [title, *lines] if lines else [empty]


def verdict(view: VerdictView | None) -> str:
    if view is None:
        return "Verdict: none"
    reasons = f" ({', '.join(view.reasons)})" if view.reasons else ""
    return f"Verdict: {view.state}{reasons}"


def draft_text(view: DraftView) -> str:
    lines = [
        f"Draft {view.id} ({view.label}, {view.status}) for {view.slot} on {view.date}, "
        f"{view.variant} variant, origin {view.origin}. "
        f"Expires {view.expires_at:%Y-%m-%d %H:%M %Z}.",
        *facts(view.comparison),
        *questions(view.questions),
        f"Pending reasons: {', '.join(view.pending_reasons) or 'none'}.",
    ]
    if view.label == "preview":
        lines.append("This is a before-eating preview. It is never recorded.")
    else:
        open_questions = [
            q
            for q in view.questions
            if q.blocking and q.answer_state is AnswerState.UNANSWERED and q.resolution is None
        ]
        if open_questions:
            lines.append("Ask the user the unanswered questions. `unknown` is a valid answer.")
        lines.append(APPROVAL)
    return "\n".join(lines)


def simulation_text(view: SimulationView) -> str:
    return "\n".join(
        [
            f"Simulation (preview, nothing saved) for {view.slot} on {view.date}, "
            f"{view.variant} variant.",
            *facts(view.comparison),
            *questions(view.questions),
            f"Pending reasons: {', '.join(view.pending_reasons) or 'none'}.",
        ]
    )


def meal_text(view: MealView) -> str:
    revision = view.revisions[-1]
    lines = [
        f"Meal {view.id}: {view.slot} on {view.date}, {view.status}, revision "
        f"{view.current_revision}, origin {revision.origin}.",
    ]
    if view.status is MealStatus.SKIPPED:
        lines.append("Skipped: counts toward coverage, not adherence.")
        return "\n".join(lines)
    lines.extend(facts(revision.comparison))
    lines.extend(questions(revision.questions))
    lines.append(verdict(revision.verdict))
    return "\n".join(lines)


def daily_line(row: DailyBlockView) -> str | None:
    if not row.prescribed:
        contribution = row.unprescribed_contribution
        if contribution is not None and not contribution:
            return None
        return f"- {row.block}: {number(contribution)} logged, not prescribed"
    pending = ""
    if row.pending_min or row.pending_max:
        pending = f", pending {span(row.pending_min, row.pending_max)}"
    complete = "" if row.complete else ", incomplete (a logged slot leaves it unknown)"
    return (
        f"- {row.block}: deficit {number(row.deficit)}, excess {number(row.excess)}"
        f"{pending}, remaining at least {number(row.remaining_min)}{complete}"
    )


def day_text(view: DayStatusView) -> str:
    lines = [
        f"Day {view.date}, {view.variant} variant. Coverage {view.coverage.numerator} of "
        f"{view.coverage.denominator}.",
        "Slots:",
    ]
    for slot in view.slots:
        kind = "required" if slot.required else "optional"
        detail = f"- {slot.key} ({kind}): {slot.state}"
        if slot.meal_id is not None:
            detail += f", meal {slot.meal_id}, origin {slot.origin}"
        if slot.verdict is not None:
            detail += f", {verdict(slot.verdict).lower()}"
        lines.append(detail)
    if not view.slots:
        lines.append("- no plan covers this date")
    lines.append("Per-block day totals, summed per slot:")
    lines.extend(line for row in view.blocks if (line := daily_line(row)) is not None)
    lines.extend(
        questions(
            (entry.question for entry in view.pending_questions),
            "Pending questions:",
            "No pending questions.",
        )
    )
    return "\n".join(lines)


def plan_text(view: DayPlanView) -> str:
    until = f" until {view.effective_until}" if view.effective_until else ""
    lines = [
        f"Plan version {view.plan_version_id} from {view.effective_from}{until}. "
        f"{view.date} uses the {view.variant} variant.",
        "Slots and block targets:",
    ]
    for slot in view.slots:
        prescribed = [
            f"{block} {target(value).removeprefix('target ')}"
            for block, value in slot.targets.items()
            if value is not None
        ]
        kind = "required" if slot.required else "optional"
        lines.append(
            f"- {slot.key} ({slot.label}, {slot.local_time:%H:%M}, {kind}): "
            f"{', '.join(prescribed) or 'no targets'}"
        )
    return "\n".join(lines)


def blocks_text(blocks: dict[Block, Decimal | None]) -> str:
    known = [f"{block} {number(value)}" for block, value in blocks.items() if value != 0]
    return ", ".join(known) or "no blocks"


def match_line(match: EquivalenceMatch) -> str:
    units = ", ".join(match.accepted_units)
    return (
        f"- {match.name} ({match.preparation}) [{match.equivalence_version_id}]: "
        f"{number(match.reference_amount)} {match.reference_unit} = {blocks_text(match.blocks)}; "
        f"units {units}"
    )


def search_text(view: EquivalenceSearchView) -> str:
    if not view.results:
        return f"No equivalences match {view.query!r}. Use a text or blocks item instead."
    return "\n".join(
        [f"Equivalences for {view.query!r}, best first:", *map(match_line, view.results)]
    )
