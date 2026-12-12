# Step 07: local MCP server

Milestone M2. The `bitelens.mcp` entrypoint over stdio: read and write tools, resources, prompts, origin on every write and one audit entry per tool call. It implements D06 to D11 for local clients. The [backend README](../../backend/README.md#using-the-mcp-server) explains how to connect Claude Code, Codex CLI, Claude Desktop and the MCP Inspector.

Code: `backend/src/bitelens/mcp/`, `backend/src/bitelens/audit/`, `accounts.service.dev_account`. Migration `0004`. Tests: `backend/tests/mcp/`.

## S07-01: the official Python SDK, version 2

- **Choice:** the `mcp` package 2.3.0, the current stable release, with its high-level `MCPServer`. Tools are typed Python functions; the SDK derives each input schema from the parameters and each output schema from `Annotated[CallToolResult, View]`.
- **Alternatives:** the maintained 1.x line (`FastMCP`), the separate FastMCP project, or the SDK's low-level `Server` with hand-written schemas.
- **Why:** version 2 is the stable line and speaks both the handshake protocol versions (2025-11-25 and earlier) and 2026-07-28, which drops the initialize handshake, so it serves older and newer clients. Its in-memory `Client` runs a server in process for tests. Deriving schemas from the existing Pydantic commands and views keeps one definition per shape. The `exclude-newer` window does not affect it: 2.3.0 was published in October 2026.
- **Learn more:** [Python SDK](https://py.sdk.modelcontextprotocol.io/), [what's new in v2](https://py.sdk.modelcontextprotocol.io/whats-new/), [SDK tools](https://py.sdk.modelcontextprotocol.io/servers/tools/), [MCP tools specification](https://modelcontextprotocol.io/specification/2025-11-25/server/tools).

## S07-02: synchronous tools over the shared use cases

- **Choice:** each tool is a synchronous function that builds the API's command and calls the same service function as the REST route, with `origin=mcp:<client>`. The SDK runs synchronous tools on a worker thread. Composite reads (plan of a day, search with units) live in `mcp.reads` and only combine service calls.
- **Alternatives:** async tools with an async SQLAlchemy stack, or tools that call the REST API over HTTP.
- **Why:** the services are synchronous and own their transactions (S02-01, S03-01). Calling them directly is D08; going through HTTP would add CSRF, sessions and a second serialization for nothing. Worker threads keep the stdio loop responsive.
- **Learn more:** [AnyIO worker threads](https://anyio.readthedocs.io/en/stable/threads.html).

## S07-03: one development account per process

- **Choice:** `BITELENS_MCP_ACCOUNT` names a development handle (`synthetic-demo` after `bitelens.seed`). The process exits unless the environment is `development` or `test`, and when the account does not exist. `accounts.service.dev_account` looks the account up on every call and never creates it.
- **Alternatives:** create the account on first use like development sign-in, cache the account at start-up, or accept a token in the environment.
- **Why:** stdio has no authentication, so the process is the identity, the same trust level as the development sign-in adapter (S02-04). A typo should fail instead of creating an empty account. Looking the account up per call picks up a disabled account or a new profile time zone without a restart. OAuth arrives with the remote server in M3.
- **Learn more:** [MCP authorization](https://modelcontextprotocol.io/specification/2025-11-25/basic/authorization) (which does not apply to stdio), [MCP transports](https://modelcontextprotocol.io/specification/2025-11-25/basic/transports).

## S07-04: a per-call transaction around the use case and its audit entry

- **Choice:** `Runtime.call` opens one connection transaction per tool call. The session joins it with `create_savepoint`, so the use case's own `db.begin()` becomes a savepoint. After the use case, the call writes its audit entry and the outer transaction commits both. When the use case fails, its savepoint rolls back and the audit entry of the failure still commits.
- **Alternatives:** pass a route to the services so `record_write` joins their transaction, as the REST routes do, or write the audit entry after the commit in a separate transaction.
- **Why:** the services only audit successful writes, so reads, idempotent replays and refusals would leave no entry. A separate transaction could lose the entry of a committed write. The savepoint keeps every service unchanged and gives exactly one entry per call. Locks taken by a confirmation are held until the audit insert commits, a few milliseconds more. Tests swap the connector for a savepoint inside the test transaction, the same pattern as S02-14.
- **Learn more:** [SQLAlchemy external transactions](https://docs.sqlalchemy.org/en/20/orm/session_transaction.html#joining-a-session-into-an-external-transaction-such-as-for-test-suites), [PostgreSQL savepoints](https://www.postgresql.org/docs/18/sql-savepoint.html).

## S07-05: audit columns for client and outcome

- **Choice:** migration `0004` adds `client` (nullable) and `outcome` (default `ok`) to `audit_log`. A tool call stores `route = tool <name>`, the origin, `ok` or the error code, and the affected IDs: the IDs in the arguments plus those the result returned or changed. It stores no arguments, text, answers or results. REST writes keep `client` null.
- **Alternatives:** encode the client in `route`, or a separate table for MCP calls.
- **Why:** the architecture already lists client as an audit field, and one table answers "what did this client do to this account" for both channels. Recording the requested IDs of a refused call shows probing of other accounts' IDs without storing content. Calls that fail the SDK's argument validation never reach Bite Lens and are not recorded. Resource reads are not audited either: the SDK does not give static resources the request context, so the client would be unknown.
- **Learn more:** [OWASP logging cheat sheet](https://cheatsheetseries.owasp.org/cheatsheets/Logging_Cheat_Sheet.html).

## S07-06: origin from the reported client name

- **Choice:** `mcp:<client>` comes from `clientInfo.name`, which arrives in the initialize request (2025-11-25) or in each request's `_meta` (2026-07-28). The SDK exposes both as `session.client_params`. The name is lowercased and reduced to the stored origin pattern, for example `Claude Code` to `mcp:claude-code`. Without a name the origin is `mcp:unknown`.
- **Alternatives:** a fixed `mcp:local`, or refusing clients that send no name.
- **Why:** the PWA shows which client logged each record, which is the M2 exit criterion. The name is self-reported, so it only attributes a record and never grants access; the account comes from the process. Client info is optional in 2026-07-28, so refusing would lock out valid clients.
- **Learn more:** [MCP lifecycle](https://modelcontextprotocol.io/specification/2025-11-25/basic/lifecycle), [2026-07-28 changelog](https://modelcontextprotocol.io/specification/2026-07-28/changelog).

## S07-07: the API's views as structured results, plus a short text form

- **Choice:** drafts, meals, simulations and day status return the API's `DraftView`, `MealView`, `SimulationView` and `DayStatusView` as structured content, with the matching output schema. Plan and search use small MCP views (`DayPlanView`, `EquivalenceSearchView`). Each result also has a text form that lists the per-block facts before questions and the verdict, and drafts end with the approval reminder.
- **Alternatives:** compact MCP-only views, or text only.
- **Why:** reusing the views makes "same numbers as the PWA" true by construction, and the end-to-end test compares the MCP day status and meal with the API's JSON for equality. Some clients pass only the text content to the model, so the text carries the facts in the order the domain requires (facts before judgment).
- **Learn more:** [structured tool output](https://modelcontextprotocol.io/specification/2025-11-25/server/tools#structured-content).

## S07-08: tool errors with a code and a hint

- **Choice:** refusals and domain errors return a tool result with `isError: true`, text `Error <code>: <message>` with a hint, and structured content `{"error": {code, message, hint, fields}}`. Codes come from the service error `fields` (S03-17): `draft_expired`, `slot_not_in_plan`, `slot_taken`, `future_date`, `no_plan`, `idempotency_key_reused`, `question_not_found`, `invalid_answer` and others. To make this mapping possible, the services' not-found errors now name what is missing (`draft: not_found`, `date: no_plan`). The REST envelope gains these fields and its contract is unchanged.
- **Alternatives:** JSON-RPC protocol errors, or mapping by message text.
- **Why:** the specification reserves protocol errors for protocol problems and asks for execution errors in the result so the model can correct itself. Fields are stable where messages are not. Arguments that fail the input schema are rejected by the SDK before the tool runs, with the SDK's own message and no Bite Lens code.
- **Learn more:** [MCP tool error handling](https://modelcontextprotocol.io/specification/2025-11-25/server/tools#error-handling).

## S07-09: confirmation needs every blocking question asked

- **Choice:** `confirm_meal` refuses with `question_pending` while a blocking question has no answer at all, listing the question IDs. `unknown` and `skipped` are answers, so a meal with unknown blocks can still be confirmed with a pending verdict (D10). Tool descriptions, server instructions and the draft text tell the agent to show the per-block facts and answers and get an explicit yes. The server does not use elicitation.
- **Alternatives:** confirm with unanswered questions, as the REST API allows, or ask for confirmation through elicitation.
- **Why:** in the PWA the person sees the questions on screen; in the chat only the agent sees them, so the server makes the asking step unskippable without turning unknown into a default. Elicitation support varies by client and the 2026-07-28 revision changes how servers request input, so it waits for the M3 client checks. The server still cannot prove a person said yes; drafts expire, confirmation is idempotent and every record is attributable and editable in the PWA.
- **Learn more:** [MCP elicitation](https://modelcontextprotocol.io/specification/2025-11-25/client/elicitation), [MCP tools security considerations](https://modelcontextprotocol.io/specification/2025-11-25/server/tools#security-considerations).

## S07-10: agents work only on their own drafts

- **Choice:** `answer_meal_questions` and `confirm_meal` load the draft first and refuse with `draft_not_allowed` when it edits a confirmed meal (`draft: edit`) or was started in the PWA (`draft: pwa`). There is no tool for plans, targets, equivalences, edits or deletion.
- **Alternatives:** accept any draft of the account.
- **Why:** D09 keeps edits in the PWA. Confirming an edit draft from the chat would append a revision to a confirmed meal, and finishing a PWA draft from the chat would mix two origins in one record. The tool list test checks the exact set of tools.

## S07-11: tool inputs reuse the API's commands

- **Choice:** items, answers and manual blocks use the API's Pydantic types, including exact decimals, so JSON floats are rejected as in REST. Dates default to the account's local today. `evidence` stores evidence type `agent_description`, and a proposal without it is `free_text`. `propose_meal` has no `added_oil` argument: oil is declared through the `OIL_UNKNOWN` answer or an item with role `added_oil`. Idempotency keys follow the REST header pattern.
- **Alternatives:** accept floats for convenience, require explicit dates, or expose `added_oil: none`.
- **Why:** one validation for both channels (S02-11), and the schema already advertises strings or integers. Agents rarely know the user's local date. An upfront "no oil" flag would let an agent skip the oil question that D10 wants asked.

## S07-12: annotations

- **Choice:** reads and `simulate_meal` are read-only. `propose_meal` is not idempotent because each call creates a draft. `answer_meal_questions`, `confirm_meal` and `skip_meal` are idempotent and not destructive. Every tool is closed-world.
- **Alternatives:** mark confirmation destructive so clients always ask.
- **Why:** annotations describe effects: a simulation saves nothing even though the design lists it among write tools, and confirmation only adds records that stay reversible in the PWA. Clients treat annotations as hints, which is why S07-09 does not rely on them.
- **Learn more:** [tool annotations](https://modelcontextprotocol.io/specification/2025-11-25/schema#toolannotations).

## S07-13: search returns units the agent can use

- **Choice:** `search_equivalences` adds the reference quantity, scaling and `accepted_units` (the reference unit, plus grams for a linear household measure with a mass) to the lexical search results. `get_week_summary` is left for step 08.
- **Why:** an `equivalence` item with a unit the engine cannot use only produces a `PORTION_UNKNOWN` question (S03-03), so the agent needs the units up front. A week summary needs the patterns and tendencies of step 08 and was not a thin wrapper.

## S07-14: JSON resources and step-by-step prompts

- **Choice:** `bitelens://plan/current` returns today's `PlanVersionView` with both variants, `bitelens://equivalences` the current table with units, and the `bitelens://day/{date}` template the same `DayStatusView` as `get_day_status`, all as `application/json`. Errors are resource errors. The prompts `log_meal`, `plan_next_meal` and `weekly_review` are user messages with numbered steps that name the tools, and each says not to give medical or nutritional advice. Until step 08, `weekly_review` reads seven day statuses.
- **Alternatives:** text resources, or prompts with few instructions.
- **Why:** the views are the contract the tools already return. Spelling out the steps in the prompts repeats the approval and question rules where the user starts a flow.
- **Learn more:** [MCP resources](https://modelcontextprotocol.io/specification/2025-11-25/server/resources), [MCP prompts](https://modelcontextprotocol.io/specification/2025-11-25/server/prompts).

## S07-15: in-process tests on both protocol eras

- **Choice:** tests build the server over the test transaction and connect the SDK's `Client` in process, with `mode="legacy"` (the initialize handshake) by default and one test on 2026-07-28 (`mode="auto"`). They run with the AnyIO pytest plugin. A manual run drove the real stdio process through the SDK's stdio client on a throwaway database, on both protocol versions, and checked that production settings refuse to start.
- **Alternatives:** spawn the stdio process in CI tests.
- **Why:** in-process calls exercise the same handlers, schemas and serialization in milliseconds, inside the rolled-back test transaction. The stdio run covers the process start and the transport once.
- **Learn more:** [SDK testing guide](https://py.sdk.modelcontextprotocol.io/get-started/testing/), [AnyIO testing](https://anyio.readthedocs.io/en/stable/testing.html).

## Left for later steps

- `get_week_summary`, `suggest_next_meal` and a `weekly_review` prompt over the week tool (step 08).
- Streamable HTTP, OAuth, scopes, the account allowlist and rate limits (M3), and a check of elicitation and the 2026-07-28 input flow in the target clients.
- A manual session with MCP Inspector and a chat flow with a blocking question. The [Codex CLI check](../implementation-log.md#manual-mcp-verification) verified confirmation and display in the PWA for a draft with explicit block counts.
- Coded errors for arguments that fail the SDK's schema validation, which would need SDK middleware.
- Auditing resource reads, audit retention, and concurrency tests with separate connections.
