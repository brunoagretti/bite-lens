# Step 01: block engine and English fixtures

Milestones M0 and M1. The deterministic engine from [domain and scoring](../02-domain-and-scoring.md#per-block-difference), the verdict's pending reasons and the evaluation baseline, plus the synthetic fixtures ported to English.

Code: `backend/src/bitelens/engine/`, `backend/src/bitelens/verdict/pending.py`, `backend/src/bitelens/verdict/baseline.py`. Tests: `backend/tests/engine/`. Fixtures: `contracts/examples/adherence-cases.json` and `contracts/examples/synthetic-plan.json`.

## S01-01: unknown is `None`, never zero

- **Choice:** a block amount is `Decimal | None`. `None` means unknown, and every operation propagates it: a sum with an unknown part is unknown, and an unknown prescribed block has state `unknown` with no deficit or excess.
- **Alternatives:** a sentinel value, or a separate "known" flag.
- **Why:** `None` makes the type checker force every caller to handle the unknown case, which is the domain's central rule.
- **Learn more:** [mypy: optional types](https://mypy.readthedocs.io/en/stable/kinds_of_types.html#optional-types-and-the-none-type).

## S01-02: exact decimals, floats rejected

- **Choice:** amounts are `decimal.Decimal`, parsed from text or integers. Passing a `float` raises `TypeError`, as do `NaN` and infinities. Fixtures are loaded with `parse_float=Decimal`.
- **Alternatives:** floats with a tolerance in comparisons.
- **Why:** `0.1 + 0.2 != 0.3` in binary floating point, and the baseline's half-up rounding of 62.5 to 63 depends on exact values. A float has already lost precision by the time it arrives, so it cannot be converted safely.
- **Learn more:** [Python decimal module](https://docs.python.org/3/library/decimal.html), [floating point arithmetic](https://docs.python.org/3/tutorial/floatingpoint.html).

## S01-03: a missing block in a vector is zero

- **Choice:** `normalize_vector` fills blocks absent from the input with zero. Unknown must be sent explicitly as `null`.
- **Alternatives:** treat a missing block as unknown.
- **Why:** an equivalence vector is mostly zeros ("1 PROT and zeros elsewhere"), so requiring every block would add noise. Unknown is a deliberate statement and should be explicit.

## S01-04: `VEG_C` normalized at the input boundary

- **Choice:** `parse_block` maps `VEG_C` to `CHO`, and `normalize_vector` adds it into `CHO` once. The `Block` enum has no `VEG_C`.
- **Why:** if the canonical type cannot hold `VEG_C`, nothing downstream can count it twice ([domain](../02-domain-and-scoring.md#the-veg_c-alias)).

## S01-05: one scaling formula, quantized per item

- **Choice:** `scale_vector` computes `vector * consumed / reference` and quantizes each block to 0.01 with `ROUND_HALF_UP`. Linear and discrete entries share the formula. They differ in the unit the quantity is expressed in, which step 02 enforces when it reads an equivalence.
- **Alternatives:** keep full precision and round only for display.
- **Why:** the domain doc proposes storing the quantized value per item, so a stored meal reproduces exactly. Only division can create non-terminating decimals, and this is the only place that divides.

## S01-06: pending reasons in a fixed order

- **Choice:** `pending_reasons` returns every applicable reason in the order `preview`, `unconfirmed`, `no_targets`, `missing_blocks`, `unresolved_questions`. An empty tuple means the judge may run.
- **Alternatives:** a single reason.
- **Why:** the v0.2 contract allowed one reason, and M0 asked for several ([D22](../07-decisions.md#decision-log)). Unknown oil gives both `missing_blocks` and `unresolved_questions`. A stable order keeps API responses and tests deterministic.

## S01-07: the baseline lives in `verdict`, not in `engine`

- **Choice:** `baseline_score` is in `bitelens.verdict.baseline` and returns an integer from 0 to 100, or `None` when a prescribed block is unknown or nothing is prescribed.
- **Why:** the baseline is an evaluation reference for the judge ([D13](../07-decisions.md#decision-log)), not part of the facts. Keeping it out of the engine prevents it from leaking into user-facing results.

## S01-08: fixture format in English

- **Choice:** block codes `PROT`, `CHO`, `VEG_A`, `VEG_B`, `FAT`, `FRUIT`; targets as `{min, max, weight}`; English case IDs; and new fields `mode`, `open_blocking_questions` and `expected_pending_reasons` next to `expected_baseline`.
- **Why:** the cases now check the pending reasons as well as the score. `min` and `max` are shorter than `minimum` and `maximum` and read the same in Python and TypeScript.

## S01-09: weekdays by name

- **Choice:** `training_weekdays: ["monday", "wednesday", "friday"]` in the synthetic plan.
- **Alternatives:** numbers, as in v0.2 (`[0, 2, 4]`).
- **Why:** numbering differs between conventions: Python's `weekday()` uses Monday 0, JavaScript's `getDay()` uses Sunday 0, and ISO 8601 uses Monday 1. Names remove the ambiguity, and the v0.2 values were read with Monday as 0.
- **Learn more:** [ISO 8601 week dates](https://en.wikipedia.org/wiki/ISO_week_date).

## Left for later steps

- The Spanish v0.2 fixtures, the v0.2 OpenAPI file and `scripts/validate_spec.py` stay until step 02 generates the new contract and removes them.
- Daily aggregation ("remaining today") is computed in step 02, on top of `compare`.
