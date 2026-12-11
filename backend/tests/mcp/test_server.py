"""Tool surface, resources, prompts, client origin and start-up checks."""

import json
import re
from typing import Any

import pytest
from fastapi.testclient import TestClient
from mcp.shared.exceptions import MCPError
from mcp_types import ReadResourceResult, TextResourceContents

from bitelens.mcp import __main__ as entrypoint
from bitelens.mcp.runtime import client_origin
from bitelens.meals.schemas import ORIGIN_PATTERN
from bitelens.settings import Settings
from tests.mcp.conftest import ClientFactory, structured
from tests.meal_api import REST_DAY, Signed, create_equivalence
from tests.setup_api import API

READ_TOOLS = {
    "get_plan",
    "get_day_status",
    "get_week_summary",
    "get_meal",
    "search_equivalences",
    "simulate_meal",
    "suggest_next_meal",
}
WRITE_TOOLS = {
    "propose_meal",
    "answer_meal_questions",
    "confirm_meal",
    "skip_meal",
    "retry_verdict",
}


@pytest.mark.parametrize(
    ("name", "origin"),
    [
        ("claude-code", "mcp:claude-code"),
        ("Claude Desktop", "mcp:claude-desktop"),
        ("codex-mcp-client", "mcp:codex-mcp-client"),
        ("  _Weird/Name!!", "mcp:weird-name"),
        ("x" * 100, f"mcp:{'x' * 63}"),
        ("", "mcp:unknown"),
        ("¿?", "mcp:unknown"),
        (None, "mcp:unknown"),
    ],
)
def test_client_origin_fits_the_stored_pattern(name: str | None, origin: str) -> None:
    assert client_origin(name) == origin
    assert re.fullmatch(ORIGIN_PATTERN, origin)


def test_the_entrypoint_refuses_production_and_a_missing_account(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(entrypoint, "get_settings", lambda: Settings(environment="production"))
    with pytest.raises(SystemExit, match="development or test"):
        entrypoint.main()
    monkeypatch.setattr(
        entrypoint, "get_settings", lambda: Settings(environment="development", mcp_account=None)
    )
    with pytest.raises(SystemExit, match="BITELENS_MCP_ACCOUNT"):
        entrypoint.main()


@pytest.mark.db
@pytest.mark.anyio
async def test_tools_follow_the_write_policy(mcp_client: ClientFactory) -> None:
    async with mcp_client() as client:
        tools = {tool.name: tool for tool in (await client.list_tools()).tools}
        instructions = client.instructions

    # D09: nothing changes plans, targets or equivalences, edits meals or deletes.
    assert set(tools) == READ_TOOLS | WRITE_TOOLS
    for name, tool in tools.items():
        annotations = tool.annotations
        assert annotations is not None
        assert annotations.open_world_hint is False
        assert annotations.read_only_hint is (name in READ_TOOLS)
        if name in WRITE_TOOLS:
            assert annotations.destructive_hint is False
            assert annotations.idempotent_hint is (name not in {"propose_meal", "retry_verdict"})
        assert tool.output_schema is not None
        assert tool.description
    assert "explicit yes" in (tools["confirm_meal"].description or "")
    assert "never answer for them" in (tools["propose_meal"].description or "")
    assert instructions is not None
    assert "explicit yes" in instructions


@pytest.mark.db
@pytest.mark.anyio
async def test_origin_from_per_request_client_info(
    owner: Signed, mcp_client: ClientFactory
) -> None:
    # Protocol 2026-07-28 drops the initialize handshake. Client info rides on each request.
    async with mcp_client(name="Codex", mode="auto") as client:
        assert client.protocol_version == "2026-07-28"
        result = await client.call_tool(
            "propose_meal",
            {"date": REST_DAY, "slot": "lunch", "items": [{"kind": "blocks", "blocks": {}}]},
        )
    assert structured(result)["origin"] == "mcp:codex"


@pytest.mark.db
@pytest.mark.anyio
async def test_resources_and_prompts(
    db_client: TestClient, owner: Signed, mcp_client: ClientFactory
) -> None:
    create_equivalence(db_client, owner.headers, "Proteína sintética", {"PROT": "1"})
    async with mcp_client() as client:
        resources = {str(r.uri) for r in (await client.list_resources()).resources}
        templates = {
            t.uri_template for t in (await client.list_resource_templates()).resource_templates
        }
        plan = await client.read_resource("bitelens://plan/current")
        table = await client.read_resource("bitelens://equivalences")
        day = await client.read_resource(f"bitelens://day/{REST_DAY}")
        status = structured(await client.call_tool("get_day_status", {"date": REST_DAY}))
        with pytest.raises(MCPError, match="YYYY-MM-DD"):
            await client.read_resource("bitelens://day/yesterday")
        prompts = {p.name: p for p in (await client.list_prompts()).prompts}
        log_meal = await client.get_prompt("log_meal", {"description": "arroz con pollo"})
        review = await client.get_prompt("weekly_review", {"start_date": "2026-10-05"})
        planning = await client.get_prompt("plan_next_meal", {})

    assert resources == {"bitelens://plan/current", "bitelens://equivalences"}
    assert templates == {"bitelens://day/{date}"}

    def payload(result: ReadResourceResult) -> Any:
        [content] = result.contents
        assert isinstance(content, TextResourceContents)
        assert content.mime_type == "application/json"
        return json.loads(content.text)

    assert payload(plan) == db_client.get(f"{API}/plans/active").json()
    [entry] = payload(table)["equivalences"]
    assert entry["name"] == "Proteína sintética"
    assert entry["accepted_units"] == ["g"]
    assert payload(day) == status

    assert set(prompts) == {"log_meal", "plan_next_meal", "weekly_review"}
    log_text = log_meal.messages[0].content
    assert log_text.type == "text"
    assert "arroz con pollo" in log_text.text
    assert "explicit yes" in log_text.text
    for result in (review, planning):
        content = result.messages[0].content
        assert content.type == "text"
        assert "Do not give medical or nutritional advice" in content.text
    planning_text = planning.messages[0].content
    assert planning_text.type == "text"
    assert "suggest_next_meal" in planning_text.text
    assert "simulate_meal" in planning_text.text
    review_text = review.messages[0].content
    assert review_text.type == "text"
    assert "get_week_summary with start_date 2026-10-05" in review_text.text
    assert "Do not suggest causes" in review_text.text
