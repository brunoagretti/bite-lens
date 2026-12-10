# Roadmap

Version 0.3, 2026-12-10. Milestones have no dates or hour estimates ([D03](07-decisions.md#decision-log)). Each one ends in something usable and is closed by its exit criteria. Remote MCP comes before the AI layer so that daily use starts early and produces the cases the evaluation needs.

## M0. Repository foundations

- Monorepo layout from [architecture](03-architecture.md#repository-layout), with uv for Python and pnpm for the PWA.
- Docker Compose with PostgreSQL and pgvector, Alembic migrations, and lint, type check and test commands.
- CI on GitHub Actions running those commands on every push.
- FastAPI generates the OpenAPI contract. It replaces the v0.2 reference file and `scripts/validate_spec.py`, uses the English block codes ([D21](07-decisions.md#decision-log)), carries items, quantities and equivalence references when a meal is confirmed ([D22](07-decisions.md#decision-log)), and allows several pending reasons on one verdict.
- The synthetic plan and the adherence cases are ported as test fixtures, with English file names, case IDs and codes, and an explicit weekday convention.

**Exit:** a fresh clone runs `docker compose up`, applies the migrations and passes the tests locally and in CI.

## M1. Domain core and manual logging

- Plan versions with meal slots, block targets and training or rest variants. Weekly calendar with per-date overrides.
- Editable, versioned equivalences, including composites and the `VEG_C` alias.
- Deterministic block engine in Python with `Decimal`, covered by the fixtures, including a new fixture for re-evaluation after a variant change.
- API to log a meal manually, with block counts, fractions, extras and "same as yesterday", plus skipping a slot and the before-eating simulation. Day status with per-block difference, remaining blocks, pending questions and coverage.
- Online PWA for plan setup, manual logging, the day view and editing, signed in through the development adapter ([D24](07-decisions.md#decision-log)).

**Exit:** a full synthetic day is logged in the PWA on a phone, the per-block differences match the fixtures, a simulation adds no consumption, and editing a meal keeps its history.

## M2. Local MCP server

- `bitelens` MCP server over stdio, as a third entrypoint of the backend.
- Read and write tools, resources and prompts from [MCP](04-mcp.md#tools), with origin recorded on every write.
- The two-step propose-then-confirm flow, with questions returned to the agent.
- Tests that call the tools in process, plus a manual check with the MCP Inspector.

**Exit:** from Claude Code, Codex or Claude Desktop, a meal is logged from a description, its questions are answered in the chat, it is confirmed and then shows up in the PWA tagged with its client. Day and week queries return the same numbers as the PWA.

## M3. Remote MCP and deployment

- Spike: OAuth registration and login from the target chat clients against candidate identity providers ([O2](07-decisions.md#open-questions)).
- Streamable HTTP transport, OAuth as defined by the MCP authorization specification, and an account allowlist.
- Minimal AWS deployment with Terraform, CI with OIDC, secrets outside the repository, structured logs and budget alerts ([operations](08-operations-and-privacy.md)).
- A demo account with synthetic data, separate from the author's account.

**Exit:** from a chat app on the phone, the author logs and queries meals against the deployed server. The demo account works with no access to personal data.

## M4. AI layer

- Hybrid search over equivalences (full text plus pgvector), with an evaluation set and Recall@k and MRR ([D17](07-decisions.md#decision-log)). It enables free-text logging in the PWA.
- PWA photo logging through the server recognizer, with its proposal feeding the same questions and confirmation ([D12](07-decisions.md#decision-log)).
- AI verdict from an LLM judge, with a versioned prompt and model, evaluated against labels written by the author and compared with the deterministic baseline ([D13](07-decisions.md#decision-log)).
- Cost and latency recorded per model call.
- Evaluation protocol and metrics in [AI and evaluation](05-ai-and-evaluation.md).

**Exit:** retrieval and judge reports are reproducible from the repository on the synthetic set. The repository has no photos, so recognizer accuracy is measured only on the private set and, like every private metric, published as aggregates. The verdict appears in the PWA and in MCP responses together with the per-block facts.

## M5. Planning and weekly insights

- Next-meal suggestions that cover the remaining blocks with the plan's equivalences, validated by the engine.
- Weekly menu planning from the chat: the agent composes, and `simulate_meal` validates each meal against the prescribed targets.
- Weekly summary with coverage, denominators and patterns, available in the PWA and over MCP.

**Exit:** a day and a week are planned from the chat, and every suggestion fits the prescribed targets according to the engine. The weekly summary shows how many planned meals were logged next to every percentage.

## M6. Validation and case study

The author uses Bite Lens for 2 to 4 weeks with the real plan ([D18](07-decisions.md#decision-log)). The signals below are working hypotheses, not a clinical or market study.

| Signal | Measure |
|---|---|
| Sustainable logging | At least 70 % of planned meals logged as confirmed or skipped. Report the numerator and denominator. Coverage is not adherence |
| Low friction | Median time from start to saved meal of 60 s or less, reported per channel (PWA manual, PWA photo, chat) together with p90 |
| Useful questions | Answers and block changes per question trigger. Typical cases need at most two questions |
| Verdict quality | Agreement between judge and author labels on new meals, next to the baseline |
| Personal value | Two decisions or preparations per week that the app made easier, recorded by the author |
| Integrity | No confirmed meal lost or duplicated across channels |

Deliverables: an English README with measured results, a short demo video of the PWA and the chat, and a case study covering decisions, evaluation and cost per query.

**Exit:** the signals are reported with their counts, and the README states what was and was not shown.

## Later

These items are not planned. Each needs its own design pass after M6.

- Offline-first PWA: IndexedDB, durable outbox, sync with conflict handling and tombstones. The v0.2 design is archived locally.
- Push reminders after a slot's grace period.
- Printable or PDF weekly report.
- Model training or fine-tuning on a curated, consented photo set.
- Body composition records shown next to adherence, without implying causation.
- Health platform integrations, which may require a native bridge.
