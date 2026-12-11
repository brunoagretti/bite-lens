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

Configuration comes from environment variables prefixed with `BITELENS_`. `BITELENS_DATABASE_URL` defaults to the local Compose database. Tests create and drop their own database on the same server.

## Development sign-in

Local Compose sets `BITELENS_ENVIRONMENT=development`. Set it explicitly when running the API directly with uvicorn. The default environment is `production`.

On the API origin, call `GET /auth/csrf`, then post `{"handle":"synthetic-demo"}` to `/auth/dev-login` with the returned token in `X-CSRF-Token` and the same origin in `Origin`. Keep the cookie and use the new session CSRF token for later writes. `GET /auth/session` returns the current profile and token. `POST /auth/logout` revokes the session.

For local HTTP use `localhost` or `127.0.0.1` consistently. HTTPS uses the `__Host-bitelens_session` cookie. Set `BITELENS_ALLOWED_ORIGINS` to a JSON array of exact browser origins when using a different address. A frontend proxy needs to forward both `/auth` and `/api` for same-origin sign-in.
