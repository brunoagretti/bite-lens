from decimal import Decimal
from uuid import UUID

import httpx2
import pytest
from pydantic import SecretStr

from bitelens.engine.blocks import Block
from bitelens.engine.difference import Target, compare_block
from bitelens.jobs.queue import JobError
from bitelens.meals.views import result_view
from bitelens.settings import Settings
from bitelens.verdict.anthropic import AnthropicJudge
from bitelens.verdict.judge import (
    AttemptError,
    BlockFact,
    FakeJudge,
    JudgeFacts,
    validate_result,
)
from bitelens.worker.service import configured_judge


@pytest.fixture
def facts() -> JudgeFacts:
    fact = compare_block(Block.PROT, Target(Decimal(1), Decimal(1)), Decimal(1))
    return JudgeFacts(
        blocks=[BlockFact(**result_view(fact).model_dump(), evidence=["synthetic"])],
        slot="lunch",
        required=True,
        variant="rest",
        plan_version=UUID(int=0),
        items=[],
        questions=[],
        rules_version="blocks-v1",
    )


def test_fake_is_default_and_test_configuration_cannot_enable_paid_adapter() -> None:
    assert isinstance(configured_judge(Settings(environment="development")), FakeJudge)
    assert configured_judge(Settings(environment="production")) is None
    assert configured_judge(Settings(judge_provider="anthropic")) is None
    assert isinstance(
        configured_judge(
            Settings(
                environment="test",
                judge_provider="anthropic",
                anthropic_api_key=SecretStr("synthetic"),
                anthropic_model_id="synthetic",
                anthropic_input_usd_per_million=Decimal(1),
                anthropic_output_usd_per_million=Decimal(1),
            )
        ),
        FakeJudge,
    )


def test_citation_that_disagrees_with_engine_facts_is_invalid(facts: JudgeFacts) -> None:
    judge = FakeJudge()
    result = judge.judge(facts, 60)
    result.output.cited_blocks[0].direction = "above"
    with pytest.raises(AttemptError, match=JobError.INVALID_OUTPUT):
        validate_result(facts, judge, result)


@pytest.mark.parametrize(
    ("status", "stop_reason", "error"),
    [
        (200, "end_turn", None),
        (200, "refusal", JobError.REFUSED),
        (200, "max_tokens", JobError.INVALID_OUTPUT),
        (401, None, JobError.AUTHORIZATION),
        (429, None, JobError.RATE_LIMIT),
        (503, None, JobError.UNAVAILABLE),
    ],
)
def test_anthropic_adapter_uses_one_request_and_classifies_response(
    monkeypatch: pytest.MonkeyPatch,
    facts: JudgeFacts,
    status: int,
    stop_reason: str | None,
    error: JobError | None,
) -> None:
    requests: list[httpx2.Request] = []

    def respond(request: httpx2.Request) -> httpx2.Response:
        requests.append(request)
        output = FakeJudge().judge(facts, 60).output.model_dump_json()
        return httpx2.Response(
            status,
            headers={"Retry-After": "37"},
            json={
                "stop_reason": stop_reason,
                "content": [{"type": "text", "text": output}],
                "usage": {"input_tokens": 50, "output_tokens": 20},
            },
        )

    client = httpx2.AsyncClient(transport=httpx2.MockTransport(respond))

    def mock_client(*, trust_env: bool) -> httpx2.AsyncClient:
        assert not trust_env
        return client

    monkeypatch.setattr(httpx2, "AsyncClient", mock_client)
    judge = AnthropicJudge(
        "synthetic", "synthetic-model", input_usd=Decimal(1), output_usd=Decimal(2)
    )
    if error is None:
        result = judge.judge(facts, 60)
        validate_result(facts, judge, result)
        assert result.usage.cost_usd == Decimal("0.00009")
    else:
        with pytest.raises(AttemptError, match=error) as raised:
            judge.judge(facts, 60)
        assert raised.value.retry_after == (37 if status in {429, 503} else 0)
        if stop_reason == "refusal":
            assert raised.value.usage.output_tokens == 20

    [request] = requests
    assert request.url.path == "/v1/messages"
    assert b"Evalu" in request.content
    assert b"account_id" not in request.content
