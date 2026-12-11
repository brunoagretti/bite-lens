"""Assemble the Bite Lens MCP server."""

from importlib.metadata import version

from mcp.server import MCPServer

from bitelens.mcp.prompts import register_prompts
from bitelens.mcp.resources import register_resources
from bitelens.mcp.runtime import Runtime
from bitelens.mcp.tools import register_tools

INSTRUCTIONS = """Bite Lens tracks meals against a block-based meal plan. Read with get_plan, \
get_day_status, get_week_summary, get_meal and search_equivalences. suggest_next_meal returns \
options from the user's own equivalences, checked by the engine. Log a meal in two steps: \
propose_meal creates a draft and returns questions; ask the user each question and record the \
answers with answer_meal_questions; show the per-block facts and the answers and get an explicit \
yes; only then call confirm_meal. Per-block facts come before any verdict. Agents cannot change \
the plan, targets or equivalences, edit confirmed meals or delete anything: those stay in the \
PWA."""


def create_server(runtime: Runtime) -> MCPServer:
    server = MCPServer(
        "bitelens", title="Bite Lens", version=version("bitelens"), instructions=INSTRUCTIONS
    )
    register_tools(server, runtime)
    register_resources(server, runtime)
    register_prompts(server)
    return server
