"""Claude Messages adapter with one HTTP request per worker attempt."""

import asyncio
from datetime import UTC, datetime
from decimal import Decimal
from email.utils import parsedate_to_datetime
from importlib.resources import files

import httpx2
from pydantic import BaseModel, Field, ValidationError

from bitelens.jobs.queue import JobError
from bitelens.verdict.judge import (
    PROMPT_VERSION,
    AttemptError,
    JudgeFacts,
    JudgeOutput,
    JudgeResult,
    Usage,
)

MAX_OUTPUT_TOKENS = 700
MILLION = Decimal(1_000_000)


class ResponseUsage(BaseModel):
    input_tokens: int = Field(ge=0)
    output_tokens: int = Field(ge=0)


class Content(BaseModel):
    type: str
    text: str | None = None


class Message(BaseModel):
    stop_reason: str
    content: list[Content]
    usage: ResponseUsage


def retry_after_seconds(value: str | None) -> float:
    if not value:
        return 0
    if value.isascii() and value.isdecimal():
        return float(value)
    try:
        parsed = parsedate_to_datetime(value)
        return max(0, (parsed - datetime.now(UTC)).total_seconds())
    except OverflowError, TypeError, ValueError:
        return 0


class AnthropicJudge:
    provider = "anthropic"
    prompt_version = PROMPT_VERSION

    def __init__(
        self,
        api_key: str,
        model_id: str,
        *,
        input_usd: Decimal,
        output_usd: Decimal,
    ) -> None:
        self._api_key = api_key
        self.model_id = model_id
        self._input_usd = input_usd
        self._output_usd = output_usd
        self._prompt = (
            files("bitelens.verdict").joinpath(f"{PROMPT_VERSION}.txt").read_text("utf-8")
        )

    def reserve(self, facts: JudgeFacts) -> Decimal:
        # UTF-8 bytes, plus headroom for message framing, give a conservative local estimate.
        input_bound = len(self._prompt.encode()) + len(facts.model_dump_json().encode()) + 1024
        return (input_bound * self._input_usd + MAX_OUTPUT_TOKENS * self._output_usd) / MILLION

    def judge(self, facts: JudgeFacts, timeout: float) -> JudgeResult:
        return asyncio.run(self._judge(facts, timeout))

    async def _judge(self, facts: JudgeFacts, timeout: float) -> JudgeResult:
        try:
            async with asyncio.timeout(timeout), httpx2.AsyncClient(trust_env=False) as client:
                response = await client.post(
                    "https://api.anthropic.com/v1/messages",
                    headers={"x-api-key": self._api_key, "anthropic-version": "2023-06-01"},
                    json={
                        "model": self.model_id,
                        "system": self._prompt,
                        "messages": [{"role": "user", "content": facts.model_dump_json()}],
                        "max_tokens": MAX_OUTPUT_TOKENS,
                        "temperature": 0,
                    },
                    timeout=timeout,
                )
        except TimeoutError, httpx2.TimeoutException:
            raise AttemptError(JobError.TIMEOUT) from None
        except httpx2.TransportError:
            raise AttemptError(JobError.UNAVAILABLE) from None

        if response.status_code == 429:
            raise AttemptError(
                JobError.RATE_LIMIT,
                retry_after=retry_after_seconds(response.headers.get("retry-after")),
            )
        if response.status_code >= 500:
            raise AttemptError(
                JobError.UNAVAILABLE,
                retry_after=retry_after_seconds(response.headers.get("retry-after")),
            )
        if response.status_code in {401, 402, 403}:
            raise AttemptError(JobError.AUTHORIZATION)
        if response.status_code != 200:
            raise AttemptError(JobError.VALIDATION)
        try:
            message = Message.model_validate_json(response.content)
        except ValidationError:
            raise AttemptError(JobError.INVALID_OUTPUT) from None
        usage = Usage(
            message.usage.input_tokens,
            message.usage.output_tokens,
            (
                message.usage.input_tokens * self._input_usd
                + message.usage.output_tokens * self._output_usd
            )
            / MILLION,
        )
        if message.stop_reason == "refusal":
            raise AttemptError(JobError.REFUSED, usage=usage)
        if message.stop_reason != "end_turn":
            raise AttemptError(JobError.INVALID_OUTPUT, usage=usage)
        try:
            output = JudgeOutput.model_validate_json(
                "\n".join(block.text for block in message.content if block.text is not None)
            )
        except ValidationError:
            raise AttemptError(JobError.INVALID_OUTPUT, usage=usage) from None
        return JudgeResult(output, self.prompt_version, self.model_id, facts.rules_version, usage)
