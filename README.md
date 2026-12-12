# Bite Lens

Track a nutritionist's block-based meal plan in a PWA or through a local MCP client.

Bite Lens compares meals with the targets in a plan you load. Plans use blocks for portions of food groups, with training and rest variants and a versioned equivalence table. The PWA supports manual logging, editing, daily and weekly summaries, and next-meal suggestions. A local MCP client can propose meals, resolve questions, confirm records and query the same plan and summaries.

**Status**

The local proof of concept runs with Docker Compose and development sign-in. A meal confirmed from Codex CLI over local MCP appeared in the PWA during a [manual check](docs/implementation-log.md#manual-mcp-verification). Validation on a physical phone is pending. Remote MCP with OAuth, cloud deployment, photo logging and real-model evaluation remain on the [roadmap](docs/06-roadmap.md). See the [implementation log](docs/implementation-log.md#remaining-work) for the remaining work by milestone.

Coding agents implement this personal portfolio project under the author's direction ([D25](docs/07-decisions.md#decision-log)).

## Why it is built this way

- **Chat first.** The local MCP server supports conversational logging and planning. The PWA uses the same meal facts for logging and review.
- **Facts before judgment.** A deterministic engine computes blocks with exact decimals. Verdict jobs use those results once required block quantities are known and required questions are resolved.
- **Explicit confirmation.** The app keeps unknown quantities visible. Meal proposals stay as drafts until a person confirms them. Before-eating simulations leave consumption unchanged.

## What the project demonstrates

| Area | Where |
|---|---|
| Typed Python API with a modular monolith and three entrypoints (API, worker, MCP) | [Architecture](docs/03-architecture.md) |
| Local MCP over stdio with a propose-and-confirm flow | [MCP](docs/04-mcp.md) |
| Hybrid retrieval with PostgreSQL full text and pgvector, exercised on synthetic cases with simulated embeddings | [Evaluation commands](evals/README.md) |
| Verdict jobs with a simulated judge by default, an opt-in Anthropic adapter and per-call cost and latency records | [Worker, judge and retrieval](docs/implementation/09-worker-judge-retrieval.md) |

## Documentation

| Document | Content |
|---|---|
| [Product](docs/01-product.md) | Principles, PWA requirements, flows, states and accessibility |
| [Domain and scoring](docs/02-domain-and-scoring.md) | Blocks, equivalences, questions, per-block difference and AI verdict |
| [Architecture](docs/03-architecture.md) | Modules, data model, API surface, jobs, security and repository layout |
| [MCP](docs/04-mcp.md) | Transport, authentication, tools, human approval, resources and prompts |
| [AI and evaluation](docs/05-ai-and-evaluation.md) | Recognizer, retrieval, judge, datasets and evaluation protocol |
| [Roadmap](docs/06-roadmap.md) | Milestones M0 to M6 with exit criteria |
| [Decisions](docs/07-decisions.md) | Decision log, open questions and risks. The source of truth for scope |
| [Implementation log](docs/implementation-log.md) | Progress per step and every implementation decision, with alternatives and references |
| [Operations and privacy](docs/08-operations-and-privacy.md) | Environments, deployment, cost guardrails, retention and data flows |
| [Contracts](contracts/README.md) | Generated OpenAPI and synthetic fixtures |

## Running locally

Install Docker, [uv](https://docs.astral.sh/uv/) and [pnpm](https://pnpm.io/installation). The PWA supports Node.js 24.15 through 24.x and Node.js 26 or later. CI uses Node.js 26.

| Task | Command |
|---|---|
| Start PostgreSQL, apply migrations and run the API and worker | `docker compose up --build --wait` |
| Check the API | `curl http://127.0.0.1:8000/health/ready` |
| Backend checks, from `backend/` | `uv run ruff check`, `uv run mypy` and `uv run pytest` |
| Local MCP server for Claude Code, Codex or Claude Desktop | See [Using the MCP server](backend/README.md#using-the-mcp-server) |
| PWA, from `apps/web/` | `pnpm install`, then `pnpm dev`. The dev server proxies the API |
| PWA checks | `pnpm lint`, `pnpm typecheck`, `pnpm test` and `pnpm build` |

More commands are in the [backend README](backend/README.md). CI runs backend and PWA checks, synthetic evaluations and a Compose smoke test on pull requests and pushes to `main`.

## Privacy and health

- The repository contains only synthetic data. Keep personal plans and meal records in your own instance.
- Chat clients receive the plan and meal data they request through MCP. Hosted chat clients may send that data to their providers. The planned public demo will use a separate synthetic account.
- Bite Lens is not a medical device and gives no medical advice. The AI verdict is an automatic assessment against the loaded plan, not a professional validation.

## License

[MIT](LICENSE)
