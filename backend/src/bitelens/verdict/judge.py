"""Provider-neutral contract for judging immutable meal facts."""

import re
from dataclasses import dataclass
from decimal import Decimal
from typing import Annotated, Literal, Protocol
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from bitelens.engine.blocks import Block
from bitelens.jobs.queue import JobError
from bitelens.meals.schemas import BlockResultView

PROMPT_VERSION = "judge-v1"
type Label = Literal["on_plan", "minor_deviation", "off_plan"]
type Direction = Literal["below", "within", "above"]

DIRECTIONS = {
    "below": "por debajo del objetivo",
    "within": "dentro del objetivo",
    "above": "por encima del objetivo",
}


class BlockFact(BlockResultView):
    evidence: list[str]


class ItemFact(BaseModel):
    name: str | None
    equivalence_version: UUID | None
    evidence: str | None


class QuestionFact(BaseModel):
    code: str
    blocks: list[str]
    answer: str
    resolution: str | None
    covered_blocks: list[str]


class JudgeFacts(BaseModel):
    blocks: list[BlockFact]
    slot: str
    required: bool
    variant: str
    plan_version: UUID
    items: list[ItemFact]
    questions: list[QuestionFact]
    rules_version: str


class Citation(BaseModel):
    model_config = ConfigDict(extra="forbid")
    block: Block
    direction: Direction


class JudgeOutput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    verdict: Label
    explanation: Annotated[str, Field(min_length=1, max_length=400)]
    cited_blocks: Annotated[list[Citation], Field(min_length=1, max_length=len(Block))]


@dataclass(frozen=True, slots=True)
class Usage:
    input_tokens: int | None = None
    output_tokens: int | None = None
    cost_usd: Decimal | None = None


@dataclass(frozen=True, slots=True)
class JudgeResult:
    output: JudgeOutput
    prompt_version: str
    model_id: str
    rules_version: str
    usage: Usage


class AttemptError(Exception):
    def __init__(
        self,
        code: JobError,
        *,
        retry_after: float = 0,
        usage: Usage = Usage(),
    ) -> None:
        super().__init__(code)
        self.code = code
        self.retry_after = retry_after
        self.usage = usage


class Judge(Protocol):
    provider: str
    model_id: str
    prompt_version: str

    def judge(self, facts: JudgeFacts, timeout: float) -> JudgeResult: ...


def validate_result(facts: JudgeFacts, judge: Judge, result: JudgeResult) -> None:
    output = result.output
    claims = {claim.block: claim.direction for claim in output.cited_blocks}
    states = {fact.block: fact.state for fact in facts.blocks}
    mentioned = set(re.findall(r"\b(?:PROT|CHO|VEG_A|VEG_B|FAT|FRUIT)\b", output.explanation))
    if (
        result.model_id != judge.model_id
        or result.prompt_version != judge.prompt_version
        or result.rules_version != facts.rules_version
        or len(claims) != len(output.cited_blocks)
        or claims.keys() != mentioned
        or any(states.get(block) != direction for block, direction in claims.items())
    ):
        raise AttemptError(JobError.INVALID_OUTPUT, usage=result.usage)


class FakeJudge:
    provider = "fake"
    model_id = "block-directions-v1"
    prompt_version = PROMPT_VERSION

    def judge(self, facts: JudgeFacts, timeout: float) -> JudgeResult:
        outside = [fact for fact in facts.blocks if fact.state in {"below", "above"}]
        verdict: Label = "on_plan"
        if outside:
            verdict = (
                "off_plan"
                if any(
                    (fact.deficit or fact.excess or 0) >= 1
                    or (fact.state == "below" and fact.observed == 0)
                    for fact in outside
                )
                else "minor_deviation"
            )

        citations = [
            Citation(block=fact.block, direction=fact.state.value)
            for fact in (outside or facts.blocks)
            if fact.state in {"below", "within", "above"}
        ]
        output = JudgeOutput(
            verdict=verdict,
            explanation="; ".join(
                f"{claim.block} quedó {DIRECTIONS[claim.direction]}" for claim in citations
            )
            + ".",
            cited_blocks=citations,
        )
        return JudgeResult(
            output, self.prompt_version, self.model_id, facts.rules_version, Usage(0, 0, Decimal(0))
        )
