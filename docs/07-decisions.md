# Decisions, open questions and risks

Version 0.3, 2026-12-10. This file is the source of truth for scope and decisions. Other documents link here instead of restating them. The [README](../README.md) states what is implemented.

## Decision log

| ID | Decision | Reason and consequence |
|---|---|---|
| D01 | Name **Bite Lens**. Repository `bite-lens`, Python package and MCP server name `bitelens` | Replaces the earlier working names. A search on 2026-12-10 found no app with this exact name, though several food photo apps start with "Bite" |
| D02 | Personal portfolio project built as a proof of concept, not a commercial product | Pricing, billing, B2B, multi-patient features, an invited pilot and competitive positioning are out of scope |
| D03 | No hour commitment or dates. Milestones are ordered by value and dependency | Work happens as time allows. [Roadmap](06-roadmap.md) has exit criteria instead of estimates |
| D04 | Public repository on the author's personal GitHub account from the first commit, MIT license | The repository contains only synthetic data. The real plan, personal records and photos live only in the deployed database and storage |
| D05 | Code, documentation and commits in English. UI copy in es-AR | The first user is in Argentina. The earlier Spanish planning (v0.2) is kept locally and not published |
| D06 | Two interfaces: an MCP server used from everyday AI chat apps, and a minimal online PWA | The chat covers daily queries, planning and logging. The PWA covers setup, review, editing and photo logging |
| D07 | MCP transport: stdio first for local development, then Streamable HTTP with OAuth for chat apps | Chat apps such as claude.ai and ChatGPT reach only remote servers. Stdio works with Claude Code, Codex and Claude Desktop. See [MCP](04-mcp.md) |
| D08 | The MCP server is a third entrypoint of the modular monolith, next to the API and the worker | It calls domain services directly, not the REST API over HTTP, so both channels share one set of rules and transactions |
| D09 | Agents can propose, simulate, confirm and skip meals. They cannot change plans, targets or equivalences, and cannot delete records | Logging from chat is the main convenience. Prescription data changes only through the PWA. Every record stores its origin (`pwa`, `mcp:<client>`) and stays editable in the PWA |
| D10 | Questions before the verdict apply to every channel | MCP tools return pending questions. The agent asks them in the chat. Without answers or manual block resolution, the verdict stays pending |
| D11 | On the chat path, the chat model reads the photo and sends structured items | The server does not receive the photo on this path. The proposal still goes through the engine and its questions |
| D12 | The server-side recognizer stays for PWA photo logging, behind a swappable provider interface | See [AI and evaluation](05-ai-and-evaluation.md) |
| D13 | Adherence has two layers: a deterministic per-block difference and an AI-driven verdict | The engine computes the per-block facts with exact decimals. An LLM judge produces the verdict and explanation, with a versioned prompt and model, evaluated against labels written by the author. The v0.2 numeric formula survives only as a baseline in evaluation. The verdict is not professional validation, and the README states this |
| D14 | The PWA is online-only for the POC. Offline-first storage and sync are deferred | The engine runs only on the server, in Python. There is no TypeScript copy of the engine, no shared decimal fixtures across languages and no sync endpoints in the POC contract. The v0.2 sync design is archived for a later version |
| D15 | Deferred: push reminders, PDF report, model training, body composition, health integrations. Removed: commercialization, B2B, invited pilot | Retained items are listed under "Later" in the [roadmap](06-roadmap.md) |
| D16 | Stack: Python, FastAPI, Pydantic, SQLAlchemy 2, Alembic, PostgreSQL with pgvector, the official MCP Python SDK, and a React, TypeScript and Vite PWA. Docker Compose for development | Accepts the v0.2 technical proposal with the D14 simplifications. Versions are pinned at implementation. See [architecture](03-architecture.md) |
| D17 | Food and equivalence matching uses hybrid search: PostgreSQL full text plus pgvector | Matches free text, agent proposals and recognizer output against the plan's equivalences. Evaluated with Recall@k and MRR |
| D18 | Validation is the author's own use for 2 to 4 weeks once the end-to-end circuit works. A nutritionist review is optional and not a gate | Signals are defined in the [roadmap](06-roadmap.md#m6-validation-and-case-study) |
| D19 | Local Docker Compose until the remote MCP milestone, then a minimal AWS deployment with Terraform, CI with OIDC and budget alerts | Chat apps need a public HTTPS endpoint. The service choice and a cost estimate are made at that milestone. See [operations](08-operations-and-privacy.md) |
| D20 | The remote MCP server uses OAuth as defined by the MCP authorization specification. The identity provider is chosen after a spike | The provider must support the client registration mechanism the target chat clients use. Access is limited to an allowlist of accounts |
| D21 | Block codes switch to English when contracts are regenerated: `PROT`, `CHO`, `VEG_A`, `VEG_B`, `FAT`, `FRUIT`. `VEG_C` is an alias normalized once to `CHO` | The v0.2 contracts use `PT`, `GRASA` and `FRUTA` until milestone M0 |
| D22 | The v0.2 OpenAPI file stays as a reference. M0 replaces it with the contract generated by FastAPI | M0 also fixes the known defect that meal confirmation carries only block totals, without items, quantities and equivalence references |
| D23 | Model jobs use a `jobs` table in PostgreSQL, claimed with `FOR UPDATE SKIP LOCKED` and leases | The job is inserted in the same transaction as the change, so no outbox or managed queue is needed. A managed queue is added only for a measured need. See [worker and jobs](03-architecture.md#worker-and-jobs) |
| D24 | Until the identity provider exists (M3), local development uses a development sign-in adapter that deployed builds exclude | Personal records reach a server only after real sign-in works. See [security](03-architecture.md#security) |
| D25 | Coding agents write the code under the author's direction. The author sets scope and design, decides each trade-off and reviews every pull request | Each pull request lists the decisions it implements. Decisions that change scope or architecture are added to this log |

## Changes from v0.2

| v0.2 (2026-10-04) | v0.3 |
|---|---|
| Possible commercial product, with B2B after validation | Portfolio POC, with no commercial track |
| MVP of 140 to 230 hours across R0 and R1 | Ordered milestones with no estimates |
| Offline-first PWA with IndexedDB, durable outbox and conflict handling | Online PWA. Offline is deferred |
| Two engines, TypeScript and Python, kept consistent by shared fixtures | One Python engine on the server |
| Visible numeric score from a fixed formula, pending professional review | Deterministic per-block difference plus an evaluated AI verdict |
| PWA as the only client | MCP server for chat apps plus the PWA |
| Push reminders and PDF report in the MVP | Deferred |
| Validation with 1 to 3 nutritionists required before B2B | Own use for 2 to 4 weeks. A nutritionist review is optional |
| Separate learning track with PyTorch labs | Portfolio evidence comes from the product itself. Training is deferred |
| Spanish documentation | English documentation, es-AR UI |

## Domain defaults kept from v0.2

These defaults stay in force until real use contradicts them. Details are in [domain and scoring](02-domain-and-scoring.md).

- Targets per meal slot and block are intervals `[L, U]`. Not prescribed is `null`, and an explicit zero is `0`.
- Training and rest variants come from a weekly calendar with per-date overrides. Changing a day's variant after logging requires an explicit re-evaluation, and history keeps its snapshot.
- A new plan version takes effect tomorrow if today already has records.
- An equivalence scales linearly only when it is declared scalable. Discrete units are kept separate.
- A composite dish counts either as a direct equivalence or by its ingredients, never both.
- Unknown is not zero. A required unknown blocks the verdict.
- Questions are conditional (added oil, container depth, composite contents, preparation, quantity). The target is at most two in a typical case, with no cap that would hide a needed question.
- A checkbox entry is a block count with fractions and extras. "Same as yesterday" copies a draft, never a verdict.
- "Remaining today" and next-meal suggestions never move targets between slots automatically.
- A pattern needs at least three evaluable meals and two similar occurrences in the same slot.
- Weeks run Monday to Sunday in local time. Defaults are the es-AR locale, metric units and a configurable IANA time zone.
- Nutrients are secondary. They are shown only when a source and quantity allow it, and unknown stays `null`.

## Open questions

| ID | Question | Default while open | Decide at |
|---|---|---|---|
| O1 | Real plan: equivalences, quantities, rules for oil and A/B/C vegetables, composites | Synthetic plan in the repository. The real plan is loaded through the PWA and never committed | Before M6 |
| O2 | Identity provider for MCP OAuth and the PWA session | Spike that tests registration and login from the target chat clients | M3 |
| O3 | Model provider and model for the recognizer and the judge | Configurable. Choose by measured quality, cost and latency | M4 |
| O4 | Whether to use an LLM framework (LangChain or LlamaIndex) or the provider SDK directly | Provider SDK plus our own evaluation harness, unless a framework removes real work | M4 |
| O5 | AWS service for the API, worker and MCP containers | Cheapest option that serves HTTPS and runs one container service. Estimate before creating resources | M3 |
| O6 | Phone used for PWA checks | The author's phone in a current mobile browser | M1 |
| O7 | Whether a nutritionist reviews the weekly summary during validation | No | M6 |

## Risks

| Risk | Response |
|---|---|
| Block definitions are wrong, or B vegetables are counted as CHO | Fixtures per preparation. `VEG_C` is normalized once. Equivalences are reviewed when the real plan is loaded |
| The agent invents quantities from a photo | The proposal goes through the engine and its questions. Confirmation is a separate step, and records stay editable |
| The judge is inconsistent or drifts with model changes | Versioned prompt and model, an evaluation set with agreement metrics against the deterministic baseline, and the per-block facts always shown before the verdict |
| Health data reaches the chat provider | The author's own choice, stated in the README. Tools return blocks and summaries, never photos. The demo uses a synthetic account |
| OAuth for MCP clients takes longer than expected | Stdio keeps the agent path usable locally. The spike comes before deployment work |
| Model costs grow | Per-call cost logging, monthly caps and manual logging that works without a model |
| Scope grows past the available time | Milestones are self-contained. Deferred items stay deferred until M6 is done |
