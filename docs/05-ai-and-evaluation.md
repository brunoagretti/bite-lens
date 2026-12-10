# AI and evaluation

Version 0.3, 2026-12-10. Design only: nothing is implemented, no model has been called and no metric has been measured.

Bite Lens uses models in three places. The recognizer reads PWA photos, retrieval matches text to the plan's equivalences, and the judge writes the adherence verdict. The deterministic engine owns blocks, questions and the verdict gate, and every path keeps working without a model. Decisions [D11, D12, D13 and D17](07-decisions.md#decision-log) and open questions [O3 and O4](07-decisions.md#open-questions) frame this document.

## Shared rules

- Models propose or explain. Only the engine computes blocks, from the plan's equivalence table and confirmed quantities ([domain and scoring](02-domain-and-scoring.md)).
- The rules on unknowns and [questions before the verdict](02-domain-and-scoring.md#questions-before-the-verdict) apply to every model output. No output can skip a needed question.
- Model-reported confidence is not a probability. It may be stored for analysis, but it never skips a question or changes the flow. Confidence bands would need a published calibration on enough labeled cases, which the POC does not plan.
- Each component sits behind a small interface with a provider adapter and a `fake` adapter, so tests and CI make no paid calls ([architecture](03-architecture.md#entrypoints-and-domain-modules)).
- Every call is logged and capped as described in [cost guardrails](08-operations-and-privacy.md#cost-guardrails). A model failure never blocks manual logging, editing, the day view or the per-block facts.

## Recognizer

The recognizer turns a PWA photo into item hypotheses ([D12](07-decisions.md#decision-log)). It is not used on the chat path, where the chat model reads the photo ([D11](07-decisions.md#decision-log)).

### Recognizer contract

| Part | Definition |
|---|---|
| Interface | `Recognizer.recognize(image, context) -> RecognitionResult`, run by the `recognize` job ([worker and jobs](03-architecture.md#worker-and-jobs)) with the adapter chosen in server configuration |
| Input | The normalized image ([upload controls](03-architecture.md#security)), slot, mode (`consumed` or `before_eating`), an optional user comment, and the equivalence table version that retrieval will match against |
| Output | `schema_version`; `status` (`proposed`, `insufficient_image`, `refused` or `failed`); items with name, preparation and an estimated quantity as a value or interval with its unit; doubts such as possible added oil, a deep container, hidden contents or a partly eaten plate; image quality signals |
| Engine relation | The schema has no fields for equivalence IDs, blocks, targets or verdicts. Items go through [retrieval](#retrieval), and the engine builds the same draft, questions and confirmation as manual and MCP logging. A doubt can add a question. Quantity provenance and the original proposal are kept as defined in [logging inputs](02-domain-and-scoring.md#logging-inputs). Provider documentation lists limits of image understanding, so questions and corrections are evaluated along with recognition ([OpenAI, images and vision](https://developers.openai.com/api/docs/guides/images-vision)) |

### Recognizer failures

| Case | Handling |
|---|---|
| Refusal | `refused` with the provider's reason. Not retried. The draft offers manual logging |
| Invalid structured output | Pydantic checks shape and bounds, then semantic checks cover units, quantity ranges and item count. A failure ends as `failed` with `invalid_output`. Structured outputs constrain shape, not correctness ([OpenAI, Structured Outputs](https://developers.openai.com/api/docs/guides/structured-outputs)) |
| Unusable image | `insufficient_image`, never read as an empty plate. The user retakes the photo or logs manually |
| Provider down or slow | Transient errors follow the [worker limits](03-architecture.md#worker-and-jobs), then `failed`. A transport error never means "no food" |
| Quota or ceiling reached | No call is made ([cost guardrails](08-operations-and-privacy.md#cost-guardrails)) |
| Every case | The photo stays on the draft for a later retry, and manual block logging works |

### Recognizer evaluation

Accuracy is measured on the [private set](#private-set) only, because the repository holds no real photos ([D04](07-decisions.md#decision-log)). The public set covers validation, questions and failures with recorded or fake outputs. Metrics use the block vector the pipeline proposes, at three stages: the initial proposal, after reference answers to the questions, and the confirmed meal.

| Metric | Definition |
|---|---|
| Block MAE per category | Mean of `abs(predicted - reference)` in blocks for each of `PROT`, `CHO`, `VEG_A`, `VEG_B`, `FAT` and `FRUIT`, over cases with a valid reference. Report n and exclusions |
| Bias per category | Mean of `predicted - reference`, to expose systematic excess or deficit that other aggregates hide |
| Joint agreement | Share of meals whose whole vector is within the per-category tolerance, over complete references only |
| `VEG_B` and `CHO` confusion | Confusion matrix over adjudicated items |
| Missed questions | Needed questions not asked over needed questions in the reference, per trigger. Unneeded questions and questions per meal are reported too |
| Correct blocking | Share of cases with an unanswered relevant doubt whose verdict stays pending. False blocks are reported separately |
| Correction time | Time from photo to saved meal, with the number and type of edits |
| Cost and latency | p50 and p95 latency, tokens and cost per attempt and per confirmed meal, retries included |

Proposals: block MAE of at most 0.5 blocks per category, and joint agreement within tolerance of at least 80 %. Tolerances follow the plan's fraction step and are fixed before the first measured run. A miss leads to more questions, more review or less automation, and the report says so. A weak result never allows a verdict without answers.

## Retrieval

Retrieval matches free text, MCP items and recognizer items to the plan's equivalences with hybrid search ([D17](07-decisions.md#decision-log)). It backs `search_equivalences` and the matching inside `propose_meal` ([MCP tools](04-mcp.md#tools)).

### Retrieval contract

| Part | Definition |
|---|---|
| Interface | `EquivalenceSearch.search(query, table_version, block=None, k=5) -> SearchResult` |
| Input | Item text, the account's active equivalence table version and an optional block filter |
| Output | Ranked candidates with equivalence ID, version, name, unit, block vector, each retriever's rank and the fused score. Flags `no_match` when no candidate passes the threshold and `degraded` when only full text ran |
| Method | PostgreSQL full text over names and aliases plus pgvector similarity over their embeddings, fused by rank. The fusion method, threshold and embedding model are chosen at M4 |
| Engine relation | Retrieval ranks and never defines blocks: the vector comes from the equivalence table, and the engine rejects IDs outside the active table. When top candidates carry different vectors, such as a B vegetable and a `CHO` food, the draft asks the user or agent to choose. With `no_match`, the user picks from the table, adds an equivalence in the PWA or logs blocks manually. Agents cannot add equivalences ([D09](07-decisions.md#decision-log)) |
| Failures | An embedding provider outage, or an equivalence whose `embed` job has not finished, leaves full text alone and flags `degraded`. Full text needs no model. With table browsing and manual blocks, it is the path that always works |

### Retrieval evaluation

| Item | Definition |
|---|---|
| Synthetic set | Queries against the synthetic plan in `evals/`, each with its gold equivalence ID or a no-match label. It covers Argentine names and synonyms, raw and cooked forms, composites, B vegetable and `CHO` pairs, agent-style and recognizer-style text, and queries with no equivalent |
| Private set | Real query texts against the real plan, reported as aggregates |
| Recall@k | Share of in-table queries whose gold equivalence is in the top k, for k of 1, 3 and 5 |
| MRR | Mean of `1 / rank` of the gold equivalence, counting 0 when it is absent |
| Abstention | Share of no-equivalent queries that return `no_match` |
| Baselines | Full text alone and vector alone, on the same queries, plus latency for each |

Proposals: Recall@3 of at least 0.9 and MRR of at least 0.8 on in-table synthetic queries, with hybrid no worse than full text alone on either. If hybrid does not beat full text, the report says so.

## Judge

The judge produces the AI verdict defined in [domain and scoring](02-domain-and-scoring.md#ai-verdict), which also holds its input, output and scale ([D13](07-decisions.md#decision-log)).

### Judge contract and prompt

- Interface: `VerdictJudge.judge(facts) -> JudgeResult`, run by the `verdict` job after confirmation ([worker and jobs](03-architecture.md#worker-and-jobs)).
- The structured output adds `cited_blocks`: each block the explanation mentions, with the direction it claims (`below`, `within` or `above`). A claim that contradicts the engine facts makes the output invalid.
- The prompt is a versioned file in the repository with no personal data. It tells the model to use only the given facts, cite blocks from them, return the schema and write a short es-AR explanation within the limits in [AI verdict](02-domain-and-scoring.md#ai-verdict). Few-shot examples, if any, come from the synthetic set outside the test split. Calls use the most deterministic settings the model accepts.
- The engine owns the gate. It calls the judge only for a confirmed meal whose required blocks are known and whose blocking questions are resolved, and otherwise sets `pending` ([D10](07-decisions.md#decision-log)). The judge never produces blocks or reference labels.
- The [evaluation baseline](02-domain-and-scoring.md#evaluation-baseline) runs only in evaluation, next to the judge.

### Judge failures

A refusal, invalid output, a provider outage or a reached quota leaves the verdict job `failed` with its error class, which the meal shows apart from `pending`. Transient errors follow the [worker limits](03-architecture.md#worker-and-jobs), and the user can request the verdict again later. The per-block facts are the manual path: logging, editing and the day view never wait for a verdict.

### Judge evaluation

| Metric | Definition |
|---|---|
| Sets | Synthetic fact cases in `evals/` built from the synthetic plan and adherence fixtures (within target, deficit, excess, `[0, 0]` targets, unprescribed blocks, required unknowns), private confirmed meals, and new meals labeled during [M6](06-roadmap.md#m6-validation-and-case-study) |
| Agreement | Cohen's kappa and raw agreement with the author's labels, with the confusion matrix, n and a bootstrap interval |
| Baseline comparison | The baseline value mapped to the verdict scale with cut points fixed before looking at the test split, scored with the same metrics. Report the difference between judge and baseline with its interval |
| Consistency | Each case rerun 5 times with production settings. Share of cases with the same verdict in every run |
| Fact consistency | Share of outputs whose `cited_blocks` match the engine facts |
| Gate check | Verdicts emitted for cases with a required unknown block or an open blocking question. Must be 0 |
| Cost and latency | Tokens, cost, and p50 and p95 latency per call |

Proposals: kappa of at least 0.6 and not below the baseline, the same verdict across reruns in at least 90 % of cases, and fact consistency of 100 %. The gate check is a requirement, not a proposal.

The author writes both the prompt and the labels, so the test split stays out of prompt work and each meal is labeled before its verdict is seen. Agreement shows fit to one person's judgment, not clinical validity.

## Datasets

### Public synthetic set

`evals/` holds the evaluation sets, harness and reports ([repository layout](03-architecture.md#repository-layout)), next to the synthetic plan and fixtures ported at [M0](06-roadmap.md#m0-repository-foundations). It contains retrieval queries, judge fact cases with labels, and recognizer cases made of recorded or fake structured outputs, with no photos. Each file is versioned and listed in a manifest with hashes, so reports are reproducible from the repository ([M4](06-roadmap.md#m4-ai-layer)).

### Private set

- It comes from the author's own use with the real plan: photos, reference labels, recognizer proposals, confirmed meals and verdicts.
- It is never committed and stays in deployed storage or in the ignored `data/private/` directory. Cases enter it only while the evaluation-use [consent](08-operations-and-privacy.md#consent) is on.
- Results are published only as aggregates with n and intervals. No photo, meal record or per-case output is published.
- Cases cover breakfasts and snacks, lunches and dinners, known portions, added oil, deep containers, B vegetables versus `CHO`, composite Argentine dishes such as milanesa, tarta or empanada, before and after eating, leftovers and out-of-domain images.

### Labeling protocol

1. The author labels reference blocks by hand from the plan's equivalence table, with portion or recipe evidence when it exists. Grams help apply an equivalence. Blocks are never derived from calories or a fixed macro ratio, and a composite needs a concrete equivalence or recipe.
2. A confirmed absence is 0. An unknown stays unknown with a reason and is excluded from metrics with that reason.
3. Each label records its quality: `measured_equivalence`, `recipe_verified`, `reviewed_estimate` or `unverified_correction`. Metrics are reported per quality level.
4. Each case records its group, session, image hash, date, plan version, slot, variant, equivalence IDs, reference blocks, needed questions with known answers, and the observed proposal, answers, corrections, time, configuration and cost.
5. A second reviewer is optional. When one is available, they review at least 20 % of cases or 10 cases, whichever is larger, and disagreements are adjudicated before the test split is closed. Otherwise the report states that one annotator wrote the labels.
6. Splits are by meal or session. Several angles, a burst, crops or a repeated preparation of one meal form one group and never count as independent cases. Duplicates are found by hash or image similarity.
7. Corrections are not measured ground truth. An edit in daily use is an operational record. It enters the set only after curation checks the equivalence and portion, resolves contradictions and links back to the original revisions.

### Sizes and limits

The working numbers carried over from v0.2 are 30 to 50 meals or sessions, growing to 100 to 200 where errors show thin coverage. These sizes find failures and compare configurations. They do not establish population accuracy or justify estimating blocks or macros from photos. Eighteen correct out of 20 does not show 90 % accuracy. All cases come from one person, one plan and one phone, so results describe that setup only.

## Evaluation protocol

- Splits are fixed before tuning prompts, features or thresholds, with 25 to 30 % of groups held out as the test split and its small n stated. A test split used repeatedly to pick prompts becomes a regression set, and final comparisons use fresh cases. See [scikit-learn, common pitfalls](https://scikit-learn.org/stable/common_pitfalls.html) and [GroupKFold](https://scikit-learn.org/stable/modules/generated/sklearn.model_selection.GroupKFold.html).
- Manual logging, the chosen configuration and at least one challenger run on the same cases with the same image, context and table versions. Giving one configuration answers another had to ask for is a separate, recorded condition. A perfect manual correction does not show visual accuracy, and only comparable tasks are compared.
- Reports give counts as k/n, 95 % Wilson intervals for case-level rates and group bootstrap intervals for MAE, kappa and paired differences, with exclusion reasons. Each category is reported, not hidden behind a global mean. With wide intervals, questions and review stay and the set grows.
- Nutrient error is secondary and measured only against measured or recipe-verified references ([secondary nutrients](02-domain-and-scoring.md#secondary-nutrients)).

## Experiment tracking

The tool is chosen at M4: local MLflow or a versioned results file in `evals/`. Each run records the task, commit, manifest and split hash, plan, equivalence and engine versions, provider, model ID, prompt and schema versions, question rules version, parameters, seed, metrics with n and intervals, tokens, cost and errors. Private runs keep their artifacts private and publish aggregates only. If MLflow is chosen, the references are [MLflow Tracking](https://mlflow.org/docs/latest/ml/tracking/) and [GenAI evaluation](https://mlflow.org/docs/latest/genai/eval-monitor/).

CI runs the synthetic set with fake adapters. Paid runs use the separate evaluation key in [cost guardrails](08-operations-and-privacy.md#cost-guardrails) and happen on demand when a model, prompt, schema, embedding model, equivalence table or question rule changes. Production pins model IDs and prompt versions, preferring dated model versions over moving aliases where the provider offers them. Changing either requires a new run on both sets.

## Model and provider selection

Each component is configured with provider, model ID, prompt and schema version and parameters, never from user input. The choice follows measured quality, cost and latency on the same cases ([O3](07-decisions.md#open-questions)), through the provider SDK unless a framework removes real work ([O4](07-decisions.md#open-questions)). Before any paid call, the adapter checks account access and the parameters each model accepts, since they differ between models. Published per-token prices leave out images, reasoning tokens, region and retries, so rates are recorded with their date and reconciled with real usage.

Candidates checked on 2026-10-04 and not rechecked since. Models from other providers join the comparison once their capabilities and access are checked.

| Model | Published capabilities on 2026-10-04 | List price on 2026-10-04, USD per million text tokens | Status |
|---|---|---|---|
| [`gpt-6-luna`](https://developers.openai.com/api/docs/models/gpt-6-luna) | Image input, Responses API, Structured Outputs. No fine-tuning | 0.10 input, 0.50 output | Low-cost candidate. Account access not verified |
| [`gpt-6.1-sol`](https://developers.openai.com/api/docs/models/gpt-6.1-sol) | Image input, Responses API, Structured Outputs. No fine-tuning | 2.00 input, 10.00 output | Challenger. Account access not verified |

## Provider privacy

- The recognizer receives a normalized image with metadata stripped and minimal context. The judge receives the meal facts. Embedding calls receive equivalence names and query text. None receives identity, contact details, body data or the full plan ([data flows](08-operations-and-privacy.md#data-flows), [retention](08-operations-and-privacy.md#retention)).
- OpenAI documented on 2026-10-04 that API data is not used for training by default and that abuse monitoring logs may keep content for up to 30 days, with policy exceptions. `store=false` is set where it applies, but it is not Zero Data Retention and does not delete every copy at once ([OpenAI, data controls](https://developers.openai.com/api/docs/guides/your-data)).

## Training and public datasets

Model training and fine-tuning are deferred ([Later](06-roadmap.md#later)). As context for that work only: [Food-101](https://data.vision.ee.ethz.ch/cvl/datasets_extra/food-101/) has 101 dish classes and no block labels, and its original license must be checked; [Nutrition5k](https://github.com/google-research-datasets/Nutrition5k) has dish masses and nutrients from California cafeterias under a dataset license listed as CC BY 4.0 on 2026-10-04, with no prescribed equivalences.
