"""MCP resources: the current plan, the equivalence table and one day's status as JSON."""

import datetime

from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ResourceError
from pydantic import BaseModel

from bitelens.errors import DomainError
from bitelens.mcp import reads
from bitelens.mcp.runtime import Read, Runtime
from bitelens.mcp.schemas import EquivalenceTableView
from bitelens.meals.service import local_today
from bitelens.plans import service as plans
from bitelens.summaries.day import day_status

JSON = "application/json"


def register_resources(server: MCPServer, runtime: Runtime) -> None:
    def read_json(read: Read[BaseModel]) -> str:
        try:
            return runtime.read(read).model_dump_json()
        except DomainError as exc:
            raise ResourceError(str(exc)) from None

    @server.resource(
        "bitelens://plan/current",
        name="current_plan",
        title="Current plan",
        description="The plan version in effect today, with slots and both variants' targets.",
        mime_type=JSON,
    )
    def current_plan() -> str:
        return read_json(lambda db, account: plans.active_plan(db, account, local_today(account)))

    @server.resource(
        "bitelens://equivalences",
        name="equivalences",
        title="Equivalence table",
        description="Current equivalences, composites included, with units and block vectors.",
        mime_type=JSON,
    )
    def equivalence_table() -> str:
        return read_json(
            lambda db, account: EquivalenceTableView(equivalences=reads.table(db, account))
        )

    @server.resource(
        "bitelens://day/{date}",
        name="day_status",
        title="Day status",
        description="Same content as the get_day_status tool for a date written as YYYY-MM-DD.",
        mime_type=JSON,
    )
    def day(date: str) -> str:
        try:
            day = datetime.date.fromisoformat(date)
        except ValueError:
            raise ResourceError("Use a date written as YYYY-MM-DD") from None
        return read_json(lambda db, account: day_status(db, account, day))
