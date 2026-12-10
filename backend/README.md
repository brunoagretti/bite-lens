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
| New migration | `uv run alembic revision --autogenerate --rev-id 0002 -m "short description"` |
| Run the API | `uv run uvicorn --factory bitelens.api.app:create_app --reload` |

Configuration comes from environment variables prefixed with `BITELENS_`. `BITELENS_DATABASE_URL` defaults to the local Compose database. Tests create and drop their own database on the same server.
