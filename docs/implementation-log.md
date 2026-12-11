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
| [07](implementation/07-mcp-local.md) | M2 | Local MCP server over stdio with tools, resources, prompts and audit | Merged, [#7](https://github.com/brunoagretti/bite-lens/pull/7). Manual check with the MCP Inspector and a real client still pending |
| [08](implementation/08-weekly-and-suggestions.md) | M5 | Weekly summary, patterns and next-meal suggestions, over the API and MCP | Merged, [#9](https://github.com/brunoagretti/bite-lens/pull/9) |
| [09](implementation/09-worker-judge-retrieval.md) | M4 | Verdict worker, judge adapters and hybrid retrieval | Merged, [#10](https://github.com/brunoagretti/bite-lens/pull/10) |
| [10](implementation/10-pwa-weekly-insights.md) | M5 | PWA: weekly summary, patterns and next-meal suggestions | Implemented in the step 10 branch |

Out of scope for the autonomous run, because they need accounts, credentials or spending: the identity provider and remote MCP (M3), AWS deployment (M3), real model calls and their evaluation runs (M4), and own-use validation (M6).
