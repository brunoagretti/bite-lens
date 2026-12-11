"""Tool error codes. Each failure names what went wrong and what the agent can do next."""

from enum import StrEnum

from pydantic import BaseModel, Field, ValidationError

from bitelens.errors import DomainError, ErrorCode


class ToolErrorCode(StrEnum):
    ACCOUNT_UNAVAILABLE = "account_unavailable"
    INVALID_ARGUMENTS = "invalid_arguments"
    NO_PLAN = "no_plan"
    SLOT_NOT_IN_PLAN = "slot_not_in_plan"
    SLOT_TAKEN = "slot_taken"
    NO_OPEN_SLOT = "no_open_slot"
    FUTURE_DATE = "future_date"
    DRAFT_NOT_FOUND = "draft_not_found"
    DRAFT_EXPIRED = "draft_expired"
    DRAFT_ALREADY_CONFIRMED = "draft_already_confirmed"
    DRAFT_IS_PREVIEW = "draft_is_preview"
    DRAFT_NOT_ALLOWED = "draft_not_allowed"
    QUESTION_NOT_FOUND = "question_not_found"
    QUESTION_PENDING = "question_pending"
    INVALID_ANSWER = "invalid_answer"
    MEAL_NOT_FOUND = "meal_not_found"
    IDEMPOTENCY_KEY_REUSED = "idempotency_key_reused"
    NOT_FOUND = "not_found"
    CONFLICT = "conflict"


HINTS: dict[ToolErrorCode, str] = {
    ToolErrorCode.ACCOUNT_UNAVAILABLE: (
        "Check BITELENS_MCP_ACCOUNT and run `uv run python -m bitelens.seed` for the demo account."
    ),
    ToolErrorCode.INVALID_ARGUMENTS: "Fix the listed fields and call the tool again.",
    ToolErrorCode.NO_PLAN: "No plan covers this date. The plan is set up in the PWA.",
    ToolErrorCode.SLOT_NOT_IN_PLAN: "Call get_plan for the slot keys of this date.",
    ToolErrorCode.SLOT_TAKEN: (
        "The slot already has a meal. Call get_day_status to see it. Edits happen in the PWA."
    ),
    ToolErrorCode.NO_OPEN_SLOT: (
        "Every required slot of this date has a record. Pass a slot or another date."
    ),
    ToolErrorCode.FUTURE_DATE: "Meals are recorded for today or earlier dates only.",
    ToolErrorCode.DRAFT_NOT_FOUND: "Call propose_meal to start a new draft.",
    ToolErrorCode.DRAFT_EXPIRED: (
        "Drafts expire after 24 hours. Call propose_meal again with the same items."
    ),
    ToolErrorCode.DRAFT_ALREADY_CONFIRMED: (
        "Call get_meal or get_day_status. Repeat confirm_meal only with the original key."
    ),
    ToolErrorCode.DRAFT_IS_PREVIEW: (
        "A before_eating draft is a preview. Propose the meal again with mode consumed."
    ),
    ToolErrorCode.DRAFT_NOT_ALLOWED: (
        "Agents work only on drafts started from MCP. Edits and PWA drafts stay in the PWA."
    ),
    ToolErrorCode.QUESTION_NOT_FOUND: "Use a question ID from the latest draft result.",
    ToolErrorCode.QUESTION_PENDING: (
        "Ask the user each listed question, record the answers with answer_meal_questions "
        "(unknown is a valid answer), show the summary and get an explicit yes."
    ),
    ToolErrorCode.INVALID_ANSWER: (
        "The answer does not fit this question. Check its code and affected blocks."
    ),
    ToolErrorCode.MEAL_NOT_FOUND: "Call get_day_status for the meal IDs of a date.",
    ToolErrorCode.IDEMPOTENCY_KEY_REUSED: "Use a new idempotency key for a different request.",
    ToolErrorCode.NOT_FOUND: "Check the IDs and dates in the request.",
    ToolErrorCode.CONFLICT: "Read the current state and try again.",
}

# Service errors name their reason in `fields` (S03-17). The pair picks the tool code.
FIELD_CODES: dict[tuple[str, str], ToolErrorCode] = {
    ("date", "no_plan"): ToolErrorCode.NO_PLAN,
    ("plan", "not_found"): ToolErrorCode.NO_PLAN,
    ("date", "future"): ToolErrorCode.FUTURE_DATE,
    ("slot", "not_in_plan"): ToolErrorCode.SLOT_NOT_IN_PLAN,
    ("slot", "taken"): ToolErrorCode.SLOT_TAKEN,
    ("slot", "none_open"): ToolErrorCode.NO_OPEN_SLOT,
    ("draft", "not_found"): ToolErrorCode.DRAFT_NOT_FOUND,
    ("draft", "expired"): ToolErrorCode.DRAFT_EXPIRED,
    ("draft", "confirmed"): ToolErrorCode.DRAFT_ALREADY_CONFIRMED,
    ("draft", "preview"): ToolErrorCode.DRAFT_IS_PREVIEW,
    ("question", "not_found"): ToolErrorCode.QUESTION_NOT_FOUND,
    ("meal", "not_found"): ToolErrorCode.MEAL_NOT_FOUND,
    ("idempotency_key", "reused"): ToolErrorCode.IDEMPOTENCY_KEY_REUSED,
}

FALLBACK_CODES: dict[ErrorCode, ToolErrorCode] = {
    ErrorCode.NOT_FOUND: ToolErrorCode.NOT_FOUND,
    ErrorCode.CONFLICT: ToolErrorCode.CONFLICT,
    ErrorCode.UNAUTHENTICATED: ToolErrorCode.ACCOUNT_UNAVAILABLE,
}


class ToolErrorView(BaseModel):
    code: ToolErrorCode
    message: str
    hint: str
    fields: dict[str, str] = Field(default_factory=dict)


class ToolCallError(Exception):
    """A refusal decided by the MCP layer, or a service error translated to a tool code."""

    def __init__(self, code: ToolErrorCode, message: str, **fields: str) -> None:
        super().__init__(message)
        self.code = code
        self.fields = fields

    def view(self) -> ToolErrorView:
        return ToolErrorView(
            code=self.code, message=str(self), hint=HINTS[self.code], fields=self.fields
        )


def from_domain(exc: DomainError) -> ToolCallError:
    for pair in exc.fields.items():
        if pair in FIELD_CODES:
            return ToolCallError(FIELD_CODES[pair], str(exc), **exc.fields)
    if "question" in exc.fields:
        # An answer the question rules rejected names the question key.
        return ToolCallError(ToolErrorCode.INVALID_ANSWER, str(exc), **exc.fields)
    code = FALLBACK_CODES.get(exc.code, ToolErrorCode.INVALID_ARGUMENTS)
    return ToolCallError(code, str(exc), **exc.fields)


def from_validation(exc: ValidationError) -> ToolCallError:
    # Field paths and error types only: messages can echo submitted values.
    fields = {
        ".".join(map(str, error["loc"])) or "arguments": error["type"] for error in exc.errors()
    }
    return ToolCallError(ToolErrorCode.INVALID_ARGUMENTS, "Invalid arguments", **fields)
