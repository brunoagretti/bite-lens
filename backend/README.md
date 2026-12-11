# Bite Lens backend

Python project managed with [uv](https://docs.astral.sh/uv/). Entrypoints and modules are described in [architecture](../docs/03-architecture.md).

Run these from `backend/`, with the database from `compose.yaml` running (`docker compose up -d db` from the repository root):

| Task | Command |
|---|---|
| Install | `uv sync` |
| Lint and format check | `uv run ruff check` and `uv run ruff format --check` |
| Type check | `uv run mypy` |
| Tests | `uv run pytest`. Add `-m "not db"` to skip the tests that need PostgreSQL |
| Apply migrations | `uv run alembic upgrade head` |
| New migration | `uv run alembic revision --autogenerate --rev-id 0003 -m "short description"` |
| Regenerate OpenAPI | `uv run python -m bitelens.openapi` |
| Seed the local demo after migrating | `BITELENS_ENVIRONMENT=development uv run python -m bitelens.seed` |
| Run the API | `uv run uvicorn --factory bitelens.api.app:create_app --reload` |
| Run the worker | `BITELENS_ENVIRONMENT=development uv run python -m bitelens.worker` |
| Run the local MCP server over stdio | `BITELENS_ENVIRONMENT=development BITELENS_MCP_ACCOUNT=synthetic-demo uv run python -m bitelens.mcp`. See [Using the MCP server](#using-the-mcp-server) |

Configuration comes from environment variables prefixed with `BITELENS_`. `BITELENS_DATABASE_URL` defaults to the local Compose database. Tests create and drop their own database on the same server.

## Worker and judge

The worker processes verdict and embedding jobs from the same database as the API and MCP server. Its verdicts are available through the existing meal and day reads. Use `POST /api/v1/meals/{meal_id}/verdict/retry` or the MCP `retry_verdict` tool to request a failed verdict again.

Development uses the fake judge by default, and the test environment always uses it. To enable the Anthropic adapter in a worker, set `BITELENS_JUDGE_PROVIDER=anthropic`, `BITELENS_ANTHROPIC_API_KEY`, `BITELENS_ANTHROPIC_MODEL_ID` and the per-million-token prices `BITELENS_ANTHROPIC_INPUT_USD_PER_MILLION` and `BITELENS_ANTHROPIC_OUTPUT_USD_PER_MILLION`. Set these in the worker environment.

See [step 09 decisions](../docs/implementation/09-worker-judge-retrieval.md) and [synthetic evaluation](../evals/README.md).

## Development sign-in

Local Compose sets `BITELENS_ENVIRONMENT=development`. Set it explicitly when running the API directly with uvicorn. The default environment is `production`.

On the API origin, call `GET /auth/csrf`, then post `{"handle":"synthetic-demo"}` to `/auth/dev-login` with the returned token in `X-CSRF-Token` and the same origin in `Origin`. Keep the cookie and use the new session CSRF token for later writes. `GET /auth/session` returns the current profile and token. `POST /auth/logout` revokes the session.

For local HTTP use `localhost` or `127.0.0.1` consistently. HTTPS uses the `__Host-bitelens_session` cookie. Set `BITELENS_ALLOWED_ORIGINS` to a JSON array of exact browser origins when using a different address. A frontend proxy needs to forward both `/auth` and `/api` for same-origin sign-in.

## Using the MCP server

`bitelens.mcp` is the local MCP server from [MCP](../docs/04-mcp.md) (milestone M2). It speaks stdio, acts for one development account and calls the same use cases as the API. It starts only when `BITELENS_ENVIRONMENT` is `development` or `test`, and `BITELENS_MCP_ACCOUNT` names an existing development account handle. It is meant for synthetic data: whatever the tools return goes to the chat provider.

Before connecting a client, start the database and apply migrations (`docker compose up -d --wait` from the repository root, or `uv run alembic upgrade head`), then seed the demo account with `BITELENS_ENVIRONMENT=development uv run python -m bitelens.seed`. Replace `/path/to/bite-lens` below with the absolute path of your checkout. Clients that do not inherit your shell's `PATH`, such as Claude Desktop, need the absolute path of `uv` (`which uv`) as the command.

Records saved through MCP carry the origin `mcp:<client>`, taken from the name the client reports, and appear in the PWA with it. The tools are `get_plan`, `get_day_status`, `get_week_summary`, `get_meal`, `search_equivalences`, `suggest_next_meal`, `propose_meal`, `answer_meal_questions`, `confirm_meal`, `simulate_meal`, `retry_verdict` and `skip_meal`. Resources are `bitelens://plan/current`, `bitelens://equivalences` and `bitelens://day/{date}`, and prompts are `log_meal`, `plan_next_meal` and `weekly_review`. Agents cannot change the plan, targets or equivalences, edit confirmed meals or delete anything ([D09](../docs/07-decisions.md#decision-log)).

### Claude Code

```sh
claude mcp add --transport stdio \
  --env BITELENS_ENVIRONMENT=development --env BITELENS_MCP_ACCOUNT=synthetic-demo \
  bitelens -- uv --directory /path/to/bite-lens/backend run python -m bitelens.mcp
```

Add `--scope project` to write it to a shared `.mcp.json` instead. See [Claude Code MCP](https://code.claude.com/docs/en/mcp).

### Codex CLI

In `~/.codex/config.toml`:

```toml
[mcp_servers.bitelens]
command = "uv"
args = ["--directory", "/path/to/bite-lens/backend", "run", "python", "-m", "bitelens.mcp"]
env = { BITELENS_ENVIRONMENT = "development", BITELENS_MCP_ACCOUNT = "synthetic-demo" }
```

See [Codex MCP configuration](https://developers.openai.com/codex/mcp).

### Claude Desktop

In `claude_desktop_config.json` (Settings, Developer, Edit Config), then restart the app:

```json
{
  "mcpServers": {
    "bitelens": {
      "command": "/absolute/path/to/uv",
      "args": ["--directory", "/path/to/bite-lens/backend", "run", "python", "-m", "bitelens.mcp"],
      "env": {"BITELENS_ENVIRONMENT": "development", "BITELENS_MCP_ACCOUNT": "synthetic-demo"}
    }
  }
}
```

See [connecting local MCP servers](https://modelcontextprotocol.io/docs/develop/connect-local-servers).

### MCP Inspector

```sh
npx @modelcontextprotocol/inspector \
  -e BITELENS_ENVIRONMENT=development -e BITELENS_MCP_ACCOUNT=synthetic-demo \
  -- uv --directory /path/to/bite-lens/backend run python -m bitelens.mcp
```

The Inspector opens in the browser. Connect, list the tools, call `get_plan`, then `propose_meal` with `{"slot": "lunch", "items": [{"kind": "text", "text": "arroz"}]}` to see the questions a draft returns. See the [Inspector docs](https://modelcontextprotocol.io/docs/tools/inspector).

### Audit

Every tool call that passes argument validation adds one `audit_log` row with `route` set to `tool <name>`, the client origin, the outcome (`ok` or the error code) and the affected IDs. It stores no arguments, chat content or results.
