"""MCP tools. Each one validates input, resolves the account and calls the shared use cases.

Agents can read, propose, answer, simulate, confirm and skip. There is no tool to change a plan,
a target or an equivalence, to edit a confirmed meal or to delete anything (D09).
"""

import datetime
from typing import Annotated, Literal
from uuid import UUID

from mcp.server import MCPServer
from mcp.server.mcpserver import Context
from mcp_types import CallToolResult, ToolAnnotations
from pydantic import Field
from sqlalchemy.orm import Session

from bitelens.accounts.schemas import AccountView
from bitelens.engine.blocks import Block
from bitelens.mcp import reads, text
from bitelens.mcp.errors import ToolCallError, ToolErrorCode
from bitelens.mcp.runtime import Reply, Runtime, client_origin
from bitelens.mcp.schemas import DayPlanView, EquivalenceSearchView
from bitelens.meals import service as meals
from bitelens.meals.schemas import (
    AnswerInput,
    AnswersInput,
    DayStatusView,
    DraftInput,
    DraftStatus,
    DraftView,
    EvidenceType,
    ItemList,
    MealView,
    Note,
    SimulationInput,
    SimulationView,
    SkipInput,
    SlotKey,
)
from bitelens.questions.policy import AnswerState
from bitelens.schemas import NonNegativeDecimal
from bitelens.summaries.day import day_status
from bitelens.summaries.schemas import NextMealSuggestionsView, WeekSummaryView
from bitelens.summaries.suggestions import DEFAULT_OPTIONS, MAX_OPTIONS, next_meal_suggestions
from bitelens.summaries.week import monday_of, week_summary
from bitelens.verdict.pending import MealMode

READ = ToolAnnotations(read_only_hint=True, open_world_hint=False)
NON_IDEMPOTENT_WRITE = ToolAnnotations(
    read_only_hint=False, destructive_hint=False, idempotent_hint=False, open_world_hint=False
)
REPEATABLE_WRITE = ToolAnnotations(
    read_only_hint=False, destructive_hint=False, idempotent_hint=True, open_world_hint=False
)

type DateArg = Annotated[
    datetime.date | None,
    Field(description="Local date as YYYY-MM-DD. Defaults to today in the account's time zone"),
]
type SlotArg = Annotated[SlotKey, Field(description="Slot key from get_plan, such as `lunch`")]
type DraftId = Annotated[UUID, Field(description="`id` returned by propose_meal")]
type IdempotencyKey = Annotated[
    str,
    Field(
        pattern=r"^[\x21-\x7e]{1,200}$",
        description="A new random key per intended write. Repeating it returns the first result",
    ),
]
type Items = Annotated[
    ItemList,
    Field(
        description=(
            "One entry per food. `text`: the food in words with an optional separate "
            "`quantity` ({amount, unit}). `equivalence`: an `equivalence_version_id` from "
            "search_equivalences with a quantity in one of its accepted units. `blocks`: block "
            "counts the user stated. Amounts are decimal strings or integers. Use role "
            "`added_oil` only for oil or dressing the user said was added at serving, and "
            "evidence `agent_estimate` for quantities you estimated from a photo"
        )
    ),
]

ORIGIN_NOTE = "Records are saved with the origin `mcp:<client>` and stay editable in the PWA."


def origin_of(ctx: Context) -> str:
    params = ctx.session.client_params
    return client_origin(params.client_info.name if params is not None else None)


def mcp_draft(db: Session, account: AccountView, draft_id: UUID) -> DraftView:
    """A draft this channel may answer and confirm: started from MCP and not a meal edit."""
    draft = meals.get_draft(db, account, draft_id)
    if draft.base_meal_id is not None:
        raise ToolCallError(
            ToolErrorCode.DRAFT_NOT_ALLOWED,
            "This draft edits a confirmed meal. Meal edits happen in the PWA",
            draft="edit",
        )
    if not draft.origin.startswith("mcp:"):
        raise ToolCallError(
            ToolErrorCode.DRAFT_NOT_ALLOWED, "This draft was started in the PWA", draft="pwa"
        )
    return draft


def unasked(draft: DraftView) -> dict[str, str]:
    """Blocking questions without any recorded answer, by question ID.

    Only for a draft that could be confirmed now. A confirmed, expired or preview draft gets
    the use case's own replay or error instead.
    """
    if (
        draft.status is not DraftStatus.OPEN
        or draft.mode is not MealMode.CONSUMED
        or draft.expires_at <= datetime.datetime.now(datetime.UTC)
    ):
        return {}
    return {
        str(question.id): question.code.value
        for question in draft.questions
        if question.blocking
        and question.answer_state is AnswerState.UNANSWERED
        and question.resolution is None
    }


def draft_reply(view: DraftView) -> Reply:
    return Reply(view, text.draft_text(view), (view.id,))


def meal_reply(view: MealView, *extra: UUID) -> Reply:
    return Reply(view, text.meal_text(view), (view.id, *extra))


def register_tools(server: MCPServer, runtime: Runtime) -> None:
    @server.tool(
        title="Get the plan for a date",
        annotations=READ,
        description=(
            "The plan version in effect on a date, the day's variant (training or rest) and "
            "each slot with its block targets. Use it to find slot keys before logging."
        ),
    )
    def get_plan(ctx: Context, date: DateArg = None) -> Annotated[CallToolResult, DayPlanView]:
        def work(db: Session, account: AccountView, origin: str) -> Reply:
            view = reads.day_plan(db, account, reads.day_or_today(account, date))
            return Reply(view, text.plan_text(view), (view.plan_version_id,))

        return runtime.call("get_plan", origin_of(ctx), work)

    @server.tool(
        title="Get the day status",
        annotations=READ,
        description=(
            "Logged meals per slot, per-block day totals (deficit, excess, pending and remaining "
            "blocks), pending questions, coverage and verdicts. Same numbers as the PWA."
        ),
    )
    def get_day_status(
        ctx: Context, date: DateArg = None
    ) -> Annotated[CallToolResult, DayStatusView]:
        def work(db: Session, account: AccountView, origin: str) -> Reply:
            view = day_status(db, account, reads.day_or_today(account, date))
            ids = [slot.meal_id for slot in view.slots if slot.meal_id is not None]
            if view.plan_version_id is not None:
                ids.insert(0, view.plan_version_id)
            return Reply(view, text.day_text(view), ids)

        return runtime.call("get_day_status", origin_of(ctx), work)

    @server.tool(
        title="Get the week summary",
        annotations=READ,
        description=(
            "Monday to Sunday: coverage with numerator and denominator per day and for the "
            "week, per-block tendencies per slot (deficit and excess summed per meal, never "
            "netted), patterns that meet the threshold with their count, denominator and dates, "
            "verdict states and pending questions. It only counts and sums: a slot without a "
            "record is never zero intake, and days after today are not counted."
        ),
    )
    def get_week_summary(
        ctx: Context,
        start_date: Annotated[
            datetime.date | None,
            Field(description="The week's Monday as YYYY-MM-DD. Defaults to the current week"),
        ] = None,
    ) -> Annotated[CallToolResult, WeekSummaryView]:
        def work(db: Session, account: AccountView, origin: str) -> Reply:
            start = start_date or monday_of(meals.local_today(account))
            view = week_summary(db, account, start)
            plans = {day.plan_version_id for day in view.days if day.plan_version_id is not None}
            ids = [
                slot.meal_id for day in view.days for slot in day.slots if slot.meal_id is not None
            ]
            return Reply(view, text.week_text(view), [*sorted(plans, key=str), *ids])

        return runtime.call("get_week_summary", origin_of(ctx), work)

    @server.tool(
        title="Suggest the next meal",
        annotations=READ,
        description=(
            "Options for one slot built only from the user's own equivalences and saved "
            "recipes, each with quantities, a reason and the blocks still below target, and each "
            "checked by the engine against the slot's own target. Saves nothing. The day's "
            "earlier differences are shown apart and never change the target. Options assume "
            "no oil is added beyond the listed items. Present them as options from the user's "
            "table, never as advice, and never add dishes that are not in the result."
        ),
    )
    def suggest_next_meal(
        ctx: Context,
        date: DateArg = None,
        slot: Annotated[
            SlotKey | None,
            Field(description="Slot key. Defaults to the first required slot without a record"),
        ] = None,
        limit: Annotated[
            int, Field(ge=1, le=MAX_OPTIONS, description="How many options to return")
        ] = DEFAULT_OPTIONS,
        exclude_equivalence_ids: Annotated[
            list[UUID] | None,
            Field(
                max_length=50,
                description="Equivalence IDs to leave out, such as foods the user does not have",
            ),
        ] = None,
    ) -> Annotated[CallToolResult, NextMealSuggestionsView]:
        def work(db: Session, account: AccountView, origin: str) -> Reply:
            view = next_meal_suggestions(
                db,
                account,
                reads.day_or_today(account, date),
                slot,
                limit=limit,
                exclude=exclude_equivalence_ids or (),
            )
            ids = [view.plan_version_id]
            ids.extend(
                item.item.equivalence_version_id for option in view.options for item in option.items
            )
            return Reply(view, text.suggestions_text(view), list(dict.fromkeys(ids)))

        return runtime.call("suggest_next_meal", origin_of(ctx), work)

    @server.tool(
        title="Get a meal",
        annotations=READ,
        description=(
            "A logged meal with its items, equivalences, blocks, answers, origin, verdict and "
            "edit history (revisions, oldest first)."
        ),
    )
    def get_meal(
        ctx: Context,
        meal_id: Annotated[UUID, Field(description="Meal ID from get_day_status")],
    ) -> Annotated[CallToolResult, MealView]:
        def work(db: Session, account: AccountView, origin: str) -> Reply:
            return meal_reply(meals.get_meal(db, account, meal_id))

        return runtime.call("get_meal", origin_of(ctx), work, requested=(meal_id,))

    @server.tool(
        title="Search equivalences",
        annotations=READ,
        description=(
            "Search the user's equivalence table in Spanish, best match first. Each result has "
            "its block vector for the reference amount and the units a quantity can use."
        ),
    )
    def search_equivalences(
        ctx: Context,
        query: Annotated[
            str, Field(min_length=1, max_length=200, description="Food name, such as `arroz`")
        ],
        block: Annotated[
            Block | None, Field(description="Only entries with a positive amount of this block")
        ] = None,
    ) -> Annotated[CallToolResult, EquivalenceSearchView]:
        def work(db: Session, account: AccountView, origin: str) -> Reply:
            results = reads.search(db, account, query, block)
            view = EquivalenceSearchView(query=query, block=block, results=results)
            return Reply(view, text.search_text(view), [r.equivalence_version_id for r in results])

        return runtime.call("search_equivalences", origin_of(ctx), work)

    @server.tool(
        title="Propose a meal (draft)",
        annotations=NON_IDEMPOTENT_WRITE,
        description=(
            "Create a draft from the user's description and compute its blocks. Saves no meal. "
            "Returns `id`, the per-block difference against the slot target and the questions "
            "Bite Lens needs answered. Ask the user every question in the chat; never answer "
            "for them. For a photo in the chat, describe the items yourself and pass the "
            "description as `evidence`; the photo is not sent. Mode `before_eating` makes a "
            "preview that is never recorded. " + ORIGIN_NOTE
        ),
    )
    def propose_meal(
        ctx: Context,
        slot: SlotArg,
        items: Items,
        date: DateArg = None,
        mode: Annotated[
            MealMode, Field(description="`consumed` to log, `before_eating` for a preview")
        ] = MealMode.CONSUMED,
        evidence: Annotated[
            Note | None,
            Field(description="Your description of the user's photo or message, if any"),
        ] = None,
    ) -> Annotated[CallToolResult, DraftView]:
        def work(db: Session, account: AccountView, origin: str) -> Reply:
            command = DraftInput(
                date=reads.day_or_today(account, date),
                slot=slot,
                mode=mode,
                evidence_type=EvidenceType.AGENT_DESCRIPTION
                if evidence
                else EvidenceType.FREE_TEXT,
                evidence_note=evidence,
                items=items,
            )
            return draft_reply(meals.create_draft(db, account, command, origin=origin))

        return runtime.call("propose_meal", origin_of(ctx), work)

    @server.tool(
        title="Answer the draft's questions",
        annotations=REPEATABLE_WRITE,
        description=(
            "Record the user's answers and evaluate the draft again. Send only what the user "
            "said: state `answered` (with an item or consumed fraction when the question needs "
            "one), `unknown` when the user does not know, or `skipped`. `unknown` stays unknown; "
            "it is never turned into a default. If the user gives block totals, send them as "
            "`manual_blocks` and list the `unknown` questions they settle in "
            "`resolve_question_ids`. Returns the draft with its remaining questions."
        ),
    )
    def answer_meal_questions(
        ctx: Context,
        draft_id: DraftId,
        answers: Annotated[
            list[AnswerInput] | None,
            Field(max_length=30, description="One entry per question ID from the draft"),
        ] = None,
        manual_blocks: Annotated[
            dict[Block | Literal["VEG_C"], NonNegativeDecimal] | None,
            Field(description="Block totals the user stated. `{}` clears earlier totals"),
        ] = None,
        resolve_question_ids: Annotated[
            list[UUID] | None,
            Field(max_length=30, description="Questions answered `unknown` that the totals cover"),
        ] = None,
    ) -> Annotated[CallToolResult, DraftView]:
        def work(db: Session, account: AccountView, origin: str) -> Reply:
            mcp_draft(db, account, draft_id)
            command = AnswersInput(
                answers=answers or [],
                manual_blocks=dict(manual_blocks) if manual_blocks is not None else None,
                resolve_question_ids=resolve_question_ids or [],
            )
            view = meals.answer_questions(db, account, draft_id, command, origin=origin)
            return draft_reply(view)

        return runtime.call("answer_meal_questions", origin_of(ctx), work, requested=(draft_id,))

    @server.tool(
        title="Confirm a meal",
        annotations=REPEATABLE_WRITE,
        description=(
            "Save a draft as a consumed meal. Call it only after showing the user the per-block "
            "summary and their answers and receiving an explicit yes in the chat. Every "
            "blocking question needs an answer first, even `unknown`. Returns the per-block "
            "facts at once; the verdict comes back `pending` with its reasons or `computing`, "
            "and get_meal returns it later. Repeating the same key returns the same meal. "
            + ORIGIN_NOTE
        ),
    )
    def confirm_meal(
        ctx: Context, draft_id: DraftId, idempotency_key: IdempotencyKey
    ) -> Annotated[CallToolResult, MealView]:
        def work(db: Session, account: AccountView, origin: str) -> Reply:
            if pending := unasked(mcp_draft(db, account, draft_id)):
                raise ToolCallError(
                    ToolErrorCode.QUESTION_PENDING,
                    "Blocking questions have no answer yet",
                    **pending,
                )
            view = meals.confirm_draft(
                db, account, draft_id, idempotency_key=idempotency_key, origin=origin
            )
            return meal_reply(view, draft_id)

        return runtime.call("confirm_meal", origin_of(ctx), work, requested=(draft_id,))

    @server.tool(
        title="Retry a meal verdict",
        annotations=NON_IDEMPOTENT_WRITE,
        description="Queue a new verdict for the current revision after a failure.",
    )
    def retry_verdict(
        ctx: Context,
        meal_id: Annotated[UUID, Field(description="Meal ID from get_day_status")],
    ) -> Annotated[CallToolResult, MealView]:
        def work(db: Session, account: AccountView, origin: str) -> Reply:
            return meal_reply(meals.retry_verdict(db, account, meal_id))

        return runtime.call("retry_verdict", origin_of(ctx), work, requested=(meal_id,))

    @server.tool(
        title="Simulate a meal",
        annotations=READ,
        description=(
            "The per-block difference of a planned plate against the slot target. Saves "
            "nothing. Use it before eating and to check options while planning."
        ),
    )
    def simulate_meal(
        ctx: Context, slot: SlotArg, items: Items, date: DateArg = None
    ) -> Annotated[CallToolResult, SimulationView]:
        def work(db: Session, account: AccountView, origin: str) -> Reply:
            command = SimulationInput(
                date=reads.day_or_today(account, date), slot=slot, items=items
            )
            view = meals.simulate(db, account, command)
            return Reply(view, text.simulation_text(view), (view.plan_version_id,))

        return runtime.call("simulate_meal", origin_of(ctx), work)

    @server.tool(
        title="Skip a meal",
        annotations=REPEATABLE_WRITE,
        description=(
            "Record that the user did not eat the slot's meal, after they said so. It counts "
            "toward coverage, not adherence. Repeating the same key returns the same record. "
            + ORIGIN_NOTE
        ),
    )
    def skip_meal(
        ctx: Context, slot: SlotArg, idempotency_key: IdempotencyKey, date: DateArg = None
    ) -> Annotated[CallToolResult, MealView]:
        def work(db: Session, account: AccountView, origin: str) -> Reply:
            command = SkipInput(date=reads.day_or_today(account, date), slot=slot)
            view = meals.skip_meal(
                db, account, command, idempotency_key=idempotency_key, origin=origin
            )
            return meal_reply(view)

        return runtime.call("skip_meal", origin_of(ctx), work)
