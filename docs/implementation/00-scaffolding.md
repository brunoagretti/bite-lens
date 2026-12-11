# Step 00: repository scaffolding

Milestone M0, [pull request #1](https://github.com/brunoagretti/bite-lens/pull/1). Backend and PWA skeletons, Docker Compose and CI. No domain behavior.

## S00-01: Python 3.14

- **Choice:** `requires-python = ">=3.14"`, with the `python:3.14.x-slim-trixie` image.
- **Alternatives:** 3.13, the previous stable release.
- **Why:** 3.14 was the current stable release, and every dependency shipped wheels for it. It brings the `type` statement and deferred annotations used across the code. 3.15 was still in beta.
- **Learn more:** [What's new in Python 3.14](https://docs.python.org/3/whatsnew/3.14.html).

## S00-02: uv for the backend project

- **Choice:** uv manages Python, dependencies, the lockfile (`uv.lock`) and the virtual environment, with the `uv_build` backend and a `src/` layout.
- **Alternatives:** Poetry, pip-tools, plain pip with `requirements.txt`.
- **Why:** one fast tool for the whole workflow, and the lockfile is cross-platform. The `src/` layout makes tests import the installed package, not the working directory.
- **Learn more:** [uv projects](https://docs.astral.sh/uv/concepts/projects/), [src layout](https://packaging.python.org/en/latest/discussions/src-layout-vs-flat-layout/).

## S00-03: PostgreSQL 18 with pgvector 1.0

- **Choice:** the `pgvector/pgvector:1.0.0-pg18-trixie` image locally and in CI.
- **Alternatives:** PostgreSQL 19, released a few months earlier.
- **Why:** managed services, which M3 will use, support 18 more widely. Nothing in the design needs 19.
- **Learn more:** [pgvector](https://github.com/pgvector/pgvector).

## S00-04: mypy in strict mode

- **Choice:** mypy with `strict = true` and the Pydantic plugin over `src`, `tests` and `migrations`.
- **Alternatives:** pyright, or Astral's `ty`.
- **Why:** mypy is the reference type checker, and its Pydantic plugin understands model constructors. Strict mode from the first commit is cheaper than tightening later. Switching to `ty` is easy once it is stable, because the code only uses standard typing.
- **Learn more:** [mypy strict mode](https://mypy.readthedocs.io/en/stable/command_line.html#cmdoption-mypy-strict).

## S00-05: Ruff for lint and format

- **Choice:** Ruff with a rule set beyond the default: bugbear, pyupgrade, simplify, comprehensions, pytest style, bandit security checks and Ruff's own rules.
- **Alternatives:** flake8 plus Black plus isort.
- **Why:** one tool, fast enough to run on every save. The security rules (`S`) catch things like SQL built from strings.
- **Learn more:** [Ruff rules](https://docs.astral.sh/ruff/rules/).

## S00-06: health probes outside `/api/v1`

- **Choice:** `GET /health/live` (the process answers) and `GET /health/ready` (the database answers `SELECT 1`), outside the versioned prefix. A failing readiness check returns 503 and logs only the error class.
- **Alternatives:** under `/api/v1`, or a single `/health`.
- **Why:** probes belong to the infrastructure, not to the versioned API contract, and orchestrators distinguish "restart me" (liveness) from "do not send me traffic" (readiness). Driver error messages can contain hostnames, so they are not logged.
- **Learn more:** [Kubernetes probes](https://kubernetes.io/docs/concepts/configuration/liveness-readiness-startup-probes/), which define the same distinction.

## S00-07: application factory

- **Choice:** `create_app()` builds the FastAPI app, and uvicorn runs it with `--factory`.
- **Alternatives:** a module-level `app` object.
- **Why:** importing the module has no side effects, and every test gets a fresh app with its own dependency overrides.
- **Learn more:** [FastAPI testing dependencies](https://fastapi.tiangolo.com/advanced/testing-dependencies/).

## S00-08: a throwaway database per test session

- **Choice:** the test session creates `bitelens_test_<random>` on the Compose server, migrates it to head and drops it at the end.
- **Alternatives:** one transaction per test rolled back at teardown, or Testcontainers.
- **Why:** tests never touch development data, and parallel runs from different worktrees never collide. Step 02 adds per-test isolation inside that database.
- **Learn more:** [SQLAlchemy: joining a session into an external transaction](https://docs.sqlalchemy.org/en/20/orm/session_transaction.html#joining-a-session-into-an-external-transaction-such-as-for-test-suites).

## S00-09: Alembic with sequential revision IDs and a drift test

- **Choice:** revisions named `0001_...`, `0002_...`, Ruff hooks on generated files, and a test that compares the ORM models with the migrated schema.
- **Alternatives:** Alembic's random hash IDs, or no drift check.
- **Why:** sequential IDs read in order. The drift test fails when a model changes without a migration.
- **Learn more:** [Alembic autogenerate](https://alembic.sqlalchemy.org/en/latest/autogenerate.html).

## S00-10: Vite, React 19, TypeScript 7 and Oxlint

- **Choice:** the official Vite `react-ts` template with pnpm, Oxlint, Vitest with jsdom and Testing Library.
- **Alternatives:** ESLint, which the earlier docs named.
- **Why:** Oxlint is the template default and much faster. ESLint can be added if a needed rule is missing.
- **Learn more:** [Vite guide](https://vite.dev/guide/), [Oxlint](https://oxc.rs/docs/guide/usage/linter.html).

## S00-11: same origin in development through the Vite proxy

- **Choice:** the Vite dev server proxies `/api` and `/health` to the API.
- **Alternatives:** CORS between two origins.
- **Why:** production serves the PWA and the API from one origin for the session cookie and CSRF ([security](../03-architecture.md#security)), so development does the same.
- **Learn more:** [Vite server proxy](https://vite.dev/config/server-options.html#server-proxy).

## S00-12: supply chain policy

- **Choice:** uv `exclude-newer = "7 days"` and pnpm `minimumReleaseAge` of 7 days, actions pinned by commit SHA, image tags pinned to a patch version, tools pinned to releases at least a week old.
- **Alternatives:** latest versions plus Dependabot.
- **Why:** most malicious package releases are found and pulled within days. A one-week delay costs little for a personal project. Dependabot can be added later for updates.
- **Learn more:** [uv exclude-newer](https://docs.astral.sh/uv/reference/settings/#exclude-newer), [pnpm minimumReleaseAge](https://pnpm.io/settings#minimumreleaseage), [GitHub: pin actions to a full-length commit SHA](https://docs.github.com/en/actions/security-for-github-actions/security-guides/security-hardening-for-github-actions#using-third-party-actions).

## S00-13: one backend image, Compose migration job

- **Choice:** one image for every backend entrypoint, built in two layers (dependencies, then source), running as a non-root user. Compose runs a one-shot `migrate` service and starts the API only after it succeeds.
- **Alternatives:** running migrations at API startup.
- **Why:** with several replicas, startup migrations race. A separate step also matches how a deployment pipeline runs them.
- **Learn more:** [uv in Docker](https://docs.astral.sh/uv/guides/integration/docker/), [Compose startup order](https://docs.docker.com/compose/how-tos/startup-order/).
