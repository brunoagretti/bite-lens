"""Meal commands, stored draft state and views, shared by the REST API and future MCP tools."""

import datetime
from decimal import Decimal
from enum import StrEnum
from typing import Annotated, Literal, Self
from uuid import UUID

from pydantic import BaseModel, Field, model_validator

from bitelens.engine.blocks import Block
from bitelens.engine.difference import BlockState
from bitelens.engine.scaling import Scaling
from bitelens.equivalences.schemas import CompositeMethod, ReferenceUnit, VectorInput
from bitelens.plans.schemas import Variant
from bitelens.questions.policy import AnswerState, QuestionCode, ResolutionKind
from bitelens.schemas import Command, NonNegativeDecimal, PositiveDecimal, ShortText
from bitelens.verdict.pending import MealMode, PendingReason

PWA_ORIGIN = "pwa"
ORIGIN_PATTERN = r"^(pwa|mcp:[a-z0-9][a-z0-9._-]{0,62})$"

type SlotKey = Annotated[str, Field(pattern=r"^[a-z][a-z0-9_]{0,39}$")]
type Note = Annotated[str, Field(min_length=1, max_length=4000)]
type Fraction = Annotated[NonNegativeDecimal, Field(le=1)]


class EvidenceType(StrEnum):
    USER_ENTRY = "user_entry"
    FREE_TEXT = "free_text"
    AGENT_DESCRIPTION = "agent_description"
    COPIED = "copied"


class QuantityEvidence(StrEnum):
    MEASURED = "measured"
    USER_ESTIMATE = "user_estimate"
    AGENT_ESTIMATE = "agent_estimate"
    MODEL_ESTIMATE_REVIEWED = "model_estimate_reviewed"


class ItemRole(StrEnum):
    FOOD = "food"
    ADDED_OIL = "added_oil"
    """Oil or dressing added at serving, apart from oil included in a recipe."""


class Container(StrEnum):
    PLATE = "plate"
    DEEP = "deep"


class AddedOil(StrEnum):
    NONE = "none"


class QuantityInput(Command):
    amount: PositiveDecimal
    unit: ReferenceUnit


class BlocksItem(Command):
    """Block counts: fractions, zero, unknown (`null`) and extras record what happened."""

    kind: Literal["blocks"]
    label: ShortText | None = None
    role: ItemRole = ItemRole.FOOD
    blocks: VectorInput


class FoodItem(Command):
    role: ItemRole = ItemRole.FOOD
    container: Container | None = None
    leftovers: bool = Field(default=False, description="Part of the served food was left")
    evidence: QuantityEvidence = QuantityEvidence.USER_ESTIMATE


class EquivalenceItem(FoodItem):
    kind: Literal["equivalence"]
    equivalence_version_id: UUID
    quantity: QuantityInput


class TextItem(FoodItem):
    """Free text naming one food. The quantity goes in `quantity`, not in the text."""

    kind: Literal["text"]
    text: Annotated[str, Field(min_length=1, max_length=500)]
    quantity: QuantityInput | None = None
    composite: bool = Field(default=False, description="A dish made of several ingredients")


type ItemInput = Annotated[BlocksItem | EquivalenceItem | TextItem, Field(discriminator="kind")]
type AnswerItem = Annotated[BlocksItem | EquivalenceItem, Field(discriminator="kind")]
type ItemList = Annotated[list[ItemInput], Field(min_length=1, max_length=30)]


class DraftInput(Command):
    date: datetime.date
    slot: SlotKey
    mode: MealMode = MealMode.CONSUMED
    evidence_type: EvidenceType = EvidenceType.USER_ENTRY
    evidence_note: Note | None = None
    items: ItemList
    added_oil: AddedOil | None = None


class EditDraftInput(Command):
    """An edit of a confirmed or skipped meal. Without items, the base revision is copied."""

    base_revision: Annotated[int, Field(ge=1)]
    items: ItemList | None = None
    added_oil: AddedOil | None = None
    evidence_type: EvidenceType = EvidenceType.USER_ENTRY
    evidence_note: Note | None = None


class CopyDraftInput(Command):
    """Same as yesterday, or as an explicitly chosen earlier date."""

    date: datetime.date
    slot: SlotKey
    source_date: datetime.date | None = None

    @model_validator(mode="after")
    def earlier_source(self) -> Self:
        if self.source_date is not None and self.source_date >= self.date:
            raise ValueError("the source date must be earlier than the draft date")
        return self


class SkipInput(Command):
    date: datetime.date
    slot: SlotKey


class SimulationInput(Command):
    date: datetime.date
    slot: SlotKey
    items: ItemList
    added_oil: AddedOil | None = None


class AnswerInput(Command):
    question_id: UUID
    state: Literal[AnswerState.ANSWERED, AnswerState.UNKNOWN, AnswerState.SKIPPED]
    text: Annotated[str, Field(max_length=500)] | None = None
    item: AnswerItem | None = None
    consumed_fraction: Fraction | None = None

    @model_validator(mode="after")
    def details_need_an_answer(self) -> Self:
        if self.state is not AnswerState.ANSWERED and (
            self.item is not None or self.consumed_fraction is not None
        ):
            raise ValueError("only an answered question carries an item or a consumed fraction")
        return self


class AnswersInput(Command):
    answers: Annotated[list[AnswerInput], Field(max_length=30)] = Field(default_factory=list)
    manual_blocks: dict[Block | Literal["VEG_C"], NonNegativeDecimal] | None = Field(
        default=None,
        description="Known block totals entered by the user. `null` keeps them, `{}` clears them",
    )
    resolve_question_ids: Annotated[list[UUID], Field(max_length=30)] = Field(
        default_factory=list,
        description="Questions answered `unknown` whose blocks the manual totals cover",
    )


class StoredAnswer(BaseModel):
    state: AnswerState
    text: str | None = None
    item: AnswerItem | None = None
    consumed_fraction: Decimal | None = None
    seq: int


class DraftState(BaseModel):
    """Everything a draft needs to be evaluated again. Revisions keep a copy for edits."""

    items: list[ItemInput]
    added_oil: AddedOil | None = None
    candidates: dict[int, list[UUID]] = Field(default_factory=dict)
    answers: dict[str, StoredAnswer] = Field(default_factory=dict)
    manual_blocks: dict[Block, Decimal] = Field(default_factory=dict)
    manual_resolves: list[str] = Field(default_factory=list)
    question_ids: dict[str, UUID] = Field(default_factory=dict)
    next_seq: int = 1


class DraftStatus(StrEnum):
    OPEN = "open"
    CONFIRMED = "confirmed"


class MealStatus(StrEnum):
    CONFIRMED = "confirmed"
    SKIPPED = "skipped"
    DELETED = "deleted"


class RevisionReason(StrEnum):
    CONFIRM = "confirm"
    SKIP = "skip"
    EDIT = "edit"
    RE_EVALUATION = "re_evaluation"


class DataSource(StrEnum):
    ITEMS = "items"
    MANUAL_BLOCKS = "manual_blocks"
    NONE = "none"


class VerdictState(StrEnum):
    PENDING = "pending"
    COMPUTING = "computing"
    FAILED = "failed"
    STALE = "stale"
    ON_PLAN = "on_plan"
    MINOR_DEVIATION = "minor_deviation"
    OFF_PLAN = "off_plan"


type BlockAmounts = dict[Block, Decimal | None]


class TargetView(BaseModel):
    min: Decimal
    max: Decimal
    weight: Decimal


class BlockResultView(BaseModel):
    block: Block
    target: TargetView | None
    observed: Decimal | None
    state: BlockState
    deficit: Decimal | None
    excess: Decimal | None


class ResolutionView(BaseModel):
    kind: ResolutionKind
    covered_blocks: list[Block]
    meal_revision: int | None = Field(description="Set when a confirmation creates the revision")
    actor_id: UUID


class QuestionView(BaseModel):
    id: UUID
    key: str
    code: QuestionCode
    item_position: int | None
    affected_blocks: list[Block]
    blocking: bool
    answer_state: AnswerState
    answer_text: str | None
    resolution: ResolutionView | None


class EquivalenceUsedView(BaseModel):
    version_id: UUID
    equivalence_id: UUID
    revision: int
    name: str
    preparation: str
    reference_amount: Decimal
    reference_unit: ReferenceUnit
    scaling: Scaling
    composite_method: CompositeMethod
    current: bool = Field(description="False when a newer revision exists or it was archived")


class DraftItemView(BaseModel):
    position: int | None = Field(description="`null` for added oil given as an answer")
    input: ItemInput
    effective: ItemInput = Field(description="The item after answers replaced it")
    equivalence: EquivalenceUsedView | None
    candidates: list[EquivalenceUsedView]
    consumed_fraction: Decimal | None
    proposed_blocks: BlockAmounts = Field(description="Pending estimate while questions are open")
    blocks: BlockAmounts


class VerdictView(BaseModel):
    state: VerdictState
    reasons: list[PendingReason]
    explanation: str | None = None
    error_class: str | None = None
    prompt_version: str | None = None
    model_id: str | None = None
    rules_version: str


class DraftView(BaseModel):
    id: UUID
    label: Literal["draft", "preview"]
    status: DraftStatus
    date: datetime.date
    slot: str
    mode: MealMode
    origin: str
    evidence_type: EvidenceType
    evidence_note: str | None
    created_at: datetime.datetime
    expires_at: datetime.datetime
    base_meal_id: UUID | None
    base_revision: int | None
    meal_id: UUID | None
    plan_version_id: UUID
    variant: Variant
    rules_version: str
    added_oil: AddedOil | None
    items: list[DraftItemView]
    added_oil_item: DraftItemView | None
    manual_blocks: dict[Block, Decimal]
    blocks: BlockAmounts
    comparison: list[BlockResultView]
    questions: list[QuestionView]
    pending_reasons: list[PendingReason]


class SimulationView(BaseModel):
    label: Literal["preview"] = "preview"
    date: datetime.date
    slot: str
    plan_version_id: UUID
    variant: Variant
    rules_version: str
    items: list[DraftItemView]
    blocks: BlockAmounts
    comparison: list[BlockResultView]
    questions: list[QuestionView]
    pending_reasons: list[PendingReason]


class QuantityView(BaseModel):
    amount: Decimal
    unit: ReferenceUnit


class RevisionItemView(BaseModel):
    position: int
    kind: Literal["blocks", "equivalence", "text"]
    role: ItemRole
    text: str | None
    equivalence_version_id: UUID | None
    quantity: QuantityView | None
    consumed_fraction: Decimal | None
    evidence: QuantityEvidence | None
    blocks: BlockAmounts


class RevisionView(BaseModel):
    revision: int
    reason: RevisionReason
    created_at: datetime.datetime
    mode: MealMode
    data_source: DataSource
    evidence_type: EvidenceType | None
    evidence_note: str | None
    plan_version_id: UUID
    slot_id: UUID
    variant: Variant
    rules_version: str
    actor_id: UUID
    origin: str
    draft_id: UUID | None
    items: list[RevisionItemView]
    blocks: BlockAmounts | None
    comparison: list[BlockResultView]
    questions: list[QuestionView]
    verdict: VerdictView | None


class MealView(BaseModel):
    id: UUID
    date: datetime.date
    slot: str
    timezone: str
    status: MealStatus
    origin: str
    current_revision: int
    revisions: list[RevisionView] = Field(description="Edit history, oldest first")


class SlotState(StrEnum):
    CONFIRMED = "confirmed"
    SKIPPED = "skipped"
    WITHOUT_INFORMATION = "without_information"
    NOT_APPLICABLE = "not_applicable"


class SlotStatusView(BaseModel):
    key: str
    label: str
    local_time: datetime.time
    required: bool
    state: SlotState
    meal_id: UUID | None
    revision: int | None
    origin: str | None
    targets: dict[Block, TargetView | None]
    comparison: list[BlockResultView]
    verdict: VerdictView | None


class DailyBlockView(BaseModel):
    block: Block
    prescribed: bool
    deficit: Decimal | None = Field(description="Known deficits of logged slots, summed per slot")
    excess: Decimal | None = Field(description="Known excesses of logged slots, summed per slot")
    complete: bool = Field(description="False when a logged slot leaves this block unknown")
    pending_min: Decimal | None = Field(description="Targets of required slots not yet logged")
    pending_max: Decimal | None
    remaining_min: Decimal | None = Field(description="Known deficit plus pending minimum")
    unprescribed_contribution: Decimal | None = Field(
        description="Amount logged in slots that do not prescribe this block"
    )


class DayQuestionView(BaseModel):
    slot: str
    meal_id: UUID
    question: QuestionView


class CoverageView(BaseModel):
    numerator: int
    denominator: int
    complete: bool


class DayStatusView(BaseModel):
    date: datetime.date
    variant: Variant
    variant_snapshot: bool = Field(description="True once a record froze the day's variant")
    plan_version_id: UUID | None
    rules_version: str
    slots: list[SlotStatusView]
    blocks: list[DailyBlockView]
    pending_questions: list[DayQuestionView]
    coverage: CoverageView


class ReEvaluationMealView(BaseModel):
    meal_id: UUID
    slot: str
    current_variant: Variant
    current: list[BlockResultView]
    proposed: list[BlockResultView]


class ReEvaluationPreview(BaseModel):
    date: datetime.date
    current_variant: Variant
    proposed_variant: Variant
    meals: list[ReEvaluationMealView]
