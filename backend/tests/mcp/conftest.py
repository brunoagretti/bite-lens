"""In-process MCP clients over the test database transaction."""

from collections.abc import AsyncIterator, Callable, Iterator
from contextlib import AbstractAsyncContextManager, asynccontextmanager, contextmanager
from typing import Any

import pytest
from fastapi.testclient import TestClient
from mcp import Client
from mcp.client.client import ConnectMode
from mcp_types import CallToolResult, Implementation
from sqlalchemy import Connection
from sqlalchemy.orm import Session

from bitelens.mcp.runtime import Runtime
from bitelens.mcp.server import create_server
from tests.meal_api import Signed, install_plan, signed

OWNER = "mcp-owner"

type ClientFactory = Callable[..., AbstractAsyncContextManager[Client]]


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.fixture
def make_runtime(db_connection: Connection) -> Callable[[str], Runtime]:
    @contextmanager
    def connect() -> Iterator[Connection]:
        # A savepoint stands in for the per-call transaction inside the test's transaction.
        with db_connection.begin_nested():
            yield db_connection

    return lambda handle: Runtime(handle, connect)


@pytest.fixture
def mcp_client(make_runtime: Callable[[str], Runtime]) -> ClientFactory:
    @asynccontextmanager
    async def connect(
        handle: str = OWNER, *, name: str = "Claude Code", mode: ConnectMode = "legacy"
    ) -> AsyncIterator[Client]:
        server = create_server(make_runtime(handle))
        info = Implementation(name=name, version="1.0.0")
        async with Client(server, mode=mode, client_info=info) as client:
            yield client

    return connect


@pytest.fixture
def owner(db_client: TestClient, db_session: Session) -> Signed:
    user = signed(db_client, OWNER)
    install_plan(db_session, user.account)
    return user


def structured(result: CallToolResult) -> dict[str, Any]:
    assert not result.is_error, result.content
    content: dict[str, Any] | None = result.structured_content
    assert content is not None
    return content


def text_of(result: CallToolResult) -> str:
    [content] = result.content
    assert content.type == "text"
    return content.text


def error_of(result: CallToolResult) -> dict[str, Any]:
    assert result.is_error, result.content
    assert result.structured_content is not None
    error: dict[str, Any] = result.structured_content["error"]
    assert text_of(result).startswith(f"Error {error['code']}: ")
    return error
