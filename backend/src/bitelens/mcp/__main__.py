"""Run the local MCP server over stdio: `uv run python -m bitelens.mcp`."""

from bitelens.db import get_engine
from bitelens.errors import DomainError
from bitelens.mcp.runtime import Runtime
from bitelens.mcp.server import create_server
from bitelens.settings import get_settings


def main() -> None:
    settings = get_settings()
    # Stdio has no authentication: the process acts for one local development account.
    if not settings.dev_sign_in:
        raise SystemExit(
            "The local MCP server runs only with BITELENS_ENVIRONMENT=development or test."
        )
    if settings.mcp_account is None:
        raise SystemExit("Set BITELENS_MCP_ACCOUNT to a development account handle.")
    runtime = Runtime(settings.mcp_account, get_engine().begin)
    try:
        runtime.check_account()
    except DomainError as exc:
        raise SystemExit(f"{exc}. Seed it with `uv run python -m bitelens.seed`.") from None
    create_server(runtime).run("stdio")


if __name__ == "__main__":
    main()
