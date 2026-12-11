"""MCP prompts: guided flows for logging, planning and a weekly review."""

from mcp.server import MCPServer

NO_ADVICE = (
    "Report facts from Bite Lens only. Do not give medical or nutritional advice, diagnoses or "
    "changes to the plan; the plan belongs to the user and their professional."
)


def log_meal_text(description: str = "") -> str:
    meal = f"\n\nWhat I ate: {description}" if description else ""
    return f"""Help me log a meal in Bite Lens.{meal}

1. Call get_plan to find the date's slot keys if you do not know the slot.
2. Turn my description, or your description of my photo, into items. Use search_equivalences to \
find matching entries and their accepted units. Never invent quantities: leave a quantity out \
when I did not give one.
3. Call propose_meal. Pass your description of a photo as `evidence`.
4. Ask me every question the draft returns, in plain words, one message at a time. Record what \
I say with answer_meal_questions. If I do not know, record `unknown`. Only send block totals if \
I state them.
5. Show me the per-block facts and my answers, then ask me to confirm.
6. Only after an explicit yes, call confirm_meal with a new idempotency key, and show the facts \
and the verdict state it returns.

{NO_ADVICE}"""


def plan_next_meal_text(date: str = "", slot: str = "") -> str:
    when = f" on {date}" if date else " today"
    which = f" for the {slot} slot" if slot else " for my next slot"
    return f"""Help me plan what to eat{which}{when} with Bite Lens.

1. Call suggest_next_meal with the date and, if I named one, the slot. Its options come only \
from my own equivalences and saved recipes, and the engine already checked each one against \
the slot's own target.
2. Show me up to three options with their quantities, per-block facts and the blocks still \
below target. Mention entries whose allergens were not reviewed.
3. The day's earlier differences are shown apart. Never move them onto this slot: an earlier \
excess does not lower this target, and an earlier deficit does not raise it.
4. If I want to change an option, check the new plate with simulate_meal and show me its \
per-block facts. Never present a dish or recipe that is not in my equivalence table.
5. Do not log anything. If I choose an option and eat it, we log it with the log_meal steps.

{NO_ADVICE}"""


def weekly_review_text(start_date: str = "") -> str:
    start = f"the week starting Monday {start_date}" if start_date else "the current week"
    argument = f" with start_date {start_date}" if start_date else ""
    return f"""Review {start} in Bite Lens.

1. Call get_week_summary{argument}.
2. Summarize coverage as numerator and denominator per day and for the week. Name partial \
days and days without information as such: a slot without a record is not zero intake.
3. Describe per-block tendencies per slot: deficits and excesses summed per meal, never \
netted, and blocks left unknown.
4. List only the patterns the summary returns, each with its count, denominator and dates. \
Do not suggest causes.
5. List pending questions and the distribution of verdict states.

{NO_ADVICE}"""


def register_prompts(server: MCPServer) -> None:
    server.prompt(
        name="log_meal",
        title="Log a meal",
        description="Log a meal from text or a photo: propose, ask the questions, confirm.",
    )(log_meal_text)
    server.prompt(
        name="plan_next_meal",
        title="Plan the next meal",
        description="Options for the next slot from your equivalences, checked by the engine.",
    )(plan_next_meal_text)
    server.prompt(
        name="weekly_review",
        title="Weekly review",
        description="Coverage, block tendencies and patterns for a week, without advice.",
    )(weekly_review_text)
