# Step 09: worker, judge and retrieval

The worker executes verdict and embedding jobs from PostgreSQL. Compose uses the backend image and starts the worker after migrations. Development and tests use local fake adapters by default.

## S09-01: transactional queue and upgrade

- **Choice:** confirmation and edits enqueue a verdict job in the revision transaction when the existing gate yields `computing`. Equivalence creation and updates enqueue embedding jobs in the version transaction. The migration queues current placeholder verdicts and active equivalence versions. Older placeholder verdicts become `stale`. Downgrading maps stale history to `failed` for compatibility with the previous API.
- **Alternatives:** publish jobs after commit, or wait for existing records to be edited to enqueue them.
- **Why:** the worker sees only committed changes. Users who upgrade can process the records they already have.
- **Learn more:** [D23](../07-decisions.md#decision-log), [Worker and jobs](../03-architecture.md#worker-and-jobs).

## S09-02: fenced leases and bounded retries

- **Choice:** `FOR UPDATE SKIP LOCKED` claims a job in a short transaction with a 120 s lease and a new token. An independent session renews the lease every 30 s during execution. An expired lease is reclaimable and consumes the abandoned attempt. Provider failures eligible for retry use exponential backoff starting at 5 s, up to one base delay of jitter and a floor from `Retry-After`. The worker caps each job at three attempts and 15 min. The HTTP adapter caps each call at 60 s or the time left on the job.
- **Alternatives:** keep a row lock throughout the call, rely on a heartbeat without a token, or let the HTTP client retry.
- **Why:** this keeps database transactions short. Only the current lease holder may publish a result. A provider can bill a lost response, so attempts and call reservations survive reclaim.
- **Learn more:** [PostgreSQL locking clauses](https://www.postgresql.org/docs/current/sql-select.html#SQL-FOR-UPDATE-SHARE).

## S09-03: revision checks, cancellation and repeat requests

- **Choice:** the worker locks the meal or equivalence and checks its current version before loading facts and again before publishing. An obsolete verdict result stays on its own revision as `stale`, displayed as “Desactualizado” in the existing web verdict view. Meal deletion cancels queued and active jobs in the same transaction, closes active attempt records and marks computing history stale. Account-owned foreign keys cascade on database deletion. REST and MCP retry a failed current verdict through the same use case and coalesce requests while it is computing.
- **Alternatives:** overwrite the current verdict by meal ID, discard all obsolete results, or require a meal edit to request a new verdict.
- **Why:** revision history can show what happened, and retries preserve the meal facts. Locks in meal then job order keep deletion and publication consistent when they race.
- **Learn more:** [AI verdict](../02-domain-and-scoring.md#ai-verdict), [OpenAPI contract](../../contracts/openapi.json).

## S09-04: explicit judge facts and a local fake

- **Choice:** the judge reads the pinned block results, evidence labels, slot key, required flag, variant, plan version, linked equivalence names and structured question outcomes. The snapshot excludes free-form meal notes and answers, dates, photos, actor and account IDs. The versioned es-AR prompt requests codes and directions from the facts. The validator checks output shape, citation coverage and claimed directions. The fake uses deterministic block deviations and does not use the evaluation baseline.
- **Alternatives:** send the whole meal view, reuse the baseline formula as the fake, or derive block facts again in the worker.
- **Why:** the immutable facts remain the source of truth. Minimizing input reduces incidental disclosure and keeps the fake and the baseline independent.
- **Learn more:** [Judge contract](../05-ai-and-evaluation.md#judge-contract-and-prompt).

## S09-05: one opt-in Anthropic request per attempt

- **Choice:** use the existing HTTP client with the Claude Messages API and a pinned API version. Enable through backend settings with a provider, key, model and rates. Tests use the fake and mock the HTTP transport. A call row records usage, cost, latency and outcome. Paid attempts reserve against a monthly USD 15 ceiling and per-account UTC quotas before dispatch under an advisory lock. A response with usage reconciles its reservation. A lost response retains the estimate.
- **Alternatives:** add the provider SDK with its own retry configuration, or an LLM framework. Admit all calls and compute spend after the fact.
- **Why:** there is one retry policy, no new orchestration dependency and a transactional spend check shared by workers. Pricing comes from explicit configuration so the adapter can account for the selected model.
- **Learn more:** [Claude Messages API](https://platform.claude.com/docs/en/api/messages/create), [Claude API errors](https://platform.claude.com/docs/en/api/errors), [Cost guardrails](../08-operations-and-privacy.md#cost-guardrails).

## S09-06: scoped hybrid search with lexical fallback

- **Choice:** store 128-dimensional versioned fake embeddings in pgvector. Search ranks the account's current active versions by weighted PostgreSQL full text and exact cosine distance, then applies reciprocal rank fusion with constant 60 and lexical-first ties. Vector candidates need cosine similarity of at least 0.25. With no eligible vectors the lexical order is unchanged. Automatic free-text classification retains lexical matches.
- **Alternatives:** a separate vector store, an approximate index, normalized score blending, or automatic classification from fake similarity.
- **Why:** the plan table is small and both ranks share its owner, active version and block filters. The fake exercises retrieval, while automatic classification avoids treating a hash collision as food identity.
- **Learn more:** [pgvector](https://github.com/pgvector/pgvector), [Retrieval](../05-ai-and-evaluation.md#retrieval).

## S09-07: same-path synthetic evaluation

- **Choice:** one command runs the real search over a throwaway pgvector database and compares the fake judge with the baseline on shared adherence cases. The report includes Recall@k, MRR, abstentions, agreement and gated cases. On this fixture, lexical retrieval finds 5 of 8 gold entries at rank one, hybrid finds 8 of 8, and hybrid abstains on 1 of 2 no-match cases. The judge agrees with the baseline on 6 of 7 eligible cases. Four cases are gated.
- **Alternatives:** simulate ranks in Python, add experiment tracking now, or label a private set for this step.
- **Why:** the harness covers the same SQL and adapter paths as application code and makes the fake's false positives visible without using private data or a paid service.
- **Learn more:** [Run the synthetic evaluation](../../evals/README.md), [Evaluation protocol](../05-ai-and-evaluation.md#evaluation-protocol).

## Left for later steps

- Run the provider against the configured model, confirm its capabilities and pricing, and calibrate the verdict scale with independently labeled cases.
- Select and evaluate an embedding model, set a no-match threshold on held-out queries, and expose retriever ranks and degraded status when callers need them.
- Add recognition jobs and the deployed model circuit breaker, cost alerts and reconciliation with provider billing.
