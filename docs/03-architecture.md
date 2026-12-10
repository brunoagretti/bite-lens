# Architecture

Version 0.3, 2026-12-10. Only the M0 scaffolding is implemented: the API skeleton with health probes, migrations, the PWA shell, Docker Compose and CI. Everything else is design.

Bite Lens is a modular monolith in Python: three entrypoints over one set of domain modules, one PostgreSQL database and a minimal online PWA. Scope and stack follow [D08](07-decisions.md#decision-log), [D14](07-decisions.md#decision-log), [D16](07-decisions.md#decision-log) and [D22](07-decisions.md#decision-log). Domain rules are in [domain and scoring](02-domain-and-scoring.md), models and evaluation in [AI and evaluation](05-ai-and-evaluation.md), and deployment, retention and costs in [operations and privacy](08-operations-and-privacy.md).

## Overview

```text
  PWA in a phone browser              AI chat app or local MCP client
         | HTTPS, session cookie              | stdio, or Streamable HTTP + OAuth
 +-------v-------+  +---------------+  +-------v-------+
 | api           |  | worker        |  | mcp           |
 | FastAPI       |  | job loop      |  | MCP SDK       |
 +-------+-------+  +-------+-------+  +-------+-------+
         |                  |                  |
 +-------v------------------v------------------v-------+
 | domain modules: plans, equivalences, meals,         |
 | questions, engine, verdict, recognition,            |
 | retrieval, summaries, accounts, audit               |
 +-------+------------------+------------------+-------+
         |                  |                  |
 +-------v-------+  +-------v-------+  +-------v-------+
 | PostgreSQL    |  | object        |  | model         |
 | and pgvector  |  | storage       |  | providers     |
 +---------------+  +---------------+  +---------------+
```

The PWA uploads photos straight to object storage through a signed URL that the API issues. Recognizer and judge calls run in the worker, never inside an HTTP request or a tool call. The three entrypoints ship in one container image with different start commands. Docker Compose runs the local stack, and the deployed shape is in [operations](08-operations-and-privacy.md).

## Entrypoints and domain modules

`bitelens.api` serves the REST API for the PWA, the BFF session and signed upload URLs. `bitelens.worker` claims jobs from PostgreSQL and runs recognizer, verdict and embedding work. `bitelens.mcp` is the MCP server over stdio or Streamable HTTP ([MCP](04-mcp.md#clients-and-transport)). A route, a tool or a job handler validates input, resolves the account and calls a use case. The use case owns one transaction, which is how the PWA and the chat share rules and transactions ([D08](07-decisions.md#decision-log)).

| Module | Responsibility |
|---|---|
| plans | Plan versions, meal slots, variant targets, training calendar and per-date overrides |
| equivalences | Versioned equivalences, composites, `VEG_C` normalization |
| meals | Drafts, confirmation, skips, revisions, idempotency keys, origin |
| questions | Rules that detect missing information and keep the verdict pending |
| engine | Deterministic per-block computation with `Decimal`, versioned |
| verdict | Judge adapter, verdict state, prompt and model versions |
| recognition | `Recognizer` interface, upload validation, image normalization, proposals |
| retrieval | Hybrid search over equivalences with PostgreSQL full text and pgvector ([D17](07-decisions.md#decision-log)) |
| summaries | Day status, weekly summary, patterns, next-meal suggestions |
| accounts | Users, sessions, allowlist, profile settings, account deletion |
| audit | Audit log for API writes and MCP tool calls |

- Domain code does not import FastAPI, the MCP SDK, storage SDKs or model SDKs. Adapters implement small interfaces for identity, storage, recognizer, judge and embeddings, only where an external dependency exists.
- SQLAlchemy runs synchronously at first, and async is adopted only after measuring a need. Each request, tool call or job gets its own [session](https://docs.sqlalchemy.org/en/20/orm/session_basics.html), never a shared singleton.
- The engine is the only place that computes blocks. The server recomputes blocks, verdicts and nutrients instead of trusting values sent by a client or an agent.
- No Kubernetes, Redis, separate services or external vector store. Each one is added only when a measured constraint requires it.

## Data model

Keys are UUIDs. Instants are UTC `timestamptz`, and each meal also keeps its local date and IANA time zone. Every private table has `user_id`, and composite foreign keys check that a referenced row belongs to the same account. Blocks, quantities and nutrients use `NUMERIC` in PostgreSQL and `Decimal` in Python. Unknown is stored as `null`, never as zero. Retrieval stays inside PostgreSQL, with no separate vector store.

| Table | Key fields and invariants |
|---|---|
| `users`, `sessions` | Identity provider subject, allowlist flag, locale, IANA time zone. A session stores only a hash of its opaque ID, with expiry and revocation |
| `training_calendar`, `day_overrides` | Weekly training or rest pattern and explicit per-date overrides |
| `plan_versions`, `meal_slots`, `slot_targets` | Effective dates that never overlap within an account, source, variants. Slot time and optional flag. Target `[L, U]` per variant and block, `null` when not prescribed |
| `equivalences`, `equivalence_versions`, `composite_ingredients` | Food, preparation, reference quantity and unit, block vector, scalable flag, source, optional nutrients with their source. Composite ingredients and yield, with oil marked as included or added |
| `equivalence_embeddings` | Equivalence version, embedding model and version, pgvector column. A full text column on the equivalence serves the lexical side |
| `meal_drafts` | Date, slot, mode (`consumed` or `before_eating`), items, evidence type, computed blocks, origin, expiry |
| `meals` | Local date, slot, status (`confirmed`, `skipped`, `deleted`), current revision, origin |
| `meal_revisions` | Immutable. Items with quantities and equivalence version references, block vector, plan version, variant, engine version, actor, origin |
| `questions`, `answers` | Trigger, affected blocks, blocking flag, answer or `unknown`, resolution (`answer` or `manual_blocks`) with the blocks it covers |
| `block_results` | Per revision and block: target, observed, difference, known or unknown, engine version |
| `verdicts` | Per revision: state, label, explanation, prompt version, model, linked model call |
| `idempotency_keys` | Account, key, operation, request hash, stored response |
| `media_assets` | Opaque storage key, content hash, MIME type, size, owner, state |
| `jobs`, `job_attempts` | Kind, target ID and revision, state, lease expiry, next run time, deadline, attempt count, error class |
| `recognition_proposals` | Job, recognizer implementation and configuration version, proposed items with quantities, matched equivalences, evidence, unknown fields. Blocks come from the engine |
| `model_calls` | Provider, model, prompt version, tokens, cost, latency, outcome. No prompt text or image |
| `audit_log` | Route or tool, client, account, time, affected IDs ([MCP](04-mcp.md#limits-and-auditing)) |

Plans and equivalences are versioned and never edited in place. When a new plan version takes effect is a domain rule ([domain and scoring](02-domain-and-scoring.md)). Every meal revision stores the plan version, variant, equivalence versions and engine version it was evaluated with, so later changes to the plan or the table never alter history. A verdict also stores its prompt version and model. Re-evaluating a day after a variant change adds revisions instead of rewriting old ones. Drafts, meals and revisions carry `origin`, either `pwa` or `mcp:<client>` ([D09](07-decisions.md#decision-log)). Actor and origin record who made a change and never grant access. The edit history of a meal is its ordered list of revisions. The recognizer proposal stays separate from the confirmed revision so corrections can be measured.

Confirm and skip require an idempotency key in both channels. A repeat with the same key and body returns the stored result, and the same key with a different body returns 409. Edits carry a base revision, and a stale base returns 409 instead of last write wins. A confirmation or an edit writes the meal, the revision, block results, answers and any verdict job in one transaction. Day and week views derive from current revisions. Main indexes: `(user_id, local_date, meal_slot_id)` on meals, `(user_id, effective_from)` on plan and equivalence versions, and `(state, run_after)` on jobs.

## API surface

The API lives under `/api/v1`. Session routes (`/auth/login`, `/auth/callback`, `/auth/logout`) and the health probes sit outside the versioned prefix. FastAPI generates the OpenAPI contract, which replaces the v0.2 reference file at M0 ([D22](07-decisions.md#decision-log)). The generated contract is authoritative, and the list below names resources, not a specification. See [contracts](../contracts/README.md).

| Resource | Purpose |
|---|---|
| `/profile`, `/training-calendar`, `/days/{date}/variant` | Locale, time zone and units. Weekly pattern and per-date override with explicit re-evaluation |
| `/plans`, `/plans/{id}/versions` | Plan setup and versions with slots, variants and targets |
| `/equivalences`, `/equivalences/{id}/versions`, `/equivalences/search` | Editable, versioned table with composites, and hybrid search |
| `/meal-drafts`, `/meal-drafts/{id}/answers`, `/meal-drafts/{id}/confirm` | Drafts from blocks, equivalences, text, a photo or "same as yesterday". Questions and answers. Confirmation with an idempotency key |
| `/simulations` | Per-block difference against a slot target, without saving, for "before eating" and planning |
| `/meals`, `/meals/{id}` | Confirmed and skipped meals, edits as new revisions, deletion, history and verdict |
| `/media/uploads`, `/media/{id}/complete`, `/meal-drafts/{id}/analyses`, `/analyses/{id}` | Signed upload, server-side validation, recognizer job and its proposal |
| `/days/{date}` | Per-block difference, remaining blocks, pending questions, coverage, verdicts |
| `/weeks/{start_date}`, `/next-meal-suggestions` | Weekly summary. Options for the remaining blocks, checked by the engine |
| `/account`, `/health/live`, `/health/ready` | Account deletion ([operations](08-operations-and-privacy.md)). Health probes with no private data |

Errors carry `code`, `message`, `fields` and `request_id`. Status codes: 401 for no session, 403 for a failed CSRF check, 404 for a missing record or one owned by another account, 409 for idempotency or revision conflicts, 422 for validation and 429 for rate or model quota limits. A recognizer failure never blocks manual logging. MCP tools map to the same use cases ([MCP](04-mcp.md#tools)).

## Worker and jobs

The POC queue is a `jobs` table in PostgreSQL ([D23](07-decisions.md#decision-log)). A use case inserts a job in the same transaction as the change that needs it, so no separate outbox is needed. Workers claim jobs with `SELECT ... FOR UPDATE SKIP LOCKED` and hold a lease that starts at 120 s and is renewed while an attempt runs. An expired lease makes the job claimable again. Whether the deployment keeps this table or adds a managed queue is decided in [operations](08-operations-and-privacy.md). Job kinds are `recognize`, when an upload for a PWA photo draft completes, `verdict`, when a revision is confirmed with no required question pending, and `embed`, when an equivalence version is created.

| Limit | Value |
|---|---|
| Provider timeout | 60 s per attempt |
| Attempts | At most three per job in total. Only transient failures (timeouts, 429, 5xx) are retried, with backoff, jitter and `Retry-After` |
| Job lifetime | 15 min from creation, then `failed` |
| Refusals, authorization and validation errors | No automatic retry |
| Model fallback | None. No automatic chain to a more expensive model |

Retries live in one layer. SDK retries are disabled or counted, so the SDK, the adapter and a reclaimed lease never multiply attempts. Handlers check job state and target revision before and after the provider call. A result for an outdated revision is stored as `stale` and never overwrites a confirmed meal or a newer edit. Deleting a meal or an account cancels its pending jobs. A lost response may still be billed, so each attempt is recorded in `model_calls` and counts against the caps in [operations](08-operations-and-privacy.md).

Confirmation returns the per-block facts at once and does not wait for the judge. Until a verdict is stored, the meal shows the verdict state `pending` or `computing`, and a failed job shows `failed` ([verdict states](02-domain-and-scoring.md#ai-verdict)). When a job fails, manual logging and the per-block facts stay available.

The recognizer receives the normalized image, minimal meal context and the authorized equivalence version. It never receives identity, weight or the full plan. Provider and model come from server configuration, never from user input. Prompts, models and evaluation are in [AI and evaluation](05-ai-and-evaluation.md).

## PWA

| Concern | Choice |
|---|---|
| Build and routing | [React](https://react.dev/learn), TypeScript and [Vite](https://vite.dev/guide/) as a static build, with React Router |
| UI | Tailwind CSS with own components based on [shadcn/ui](https://ui.shadcn.com/docs). Accessibility is verified, not assumed from the library |
| Forms | React Hook Form with Zod. The server validates again |
| API access | `fetch` through a TypeScript client generated from the OpenAPI contract. CI fails when the client drifts from the contract |
| State | [TanStack Query](https://tanstack.com/query/latest/docs/framework/react/overview) is optional, for remote queries such as job status, and its cache is cleared on sign-out or account change. No global store until a concrete need |

The PWA is online-only ([D14](07-decisions.md#decision-log)). It keeps no private data in IndexedDB, local storage or Cache Storage. A service worker, if present, caches only the versioned public shell, never `/api/*`, auth callbacks, photos or signed URLs. API and media responses send `Cache-Control: no-store`. A phone reaches the development server over HTTPS for real-device checks.

The web app manifest has a stable `id`, `name` and `short_name` set to Bite Lens, `start_url`, `scope`, `display: standalone`, theme and background colors, and 192 px and 512 px icons, including a maskable one. The page also links an `apple-touch-icon`. The app explains [installation](https://web.dev/learn/pwa/installation) after the first logged meal: the browser's own mechanism on Android and Add to Home Screen guidance on iOS. A missing install event is not an error, and the app works fully without installation.

## Security

- The API acts as a backend for frontend (BFF). It runs the OIDC authorization code flow with PKCE, `state` and `nonce`, verifies issuer, audience, signature and nonce, and sets an opaque cookie `__Host-bitelens_session` with `Secure`, `HttpOnly`, `Path=/` and `SameSite=Lax`. Tokens never reach `localStorage`, and provider secrets and model SDKs stay on the server.
- The PWA and the API share one HTTPS origin. Every mutation requires a CSRF token and an allowed `Origin` header.
- One identity provider serves the PWA session and MCP OAuth, chosen after the spike ([O2](07-decisions.md#open-questions)). Until then, local development uses the development sign-in adapter ([D24](07-decisions.md#decision-log)). MCP authentication, scopes and allowlist are in [MCP](04-mcp.md#authentication-and-access).
- The account always comes from the session or the MCP token. IDs in URLs, request bodies, tool arguments or model output never grant access. Every read and write checks ownership. Row-level security is not part of the POC. If it is added before any account outside the allowlist, it is tested and never replaces application scoping ([PostgreSQL row security](https://www.postgresql.org/docs/current/ddl-rowsecurity.html)).
- Strict CSP, pinned dependencies and no third-party analytics scripts. Logs carry request and job IDs, never cookies, tokens, signed URLs, photos or meal content ([operations](08-operations-and-privacy.md)).

| Upload control | Limit |
|---|---|
| File | At most 8 MiB. JPEG, PNG or WebP, checked from file content. Decoded image up to 20 MP |
| Normalization | Orientation fixed, EXIF stripped, re-encoded with the long side at most 1,280 px before any provider call |
| HEIC | Accepted only after conversion is checked on real devices. Until then, a compatible capture or manual logging |
| Signed URLs | Upload URL valid for 10 min, bound to the owner and an opaque key. Private download URL valid for 5 min, issued after an ownership check |

A signed URL is a temporary bearer credential, so it is never logged or used as a share link ([S3 presigned URLs](https://docs.aws.amazon.com/AmazonS3/latest/userguide/using-presigned-url.html)). Upload handling follows the [OWASP File Upload Cheat Sheet](https://cheatsheetseries.owasp.org/cheatsheets/File_Upload_Cheat_Sheet.html). Photo retention is in [operations](08-operations-and-privacy.md).

## Repository layout

One repository holds the PWA, backend, contracts, evaluation, infrastructure and docs. pnpm manages the PWA and uv manages the backend, with no additional monorepo tool.

```text
bite-lens/
  apps/web/          PWA: React, TypeScript, Vite (pnpm)
  backend/           Python project (uv)
    src/bitelens/    api/, worker/ and mcp/ entrypoints, plus domain modules:
                     plans/ equivalences/ meals/ questions/ engine/ verdict/
                     recognition/ retrieval/ summaries/ accounts/ audit/
    migrations/      Alembic
    tests/
  contracts/         generated OpenAPI contract and synthetic examples
  scripts/           v0.2 contract validator, replaced at M0
  evals/             evaluation sets, harness and reports
  infra/             Terraform
  docs/
  compose.yaml       local stack with PostgreSQL and pgvector
```

Entrypoints depend on domain modules, never the reverse. Inside each module, domain rules, use cases and adapters stay separate. Production code never imports from `evals`. The backend uses [uv](https://docs.astral.sh/uv/), [Ruff](https://docs.astral.sh/ruff/) and pytest, and the PWA uses Oxlint, Vitest and Playwright. Type checks run with mypy in strict mode and `tsc`. Lockfiles pin versions, container images never use `latest` tags and CI pins actions by commit SHA. Dependency resolution skips releases published less than 7 days earlier (uv `exclude-newer`, pnpm `minimumReleaseAge`).

## Testing strategy

| Level | Covers | Runs against |
|---|---|---|
| Domain | Engine and question rules on the synthetic plan and adherence fixtures: composites without double counting, `VEG_C` normalized once, oil questions, variants, "same as yesterday", unknown never zero | Pure Python, no I/O |
| API and worker | Routes, session, CSRF, ownership, idempotency, stale revisions, migrations. Jobs with fake providers: timeouts, the attempt cap, no retry on refusal, lease expiry, stale results, deletion during a job | PostgreSQL in Docker with migrations applied |
| MCP tools | Every tool called in process: ownership, idempotency, questions blocking the verdict, origin recorded. A manual check with the MCP Inspector | In-process MCP client and PostgreSQL |
| PWA | Components, forms and Zod schemas | Vitest |
| End-to-end | Plan setup, manual logging, editing with history, photo logging. Day and week numbers match between the PWA and MCP, and no confirmed meal is lost or duplicated across channels | [Playwright](https://playwright.dev/docs/intro) on the Compose stack, plus a real phone |

Automated browser tests do not replace real-phone checks of camera capture, installation and HEIC. Model and retrieval evaluation is in [AI and evaluation](05-ai-and-evaluation.md).

## Deferred: offline-first

The unpublished v0.2 design covered offline-first storage and sync. It is deferred ([D14](07-decisions.md#decision-log), [Later](06-roadmap.md#later)) and needs a new design pass. It covered:

- IndexedDB storage partitioned per account.
- A durable outbox written in the same local transaction as each record.
- Push and pull sync with operation IDs, base revisions and a server cursor.
- Explicit conflict resolution between devices.
- Tombstones so replayed operations never resurrect deleted records.
- Encrypted local storage with a non-extractable per-account key.
