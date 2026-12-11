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

1. Call get_day_status to see the logged slots and the remaining blocks.
2. Call get_plan for the slot's targets.
3. Build two or three options from my equivalences (search_equivalences) that cover the \
remaining blocks within the slot target.
4. Check each option with simulate_meal and show me its per-block facts.
5. Do not log anything. If I choose an option and eat it, we log it with the log_meal steps.

{NO_ADVICE}"""


def weekly_review_text(start_date: str = "") -> str:
    start = start_date or "seven days ago"
    return f"""Review my week in Bite Lens, starting {start}.

1. Call get_day_status for each of the seven days.
2. Summarize coverage as numerator and denominator per day and for the week.
3. Describe per-block tendencies: deficits and excesses summed per slot, and blocks left \
incomplete by unknown answers.
4. List pending questions and the distribution of verdict states.
5. Point out patterns only when they repeat on several days, with the days they come from.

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
        description="Suggest options for the remaining blocks, checked with simulate_meal.",
    )(plan_next_meal_text)
    server.prompt(
        name="weekly_review",
        title="Weekly review",
        description="Coverage, block tendencies and pending questions for a week, without advice.",
    )(weekly_review_text)
