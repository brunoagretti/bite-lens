# Step 08: weekly summary and next-meal suggestions

Milestone M5, deterministic part. The weekly summary with coverage, per-block tendencies, patterns and verdict states, and next-meal suggestions built from the user's own equivalences, over the API (`GET /api/v1/weeks/{start_date}`, `GET /api/v1/next-meal-suggestions`) and the MCP tools `get_week_summary` and `suggest_next_meal`. It implements the sections [Remaining today and next meal](../02-domain-and-scoring.md#remaining-today-and-next-meal) and [Coverage and patterns](../02-domain-and-scoring.md#coverage-and-patterns). Weekly menu planning from the chat needs no new tool: the agent composes and `simulate_meal` checks.

Code: `backend/src/bitelens/summaries/` (`week.py`, `suggestions.py`, `schemas.py`, and `day.py` split into a transaction-free builder), `equivalences.service.current_catalog`, `api/routes/weeks.py` and `suggestions.py`, `mcp/tools.py`, `mcp/text.py`, `mcp/prompts.py`. Tests: `test_weeks_api.py`, `test_suggestions_api.py`, `tests/mcp/test_summaries.py`. Fixture: `contracts/examples/synthetic-week.json`. No migration.

## S08-01: the week is seven day statuses

- **Choice:** `summaries.day.build_day_status` is the day view without its own transaction, and `day_status` wraps it. `week_summary` builds the seven days inside one transaction and passes them to the pure `summarize_week`, which only counts and sums what the day views contain.
- **Alternatives:** SQL aggregation over `block_results` and `meals`, or seven separate `day_status` calls.
- **Why:** every number in the week is then a number the day view shows, so "day and week numbers match between the PWA and MCP" holds by construction, including the snapshot variant, the current revision and the rule that skips and unlogged slots add no intake. A pure function can be tested with any `today`. The cost is about five queries per day, 35 per week, which is fine at one account's scale. PostgreSQL's default `READ COMMITTED` gives each statement its own snapshot, so a meal confirmed during the read can appear in a later day only; `REPEATABLE READ` would close that gap if it ever matters.
- **Learn more:** [PostgreSQL transaction isolation](https://www.postgresql.org/docs/18/transaction-iso.html).

## S08-02: a week is named by its Monday

- **Choice:** `start_date` must be a Monday; any other date returns 422 with `start_date: not_monday`, and the MCP tool maps it to `invalid_arguments`. The MCP argument is optional and defaults to the Monday of the account's local today. The week runs Monday to Sunday as local dates, and "today" comes from the profile time zone, which the view reports.
- **Alternatives:** accept any date and move it to its Monday, or a rolling seven days ending today.
- **Why:** the domain fixes weeks as Monday to Sunday in local time. Silently moving a date would return a different week than the one asked for and make the URL ambiguous as a cache key. Agents rarely know the current Monday, so the tool fills it in.
- **Learn more:** [ISO week date](https://en.wikipedia.org/wiki/ISO_week_date).

## S08-03: counts and sums, never averages

- **Choice:** each day keeps its own numerator and denominator and a state: `complete`, `partial`, `without_information`, `future` or `no_plan`. Week coverage adds the numerators and denominators of the days up to and including today and names the last counted day (`through`). Today is counted and marked `in_progress`; later days are `future` and add nothing. The view also counts complete, partial and empty days, confirmed, skipped and unlogged slots, and evaluable meals.
- **Alternatives:** a weekly percentage or a mean per day, or excluding today until it ends.
- **Why:** the domain forbids averaging a partial day as a full one and requires every percentage to show its denominator. Showing counts leaves the arithmetic visible. Excluding today would drop meals already logged; counting only its logged slots would inflate coverage, so today counts in full and is labeled. Future slots are not missing yet.

## S08-04: tendencies come from confirmed meals only

- **Choice:** per block, and per slot within it, the week counts confirmed meals that prescribe the block as `below`, `within`, `above` or `unknown`, and sums their deficits and excesses separately. Evaluable means the block is prescribed and its amount known. Blocks prescribed nowhere report `null` deficit and excess and the amount logged apart. Skipped meals and slots without a record add nothing.
- **Alternatives:** count a skip as zero intake, add the targets of unlogged slots as deficit, or net excess against deficit.
- **Why:** an unlogged meal is never zero or off plan, a skip counts toward coverage and not adherence (S03-14), and blocks never compensate each other. Unknown amounts are counted apart so they neither shrink nor inflate a deficit.

## S08-05: the pattern rule

- **Choice:** a pattern is a block and slot where at least three meals in the week are evaluable for that block and at least two of them fall on the same side (`below` or `above`). It reports the count, the denominator (evaluable meals), the meals left out because the block was unknown, the dates, the summed deficit or excess and a statement such as "FAT below target in 3 of 4 evaluable lunch meals". Each meal is compared with its own target, so training and rest days mix correctly. The thresholds are constants and appear in the view as `pattern_rule`.
- **Alternatives:** a rolling four-week window, evaluable meaning every prescribed block known, or a pattern for the share of meals within the interval.
- **Why:** the domain sets three evaluable meals and two similar occurrences as the starting threshold, reviewed during own use. Evaluability per block keeps a meal with unknown oil from hiding a recurring `CHO` excess in the same meal. One week is the unit the review prompt and the PWA ask for; a longer window needs its own view. The statement names a fact and a count and no cause.

## S08-06: evaluable meals and verdict states

- **Choice:** a confirmed meal is evaluable when it has prescribed blocks and none of them is unknown. The verdict distribution counts every verdict state over the confirmed meals' current revisions, with zeros included. Pending questions are the day views' pending questions with their date.
- **Why:** coverage is not evaluability, and the domain wants both. A meal with unknown blocks can be confirmed with a pending verdict, and the week should say how many meals the judge could not assess yet.

## S08-07: candidates are known equivalences only

- **Choice:** the pool is every current, unarchived equivalence of the account, including direct composites and saved recipes, minus the excluded ones. An entry qualifies only when every block of its vector is known and every positive block is prescribed in the slot with a maximum above zero.
- **Alternatives:** allow entries that add blocks the slot does not prescribe, or search by text with the lexical or future hybrid retrieval.
- **Why:** suggestions may only come from the user's table, an ingredient of unknown composition is never presented as compatible, and a suggestion should not add blocks the plan does not ask for in that slot, which would be prescribing. A `[0, 0]` target leaves no room, so entries carrying that block are out.

## S08-08: no allergy filter, because there is no allergy data

- **Choice:** the data model has no allergies or restrictions per account; only `allergen_status` (`reviewed` or `unknown`) per equivalence. Suggestions apply no allergy filter, report each item's `allergen_status`, and the text marks "allergens not reviewed". The only filter is `exclude_equivalence_ids`, and filters only remove candidates.
- **Alternatives:** add a restrictions model in this step, or hide entries with unknown allergens.
- **Why:** a filter needs data the user has confirmed, and the profile has none yet (step 05 left profile restrictions for later). Hiding every unreviewed entry would remove most of a fresh table without protecting anyone. Never claiming compatibility keeps the rule that unknown composition is not compatible.

## S08-09: greedy composition with servable quantities

- **Choice:** for each candidate as a seed, the option starts with the seed and keeps adding the entry that covers most of the remaining minimums without passing any maximum, up to five entries. Each entry's quantity reaches the largest open need of its blocks, capped by the room left in every block, and is rounded down to whole multiples of the reference amount for discrete entries and to quarters of it for linear ones. Options are deduplicated and ranked by the total deficit left, then fewer entries, then more professional entries, then names. Default three options, at most five.
- **Alternatives:** an exact search or integer program over all combinations, or letting the chat model compose.
- **Why:** the procedure is deterministic, explainable in one sentence and never proposes an excess, because quantities round down and room shrinks as entries are added. Whole units respect the rule that a discrete size is never split or extrapolated; quarters of a reference are portions a person can serve, where whole grams would miss small references such as 5 g of oil. An exact search could find a covering combination the greedy misses, which the deficit ranking makes visible as a gap. A local benchmark of the pure function took 0.03 s for 50 entries and 0.42 s for 200.
- **Learn more:** [greedy set cover](https://en.wikipedia.org/wiki/Set_cover_problem#Greedy_algorithm), [Python decimal rounding](https://docs.python.org/3/library/decimal.html#rounding-modes).

## S08-10: the engine checks every option before it is returned

- **Choice:** each option runs through `meals.evaluation.evaluate`, the function behind `POST /simulations`, in `before_eating` mode with the option's equivalence items and `added_oil: none`. An option is dropped when a block is above its target or unknown, or when any question is raised. The returned option carries the engine's `comparison`, total blocks and gaps, and its items are ready for a simulation or a draft. Tests replay every option through `POST /simulations` and compare the facts.
- **Alternatives:** call the `simulate` use case once per option, or trust the composition arithmetic.
- **Why:** the same evaluation code runs without one database round trip per option, while the tests prove the public use case agrees. Declaring no added oil states the option's assumption; without it, every option with a `FAT` target would carry an `OIL_UNKNOWN` question. The MCP `simulate_meal` tool has no `added_oil` argument (S07-11), so checking an option from the chat raises the oil question, as logging it would.
- **Learn more:** [S03-18 simulations](03-meals.md#s03-18-simulations).

## S08-11: one slot, its own targets

- **Choice:** with a slot, suggestions use it, and a slot that is already confirmed or skipped returns 409 (`slot: taken`). Without a slot, the first required slot in plan order without a record is used, and when there is none the API returns 404 with `slot: none_open` (MCP `no_open_slot`). Targets are the slot's own for the day's variant. The day's earlier differences come back as `accumulated`, the day view's per-block totals, labeled as shown apart.
- **Alternatives:** pick the next slot by clock time, or lower and raise the target with the day's earlier excess and deficit.
- **Why:** targets never move between slots and an earlier excess never lowers a later target. Plan order is deterministic and works for past and future dates, where the clock means nothing. A logged slot is edited in the PWA, not re-planned.

## S08-12: MCP tools over the same views

- **Choice:** `get_week_summary` and `suggest_next_meal` return the API's `WeekSummaryView` and `NextMealSuggestionsView` as structured content and are annotated read-only and closed-world. Each call writes one audit entry with the affected IDs: plan versions and meal IDs for the week, the plan version and suggested equivalence versions for suggestions. The text forms list coverage before tendencies and patterns, and the slot targets before each option's per-block facts. `plan_next_meal` now starts from `suggest_next_meal` and uses `simulate_meal` for changes; `weekly_review` reads `get_week_summary` and asks for no causes. The server instructions name both tools.
- **Alternatives:** compact MCP-only views, or marking `suggest_next_meal` as a write tool as the design table lists it.
- **Why:** reusing the views keeps "same numbers as the PWA" true, and the tests compare both tools with the REST JSON. Suggestions save nothing, so the read-only hint describes their effect (S07-12).

## S08-13: a synthetic week fixture

- **Choice:** `contracts/examples/synthetic-week.json` logs six rest-day lunches of the synthetic plan (five confirmed, one skipped, Sunday empty) with expected coverage, tendencies and verdict states, one pattern that meets the threshold (`FAT` below in 3 of 4) and two that do not (`VEG_B` below in 2 of only 2 evaluable, `CHO` above once in 5).
- **Why:** like the adherence cases, the expected numbers live next to the contract where a reviewer can check them by hand, and the API and MCP tests read the same file.

## Left for later steps

- The [PWA week view and suggestion screen](10-pwa-weekly-insights.md) are implemented separately.
- An allergy and restriction model on the profile, filtering candidates before composition and never relaxing.
- Ranking by what the user actually eats, saving a logged meal as a recipe, and suggestions that reuse free-text matches.
- Patterns across several weeks and a review of the threshold during own use (M6).
- At most two concrete adjustments for a before-eating simulation (FR-08).
- Bounding the seeds if real tables grow past a few hundred entries, and a `REPEATABLE READ` week read if consistency across days matters.
