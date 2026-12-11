# Bite Lens

Follow a nutritionist's block-based meal plan from the AI chat you already use.

Bite Lens tracks a meal plan written as blocks (portions of food groups) per meal, with training and rest variants and an editable equivalence table. You log a meal from a chat app through an MCP server, or from a small PWA. Bite Lens asks what it needs to know (hidden oil, container depth, the contents of a composite dish), computes the per-block difference against the meal's target, and adds an AI verdict that is evaluated against human labels. It follows the plan you load. It never prescribes one.

**Status:** milestone M0 in progress. The repository has the block engine and REST setup for accounts, plans, training calendars and equivalences, plus the PWA scaffolding. This is a personal portfolio project built as a proof of concept, not a commercial product, and coding agents write the code under the author's direction ([D25](docs/07-decisions.md#decision-log)).

## Why it is built this way

- **Chat first.** An MCP server lets Claude, ChatGPT, Codex or any MCP client query the day, plan the next meal and log meals in conversation. A minimal PWA covers setup, review, editing and photo logging.
- **Facts before judgment.** A deterministic engine computes blocks with exact decimals. An LLM judge explains the result, but it never computes blocks and never runs while a required block is unknown.
- **Unknown is not zero.** Questions come before any verdict, on every channel. Proposals from photos, text or agents stay drafts until a person confirms them.

## What the project demonstrates

| Area | Where |
|---|---|
| Typed Python API with a modular monolith and three entrypoints (API, worker, MCP) | [Architecture](docs/03-architecture.md) |
| Remote MCP server with OAuth and write tools behind a human confirmation step | [MCP](docs/04-mcp.md) |
| Hybrid retrieval (PostgreSQL full text plus pgvector) evaluated with Recall@k and MRR | [AI and evaluation](docs/05-ai-and-evaluation.md#retrieval) |
| LLM-as-a-judge calibrated against human labels and a deterministic baseline | [AI and evaluation](docs/05-ai-and-evaluation.md#judge) |
| Cloud deployment with Terraform, CI with OIDC, tracing and cost per query | [Operations and privacy](docs/08-operations-and-privacy.md) |

Measured results will be added here as milestones close ([roadmap](docs/06-roadmap.md)).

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

Requirements: Docker, [uv](https://docs.astral.sh/uv/), Node.js 24.15 or later (26 recommended) and [pnpm](https://pnpm.io/installation).

| Task | Command |
|---|---|
| Start PostgreSQL, apply migrations and run the API | `docker compose up --build --wait` |
| Check the API | `curl http://127.0.0.1:8000/health/ready` |
| Backend checks, from `backend/` | `uv run ruff check`, `uv run mypy` and `uv run pytest` |
| Local MCP server for Claude Code, Codex or Claude Desktop | See [Using the MCP server](backend/README.md#using-the-mcp-server) |
| PWA, from `apps/web/` | `pnpm install`, then `pnpm dev`. The dev server proxies the API |
| PWA checks | `pnpm lint`, `pnpm typecheck`, `pnpm test` and `pnpm build` |

More commands are in the [backend README](backend/README.md). CI runs the same checks on every pull request, plus a Compose smoke test.

## Privacy and health

- The repository contains only synthetic data. The real plan, records and photos live only in the deployed service.
- Using Bite Lens from a chat app sends plan and meal data to that chat provider. That is the author's own choice for personal use. The public demo uses a synthetic account.
- Bite Lens is not a medical device and gives no medical advice. The AI verdict is an automatic assessment against the loaded plan, not a professional validation.

## License

[MIT](LICENSE)
