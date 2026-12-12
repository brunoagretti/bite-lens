# Implementation log

Started 2026-12-11. This log records how the [roadmap](06-roadmap.md) is being implemented and every implementation decision taken along the way, so each one can be reviewed and learned from later. Scope decisions stay in the [decision log](07-decisions.md). Implementation decisions live here, one file per step, because they change more often and matter mostly to whoever reads the code.

Coding agents write the code under the author's direction ([D25](07-decisions.md#decision-log)). On 2026-12-11 the author asked for an autonomous run that implements as much of the roadmap as possible, with the agent taking the decisions and recording them here for later review.

## How to read a decision

Each step file has entries with the same shape:

- **Choice:** what was done.
- **Alternatives:** what else was considered.
- **Why:** the reason, including what would make the choice change.
- **Learn more:** official documentation or a reference worth reading.

Decision IDs are `S<step>-<number>`, for example `S02-04`. A later decision that replaces an earlier one says so.

## Working rules for the autonomous run

- Steps are delegated to subagents in separate worktrees: Codex (medium reasoning effort) first, and one Claude subagent at a time after the Codex workspace ran out of credits. One branch and one pull request per step, merged with a rebase after CI passes. Each pull request lists the decisions it implements.
- Steps that do not depend on each other may run in parallel in separate worktrees.
- Every behavior from the design docs that a step implements gets a test. What a step leaves out is listed in its file.
- Nothing outward-facing beyond this repository: no cloud resources, no paid model calls, no third-party accounts.

## Progress

| Step | Milestone | Content | Status |
|---|---|---|---|
| [00](implementation/00-scaffolding.md) | M0 | Backend, PWA, Compose and CI scaffolding | Merged, [#1](https://github.com/brunoagretti/bite-lens/pull/1) |
| [01](implementation/01-engine.md) | M0, M1 | Block engine, pending reasons, baseline and English fixtures | Merged, [#2](https://github.com/brunoagretti/bite-lens/pull/2) |
| [02](implementation/02-accounts-plans-equivalences.md) | M0, M1 | Dev sign-in, profile, plans, training calendar, equivalences, audit, generated OpenAPI replacing v0.2 | Merged, [#4](https://github.com/brunoagretti/bite-lens/pull/4) |
| [03](implementation/03-meals.md) | M1 | Meals API: drafts, questions, confirm, skip, edits, simulations, day status, variant re-evaluation | Merged, [#5](https://github.com/brunoagretti/bite-lens/pull/5) (squashed: an intermediate commit failed the contract drift test) |
| [04](implementation/04-pwa-foundation.md) | M1 | PWA foundation: routing, Tailwind and shadcn/ui, session, manifest, API layer | Merged, [#3](https://github.com/brunoagretti/bite-lens/pull/3) |
| [05](implementation/05-pwa-plan-equivalences.md) | M1 | PWA: generated API client, plan setup, training calendar and equivalence screens | Merged, [#6](https://github.com/brunoagretti/bite-lens/pull/6) |
| [06](implementation/06-pwa-logging.md) | M1 | PWA: day view, manual logging, questions, history and editing | Merged, [#8](https://github.com/brunoagretti/bite-lens/pull/8). Check on a physical phone still pending |
| [07](implementation/07-mcp-local.md) | M2 | Local MCP server over stdio with tools, resources, prompts and audit | Merged, [#7](https://github.com/brunoagretti/bite-lens/pull/7). [Codex CLI confirmation verified](#manual-mcp-verification) |
| [08](implementation/08-weekly-and-suggestions.md) | M5 | Weekly summary, patterns and next-meal suggestions, over the API and MCP | Merged, [#9](https://github.com/brunoagretti/bite-lens/pull/9) |
| [09](implementation/09-worker-judge-retrieval.md) | M4 | Verdict worker, judge adapters and hybrid retrieval | Merged, [#10](https://github.com/brunoagretti/bite-lens/pull/10) |
| [10](implementation/10-pwa-weekly-insights.md) | M5 | PWA: weekly summary, patterns and next-meal suggestions | Merged, [#11](https://github.com/brunoagretti/bite-lens/pull/11) |

## Manual MCP verification

On 2026-12-11, Codex CLI 0.175.0 connected over stdio to the `synthetic-demo` account in an isolated PostgreSQL instance. In one conversation it called `get_plan` and `propose_meal`, then called `confirm_meal` after an explicit confirmation. `get_day_status` returned the confirmed meal. The PWA diary went from 0 of 1 to 1 of 1 declared meals, and the detail view matched the MCP meal ID and origin `mcp:codex-mcp-client`.

The draft contained explicit block counts and required zero follow-up questions. The standalone seed failed during test setup until the meal revision model was imported. The seed now registers that model before creating embedding jobs, with a separate-process regression test.

## Remaining work

Steps 00 through 10 are merged into `main`. The [roadmap](06-roadmap.md) defines the exit criteria for each milestone.

| Milestone | Pending |
|---|---|
| [M1. Manual logging](06-roadmap.md#m1-domain-core-and-manual-logging) | Log a full synthetic day on a physical phone. Verify block totals, before-eating simulation and edit history. Check accessibility with assistive technology. |
| [M2. Local MCP](06-roadmap.md#m2-local-mcp-server) | Check the server in MCP Inspector, answer a blocking question in a target chat client, and compare the week totals with the PWA. |
| [M3. Remote MCP and deployment](06-roadmap.md#m3-remote-mcp-and-deployment) | Test identity providers against the target clients. Implement Streamable HTTP, OAuth and the account allowlist. Deploy to AWS with Terraform and provision an isolated synthetic demo account. |
| [M4. AI layer](06-roadmap.md#m4-ai-layer) | Add photo recognition. Evaluate an embedding model and a no-match threshold on held-out queries. Validate the Anthropic adapter against a real model and compare judge outputs with human labels and the deterministic baseline. |
| [M5. Planning and insights](06-roadmap.md#m5-planning-and-weekly-insights) | Plan a day and a week from a chat client and validate each meal with `simulate_meal`. Profile restrictions and concrete plate adjustments remain open. |
| [M6. Validation and case study](06-roadmap.md#m6-validation-and-case-study) | Load the real plan privately and use the app for two to four weeks. Publish measured results, a demo video and a case study. |

The autonomous run used local infrastructure, synthetic data and simulated model calls. Remote deployment and live provider runs were deferred.
