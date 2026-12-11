# Step 03: meals API

Milestone M1. Meal drafts, the question policy, answers and manual block resolution, confirmation, skips, edits as revisions, deletion, simulations, day status and explicit re-evaluation after a variant change. The [generated contract](../../contracts/openapi.json) lists the routes.

Code: `backend/src/bitelens/meals/`, `backend/src/bitelens/questions/policy.py`, `backend/src/bitelens/summaries/day.py`, `backend/src/bitelens/verdict/requests.py`, `backend/src/bitelens/equivalences/reference.py`, `backend/src/bitelens/api/routes/meals.py` and `days.py`. Migration `0003`. Tests: `backend/tests/meals/`, `test_meals_api.py`, `test_days_api.py`. Fixture: `contracts/examples/variant-re-evaluation.json`.

## S03-01: entrypoint-agnostic use cases with an explicit origin

- **Choice:** every use case in `bitelens.meals.service` takes the account, a Pydantic command and an `origin` string (`pwa` or `mcp:<client>`) and owns one transaction, following S02-01. Routes only resolve the session, CSRF, the `Idempotency-Key` header and the audit route. The rules live in pure modules: `questions.policy` (triggers), `meals.evaluation` (items, answers, totals, per-block difference, pending reasons) and `summaries.day.daily_blocks` (day sums). Views are built in `meals.views`.
- **Alternatives:** one module per resource with the rules inside the service, or routes calling the engine directly.
- **Why:** the MCP step maps `propose_meal`, `answer_meal_questions`, `confirm_meal`, `simulate_meal` and `skip_meal` onto `create_draft`, `answer_questions`, `confirm_draft`, `simulate` and `skip_meal` with a different origin and no HTTP. Pure rules are testable without a database, and the same evaluation runs for drafts, simulations, confirmations and re-evaluations, so the channels cannot drift.
- **Learn more:** [FastAPI dependencies](https://fastapi.tiangolo.com/tutorial/dependencies/), [SQLAlchemy transactions](https://docs.sqlalchemy.org/en/20/orm/session_transaction.html).

## S03-02: drafts as a JSON state, revisions as normalized rows

- **Choice:** a draft stores its inputs as one JSONB `state`: original items, matched text candidates, answers by question key, manual blocks, manual resolutions and question IDs. Every read evaluates the state again. A confirmation writes normalized, immutable rows: `meal_revisions`, `meal_items`, `questions`, `answers`, `block_results` and `verdicts`, plus a copy of the draft state on the revision for later edits and re-evaluation.
- **Alternatives:** normalized draft tables, or JSON for confirmed revisions too.
- **Why:** drafts are short-lived and change shape with each answer, so a document is simpler than keeping child rows in sync. Confirmed facts need numeric columns, composite foreign keys to equivalence versions and per-block queries for the day view and later patterns. Equivalence versions are immutable, so evaluating a stored state again gives the same result.
- **Learn more:** [PostgreSQL JSON types](https://www.postgresql.org/docs/18/datatype-json.html), [PostgreSQL numeric](https://www.postgresql.org/docs/18/datatype-numeric.html).

## S03-03: three item kinds and strict unit rules

- **Choice:** items are a discriminated union on `kind`: `blocks` (counts with fractions, zero, explicit `null` for unknown, `VEG_C` folded once), `equivalence` (version ID plus quantity and unit) and `text` (free text with an optional separate quantity). An equivalence takes a quantity in its own reference unit, and a discrete entry reads it as a count of its unit. A linear household entry also takes grams through its declared mass. Any other unit raises `PORTION_UNKNOWN` instead of converting. Scaling uses `scale_vector`, quantized to 0.01 per item (S01-05).
- **Alternatives:** a single item shape with optional fields, or converting between units with densities.
- **Why:** the union validates each kind's required fields and generates a clear contract. The domain forbids extrapolating a discrete size and inventing conversions, so a mismatched unit is a question, not a number.
- **Learn more:** [Pydantic discriminated unions](https://docs.pydantic.dev/latest/concepts/unions/#discriminated-unions).

## S03-04: visible question rules

- **Choice:** rules run per item and per meal, in a fixed order, and each names the blocks it leaves unknown:
  - Text: a dish flagged `composite` without a composite candidate gives `HIDDEN_INGREDIENTS`; no candidate gives `EQUIVALENCE_MISSING`; candidates with different vectors and one name give `PREPARATION_UNKNOWN`, with different names `CLASSIFICATION_AMBIGUOUS`; candidates that agree count as one. A single candidate without a quantity gives `PORTION_UNKNOWN`.
  - Quantity: a unit that matches no reference gives `PORTION_UNKNOWN`. A `deep` container with a non-measured quantity gives `DEPTH_UNKNOWN`. `leftovers: true` gives `CONSUMED_AMOUNT`.
  - Meal: `OIL_UNKNOWN` when the slot prescribes `FAT`, the meal has foods from equivalences or text, and nothing declares added oil (`added_oil: "none"`, an item with role `added_oil`, or a recipe with an ingredient marked `added`). Block counts already state `FAT`.
  - Affected blocks are those the item can change: positive or unknown in the vector, all blocks for unmatched text. A question is blocking when an affected block is prescribed in the slot. Keys are `CODE:position`, or `OIL_UNKNOWN` for the meal.
- **Alternatives:** a scored policy, or asking about oil on every meal.
- **Why:** deterministic rules can be read and tested one by one, and the domain requires that a provider score never skips a needed question. Tying oil to a prescribed `FAT` target keeps the typical case at one or two questions.
- **Learn more:** [domain triggers](../02-domain-and-scoring.md#triggers).

## S03-05: answers replace items and never fill unknowns

- **Choice:** an answer has a state (`answered`, `unknown`, `skipped`), optional text and, when answered, an optional item or consumed fraction. Identity questions need an item (an equivalence with quantity, or block counts), which replaces the item; the replacement goes through the rules again, so earlier questions stay in the list with `resolution: answer` (or `verified_recipe` when the chosen equivalence is a recipe). `DEPTH_UNKNOWN` answered without an item confirms the estimate. `OIL_UNKNOWN` answered without an item means no added oil, with an item it adds that oil. `CONSUMED_AMOUNT` takes a fraction from 0 to 1. `unknown` and `skipped` keep the affected blocks `null`. Answers that the rules cannot accept return 422 with the question key.
- **Alternatives:** answers as free-form patches to the draft, or an "unknown means zero" default for oil.
- **Why:** the domain keeps unknown as unknown and links every answer to the original proposal. Re-running the rules on a replacement catches a choice that still does not fit, such as a wrong unit.

## S03-06: manual block resolution

- **Choice:** `manual_blocks` set known totals for the given blocks, overriding the computed values. A question joins `resolve_question_ids` only if it is answered `unknown` and the manual blocks cover all its affected blocks. It keeps `answer_state: unknown` and its text and gains `{kind: manual_blocks, covered_blocks, meal_revision, actor_id}`, where `meal_revision` is the revision being written. Manual blocks without a resolution leave the question open. `data_source` on the revision becomes `manual_blocks`.
- **Alternatives:** manual values as an extra item added to the total, or resolving any open question.
- **Why:** the worked example enters `FAT` 1 as the block's value, which is a total. Restricting resolution to `unknown` answers follows the domain text and keeps a skipped question open. The worked example gives baseline 63 in both the pure and the API tests.

## S03-07: lexical matching for free text

- **Choice:** at draft creation, each text item runs the step 02 Spanish full-text search and stores up to three candidate version IDs. Quantities travel in `quantity`, not in the text. Unmatched text is unknown in every block.
- **Alternatives:** keep five or more candidates, or parse quantities out of text.
- **Why:** `plainto_tsquery` requires every word, so numbers in the text would prevent matches. Three candidates are enough to detect ambiguity without asking about weak matches. Storing the candidates keeps evaluation reproducible when the catalog changes. Hybrid ranking replaces the search later (D17).
- **Learn more:** [PostgreSQL text search controls](https://www.postgresql.org/docs/18/textsearch-controls.html).

## S03-08: composites count once

- **Choice:** an item references one equivalence version. A recipe contributes the vector computed from its pinned ingredients (S02-12) and is stored as one item, never expanded into ingredient items. Oil included in a recipe stays inside its vector, and the meal still asks about oil added at serving unless the recipe has an ingredient marked `added`.
- **Alternatives:** expand recipes into ingredient rows.
- **Why:** one reference per item makes counting both a direct equivalence and its ingredients impossible by construction. The test checks the total and the single stored item.

## S03-09: one active meal per slot, edits as revisions

- **Choice:** a partial unique index allows one confirmed or skipped meal per account, date and slot. A second confirmation for the slot returns 409. Edits start from `POST /meals/{id}/edits` with `base_revision`; without items they copy the base revision's state, answers and manual blocks, so answered questions are not asked again. Confirming an edit checks the base again and returns 409 when stale. Deletion sets `status: deleted`, keeps every revision and frees the slot.
- **Alternatives:** several meals per slot summed in the day view, or last write wins.
- **Why:** slot targets apply to one meal, and a single record per slot keeps the day view and coverage unambiguous. Several partial meals per slot can be added later if real use needs them.
- **Learn more:** [PostgreSQL partial indexes](https://www.postgresql.org/docs/18/indexes-partial.html).

## S03-10: idempotency keys for confirm and skip

- **Choice:** confirm and skip require an `Idempotency-Key` header of up to 200 printable ASCII characters. The `idempotency_keys` table stores the account, key, operation, a SHA-256 hash of the operation with its target (draft ID, or date and slot) and the response. A repeat with the same request returns the stored response; the same key for another operation or target returns 409. The check runs after taking the account lock, so concurrent repeats serialize. Skipping an already skipped slot with a new key returns the existing meal.
- **Alternatives:** a key in the body, or idempotency through natural keys only.
- **Why:** the header follows the IETF draft and keeps bodies identical between REST and the MCP tool argument. Storing the response returns exactly what the first call saw, even after later edits.
- **Learn more:** [IETF Idempotency-Key header draft](https://datatracker.ietf.org/doc/draft-ietf-httpapi-idempotency-key-header/), [PostgreSQL row locks](https://www.postgresql.org/docs/18/explicit-locking.html#LOCKING-ROWS).

## S03-11: confirmation recomputes on the server

- **Choice:** confirmation locks the account (S02-08), evaluates the stored draft state again with the day's variant and current plan version, and writes everything in one transaction. Drafts expire after 24 hours, checked when used. A `before_eating` draft is a labeled preview and cannot be confirmed. Records for a date after the local today return 422.
- **Alternatives:** trust the evaluation shown when the draft was answered, or purge expired drafts on a schedule now.
- **Why:** the server never trusts computed values from a client (architecture), and the variant can change between drafting and confirming. Lazy expiry needs no worker; purging is left to the worker step.

## S03-12: verdict state with a worker hook

- **Choice:** each confirmed revision gets a `verdicts` row. With pending reasons it is `pending` with them; otherwise it is `computing` and `verdict.requests.request_verdict` is called in the same transaction. The function is a documented no-op.
- **Alternatives:** leave verdicts out until the worker exists, or mark them `failed`.
- **Why:** `computing` is the documented state while the judge job is queued. The hook is the single place where the worker step inserts the job in the confirming transaction (D23).

## S03-13: day snapshot and explicit re-evaluation

- **Choice:** the first confirmation or skip of a date writes a `day_snapshots` row with the variant and plan version. Drafts, simulations and the day view use the snapshot when it exists, otherwise the calendar and override. `PUT /days/{date}/variant` now runs the hook on every write (changing S02-10): when the snapshot differs from the new variant and the day has confirmed meals, the request needs `re_evaluate: true`, or it returns 409. With it, the snapshot changes and each confirmed meal gains a `re_evaluation` revision computed under the new variant with the same plan version, items and answers. `GET /days/{date}/re-evaluation?variant=` previews the facts without saving.
- **Alternatives:** freeze days by writing a day override, or call the hook only when the calendar-resolved variant changes.
- **Why:** after a calendar edit the resolved variant of a past date can differ from the variant its records used, so only the snapshot tells whether meals need re-evaluation. A separate table keeps `overridden` meaning a user choice. FR-04 asks to show the differences before re-evaluating.

## S03-14: day status sums per slot

- **Choice:** confirmed slots contribute their stored facts. Required slots without a meal add their targets as `pending_min` and `pending_max`, never as zero intake. Skipped and not applicable slots count only for coverage. Deficit and excess are summed per slot. `complete` is false when a logged slot leaves a prescribed block unknown. `remaining_min` is the known deficit plus the pending minimum. Blocks prescribed nowhere report `null` and an `unprescribed_contribution`. Coverage counts required slots plus logged optional slots.
- **Alternatives:** count a skip as zero intake in the deficit, or net excess against deficit.
- **Why:** the MCP design says a skip counts toward coverage, not adherence, and the domain forbids compensation between slots or blocks.

## S03-15: wiring the plan effective-date rule

- **Choice:** the plan routes pass `meals.service.has_records`, which looks for a confirmed or skipped meal on the local date. The plans module still does not import meals.
- **Why:** keeps the dependency direction from S02-08 and lets the MCP entrypoint wire the same function.

## S03-16: same as yesterday copies items only

- **Choice:** `POST /meal-drafts/same-as-yesterday` copies the effective items of the source date's confirmed meal (default the previous day, or `source_date`) into a draft with evidence `copied`, evaluated under the target date's plan version and variant. Answers, added oil, consumed fractions, manual blocks and verdicts are not copied. An equivalence that is no longer current keeps its pinned version and shows `current: false`. Without a source meal it returns 404.
- **Alternatives:** a new question code for outdated equivalences.
- **Why:** the domain asks the user to confirm portions, oil and amount eaten again. The trigger list has no code for an outdated equivalence, so a flag avoids changing the domain contract.

## S03-17: generic error codes with fields

- **Choice:** meal errors reuse the envelope codes from step 02 and name the reason in `fields`, for example `draft: expired`, `slot: taken`, `slot: not_in_plan`, `re_evaluate: required` and `idempotency_key: reused`.
- **Alternatives:** new error codes such as `draft_expired`.
- **Why:** the status code set stays small for the PWA client, and the MCP layer can map the fields to the tool error codes in its design.

## S03-18: simulations

- **Choice:** `POST /simulations` evaluates items in `before_eating` mode against the slot target and returns a result labeled `preview`, with `preview` first in its pending reasons. It writes no rows and no audit entry, and still requires CSRF like every POST.
- **Why:** FR-08 says a simulation changes neither the plan nor the diary. The test compares the day view before and after and counts meal, draft and revision rows.

## S03-19: insert order without ORM relationships

- **Choice:** models keep plain columns and composite foreign keys, as in step 02. Writing a revision flushes the question rows before adding answer rows.
- **Why:** without relationships, the unit of work does not order inserts across tables, and the composite foreign key from answers to questions failed on the first run.
- **Learn more:** [SQLAlchemy flushing](https://docs.sqlalchemy.org/en/20/orm/session_basics.html#flushing).

## Left for later steps

- MCP tools over these services (step 07) and the judge job, attempts and stale results (step 09). Deleting a meal does not cancel jobs yet because none exist.
- Purging expired drafts and old idempotency keys.
- Closing a before-eating draft into a consumed record with `CONSUMED_AMOUNT`, photo evidence and `OUT_OF_DOMAIN`.
- The at most two adjustments a simulation proposes (FR-08) and next-meal suggestions (M5).
- Several meals per slot, a meal list endpoint, a draft list endpoint and question prompt text for clients.
- Nutrients for logged items and saving a meal as a recipe.
- Concurrency tests with separate connections for idempotency and stale revisions; the current tests share one connection.
