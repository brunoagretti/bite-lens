# Synthetic evaluation

With PostgreSQL and pgvector running and the same database privileges as the backend tests, run this command from the repository root.

```shell
cd backend && uv run python ../evals/run.py
```

The script migrates a temporary database, enqueues embeddings for the synthetic entries, and runs both retrieval variants through the backend search. It drops the database when finished. `BITELENS_DATABASE_URL` selects the server. Both reports use fake adapters.

- **Retrieval.** Recall@1, @3 and @5 and mean reciprocal rank use in-table queries. The no-match cases report abstention separately. The set includes aliases, preparation variants, a synthetic composite and block filters.
- **Judge.** The engine gates the shared adherence cases before the fake judge runs. Plain agreement compares its verdict with these fixed baseline bands: 100 for `on_plan`, 75 to 99 for `minor_deviation`, and 0 to 74 for `off_plan`. The report gives the case counts by baseline and judge label. These cases exercise the pipeline and provide no independent reference labels.

The fixtures describe synthetic equivalences. The scores reflect their specific names and queries and cannot establish provider quality.
