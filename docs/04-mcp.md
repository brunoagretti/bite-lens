# MCP server

Version 0.5, 2026-12-11. The local stdio server (M2) is implemented in [step 07](implementation/07-mcp-local.md), and the M5 tools `get_week_summary` and `suggest_next_meal` in [step 08](implementation/08-weekly-and-suggestions.md). The remote server and OAuth are design only. Bite Lens exposes its plan, records and engine as an MCP server so the author can query, plan and log meals from the AI chat apps used every day. Decisions D06 to D11 and D20 in the [decision log](07-decisions.md#decision-log) frame this document.

## Clients and transport

| Phase | Transport | Clients | Milestone |
|---|---|---|---|
| Local development | stdio | Claude Code, Codex CLI, Claude Desktop | [M2](06-roadmap.md#m2-local-mcp-server) |
| Daily use | Streamable HTTP over public HTTPS | Chat apps that accept remote MCP connectors, such as claude.ai on web, desktop and mobile, and ChatGPT. Local clients can also use it | [M3](06-roadmap.md#m3-remote-mcp-and-deployment) |

Each client's current support for remote servers, OAuth and optional features such as elicitation is checked during the M3 spike. This document does not assume it.

The server is a third entrypoint of the backend (`bitelens.mcp`), next to the API and the worker. It calls the same domain services in the same transactions as the API. It does not call the REST API over HTTP.

## Authentication and access

- Stdio runs as a local process bound to one account, configured through an environment variable. It is meant for development with synthetic data.
- The remote server follows the MCP authorization specification in force at implementation time: OAuth 2.1 with PKCE, protected resource metadata, tokens bound to this server as their audience, and a client registration mechanism the target clients support.
- The identity provider is chosen after the spike ([O2](07-decisions.md#open-questions)). It must handle registration and login from the target chat clients.
- Only allowlisted accounts can sign in. Tokens carry `read` and `write` scopes, and write tools require `write`.
- Every tool call is checked for account ownership of the requested plan, day or meal, the same as in the API.

## Tools

Tool annotations mark read-only and destructive behavior so clients can ask for approval. Results are structured objects. Their text form is short and lists the per-block facts before any verdict.

### Read

| Tool | Input | Returns |
|---|---|---|
| `get_plan` | `date` (default today) | Active plan version, selected variant, slots with block targets |
| `get_day_status` | `date` | Logged meals per slot, per-block difference, remaining blocks, pending questions, coverage, verdicts |
| `get_week_summary` | `start_date` | Coverage with numerator and denominator, per-block tendencies, patterns that meet the threshold, verdict distribution |
| `get_meal` | `meal_id` | Items, equivalences, blocks, answers, origin, verdict and edit history |
| `search_equivalences` | `query`, optional `block` | Ranked equivalences with block vectors and units ([D17](07-decisions.md#decision-log)) |

### Write

| Tool | Input | Effect |
|---|---|---|
| `propose_meal` | `date`, `slot`, `items` (free text, equivalence references or block counts, with quantities), optional `evidence` (for example, the agent's description of a photo), `mode` (`consumed` or `before_eating`) | Creates a draft, computes blocks and returns `draft_id`, the per-block difference and any pending questions. Commits nothing |
| `answer_meal_questions` | `draft_id`, `answers` (including `unknown` or manual block resolution) | Recomputes the draft and returns the remaining questions |
| `confirm_meal` | `draft_id`, `idempotency_key` | Saves the meal as consumed and returns the per-block facts at once. The verdict comes back as `pending` with its reasons, or as `computing` while the judge job runs ([verdict states](02-domain-and-scoring.md#ai-verdict)). `get_meal` returns it later. Repeating the key returns the same meal |
| `simulate_meal` | `date`, `slot`, `items` | Returns the per-block difference against the slot target without saving. Used for "before eating" and for planning |
| `skip_meal` | `date`, `slot`, `idempotency_key` | Records that the slot's meal was not eaten. It counts toward coverage, not adherence |
| `suggest_next_meal` | `date`, optional `slot`, optional constraints | Options built from the plan's equivalences that cover remaining blocks within the slot target, each checked by the engine. Available from [M5](06-roadmap.md#m5-planning-and-weekly-insights) |

Agents cannot edit plans, targets or equivalences, and cannot delete meals ([D09](07-decisions.md#decision-log)). Those actions stay in the PWA, where every record from MCP appears with its origin `mcp:<client>` and can be edited or deleted.

## Human approval

Confirmation is a separate tool so the agent has to present the draft and get an explicit yes before saving. Tool descriptions tell the agent to show the per-block summary and the answers before calling `confirm_meal`. Where the client supports elicitation, the server can ask for confirmation directly. Otherwise it relies on the two-step flow.

The server cannot prove that a person approved a call. It limits the damage instead: drafts expire, confirmation is idempotent, agents cannot delete or change the plan, and every write is attributable and reversible in the PWA.

## Questions before the verdict

`propose_meal` and `answer_meal_questions` return the same questions the PWA would ask: added oil, container depth, composite contents, preparation and quantity, depending on what is missing ([domain and scoring](02-domain-and-scoring.md)). The agent asks them in the chat. An `unknown` answer is stored as `unknown`. It is not turned into a default. If a required block stays unknown and no manual resolution is given, the meal can be confirmed but its verdict stays pending ([D10](07-decisions.md#decision-log)). `confirm_meal` refuses with `question_pending` while a blocking question has no answer at all, so the agent has to ask it first. `unknown` counts as an answer.

## Photos from the chat

When the user sends a photo in the chat, the chat model describes the items and calls `propose_meal` with structured items and the description as `evidence` ([D11](07-decisions.md#decision-log)). The photo never reaches Bite Lens on this path. The engine treats the description as a proposal, applies the questions and stores the evidence type `agent_description`. Photo-based logging in the PWA uses the server recognizer instead ([AI and evaluation](05-ai-and-evaluation.md)).

## Resources and prompts

| Kind | Name | Content |
|---|---|---|
| Resource | `bitelens://plan/current` | Active plan version with slots, variants and targets |
| Resource | `bitelens://equivalences` | Current equivalence table, including composites |
| Resource template | `bitelens://day/{date}` | Same content as `get_day_status` |
| Prompt | `log_meal` | Guides logging from text or a photo: propose, ask the questions, show the summary, confirm |
| Prompt | `plan_next_meal` | Reads the day status and suggests options validated with `simulate_meal` |
| Prompt | `weekly_review` | Summarizes the week with coverage, patterns and pending questions, without medical advice |

## Limits and auditing

- Rate limits per token and account. Model-backed work, such as the verdict, counts against the monthly caps in [operations](08-operations-and-privacy.md).
- Every write requires an idempotency key or a draft. Drafts expire after 24 hours, the same as drafts created in the PWA.
- An audit log records the tool, client, account, time and affected IDs. It stores no prompts, chat content or photos.
- Errors come back as tool results with a code and an actionable message, for example `question_pending`, `draft_expired` or `slot_not_in_plan`.

## Privacy

Using the MCP server sends personal health data (plan, meals, blocks) to the chat provider. For the author, this is a deliberate choice, and the README states it. Tools return blocks, summaries and IDs, never photos, and responses carry no names or contact details. The public demo uses a synthetic account. Retention and providers are covered in [operations and privacy](08-operations-and-privacy.md).

## Verification

- M2: in-process tests for every tool (ownership, idempotency, questions blocking the verdict, origin recorded), a manual check with the MCP Inspector, and an end-to-end log-and-query run from one local client.
- M3: OAuth registration and login from each target chat client, token audience and scope checks, rejection for non-allowlisted accounts, and the same end-to-end run from a phone.
