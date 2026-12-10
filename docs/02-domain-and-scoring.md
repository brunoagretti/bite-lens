# Domain and scoring

Version 0.3, 2026-12-10. Design only, nothing is implemented.

The primary unit is the prescribed block per meal. Calories and nutrients are secondary. Bite Lens follows a plan loaded by the user and never prescribes one. Adherence has two layers, a deterministic per-block difference and an AI verdict ([D13](07-decisions.md#decision-log)). Offline logging, push reminders, the weekly PDF report and body composition are out of this design ([Later](06-roadmap.md#later)).

## Blocks

| Code | Block | Rule |
|---|---|---|
| `PROT` | Protein | One block is a plan equivalence, not a gram of protein |
| `CHO` | Carbohydrate | Includes the foods the plan calls vegetable C |
| `VEG_A` | Vegetable A | Classified by the professional table, separate from `VEG_B` |
| `VEG_B` | Vegetable B | Examples in the reference scheme: pumpkin, carrot, beetroot |
| `FAT` | Fat | Includes oil added uncooked. Preparation and quantity matter |
| `FRUIT` | Fruit | Explicit equivalences only. Not every size counts as one block |

Codes follow [D21](07-decisions.md#decision-log). Classification comes from the plan's equivalence table, not from whether a food looks like a vegetable. The design sets no universal carbohydrate thresholds. Another plan may use other categories, which requires a schema change, never a silent reinterpretation of stored meals.

## Plan versions and targets

- A plan version has a local effective date, a source (`professional` or `self_defined`), instructions, a versioned equivalence table and two explicit variants, `training` and `rest`. Effective intervals never overlap. A new version takes effect tomorrow if today already has records.
- Default slots are breakfast, lunch, afternoon snack, dinner and optional dessert, with editable labels, times and targets. Each slot is required or conditional, and a conditional slot that was not chosen is not missed.
- Each slot and block has a target interval `[L, U]` in blocks, with `0 <= L <= U`. An exact target uses `L = U`. `null` means not prescribed, `[0, 0]` is an explicit zero limit, and the two are never confused.
- Free-text plan instructions become targets only after the user confirms them. Qualitative instructions stay a separate checklist and never become a number.
- Training weekdays come from a weekly calendar with per-date overrides, and the day's variant is stored as a snapshot before meals are evaluated. If planned training did not happen, the user changes the variant and confirms an explicit re-evaluation, and history keeps both results. Editing the future calendar never changes past records, and exercise never raises targets.
- Every stored result names the variant, plan version, equivalence version and rules version used.

## Equivalences

An equivalence maps food plus preparation plus quantity to a block vector. Vectors are never derived by dividing macronutrients by an invented standard.

| Field | Rule |
|---|---|
| Reference quantity | Positive, with unit `g`, `ml`, `unit` or `household`. A household measure needs a description and a mass or consistent reference |
| Block vector | One value per block. Each known value is non-negative and may be fractional |
| Preparation | Raw, cooked, baked, fried or similar. A different preparation needs a different equivalence |
| Scaling | `linear` only when declared. `discrete` for defined sizes or units |
| Composite method | `not_compound`, `direct_equivalence` or `recipe_ingredients` |
| Source and allergens | Source `professional` or `user_defined`, with a note of what is confirmed. Allergens `reviewed` or `unknown` |

A linear equivalence scales as `consumed_blocks = reference_vector * consumed_quantity / reference_quantity`. A discrete unit is never extrapolated to another size. Synthetic example: an entry of 100 g with vector `{PROT: 1}` and zeros elsewhere gives 1.5 `PROT` for 150 g. It describes no real food. Corrections create new versions. Each meal stores the quantity, vector and equivalence revision it used, so updates never change past meals. Frequent recipes can be saved and repeated.

### Composites

Dishes such as milanesa, tarta, stew or empanada need composite entries with size or yield, ingredients, cooking method, mass or portions, and possible extra oil. A composite counts either through a direct equivalence per defined unit or through the ingredients of a versioned recipe, never both. Oil included in the recipe and oil added at the table are tracked apart. Recognizing a dish name never assigns a standard vector.

### The VEG_C alias

`VEG_C` may appear as a source label. It is normalized to `CHO` once, at input, and is never counted as an extra block. The canonical vector has no `VEG_C`. In the reference scheme, potato, sweet potato, corn and cassava are `CHO`.

## Logging inputs

| Input | Rules |
|---|---|
| Block counts | Each checkbox is one unit of a planned block. Fractions, zero, unknown and extras record what happened, including excess. Target and logged amount are shown apart. A count proves no grams and yields no nutrients. Target `PROT` 2 with one box checked gives observed 1 and deficit 1. Editing it to 1.5 keeps the fraction |
| Same as yesterday | Copies yesterday's confirmed meal for the slot into a draft dated today, under today's plan version and variant. The user confirms portions, preparation, oil and amount eaten. It never copies a verdict or photo. An equivalence that is no longer current keeps its snapshot and asks for a current one. With no meal yesterday, it offers block counts or an explicitly chosen date |
| Free text | Saved as a draft at once. The server matches it against equivalences ([D17](07-decisions.md#decision-log)) and proposes blocks and questions. Unmatched text is unknown, never zero |
| Agent proposal | Structured items from an MCP client through `propose_meal`, including the chat model's description of a photo ([D11](07-decisions.md#decision-log), [MCP](04-mcp.md#write)) |
| Recognizer proposal | PWA photo through the server recognizer ([D12](07-decisions.md#decision-log)). A hypothesis of foods, preparation and quantities with an evidence state per item. Retrieval matches the items to equivalences, and only the engine turns them into blocks. It never confirms consumption or sets targets, and its verbal confidence is not a probability. Confirmed quantities keep the evidence label `model_estimate_reviewed` and never become measurements |

Every input is in `consumed` mode (actual intake, including fractions and leftovers) or `before_eating` mode (a simulation of the served plate). A simulation proposes at most two concrete adjustments from known equivalences, shows which block changes, and never becomes a record. Every answer and edit stays linked to the original proposal and the versions used. A correction never overwrites the original proposal.

## Questions before the verdict

The question policy applies visible rules to the proposal and the plan instructions. A high provider score never skips a needed question. The same questions apply on every channel ([D10](07-decisions.md#decision-log)).

### Triggers

| Code | Trigger | Question and effect |
|---|---|---|
| `OIL_UNKNOWN` | Oil or dressing not visible and relevant to an equivalence or plan rule | "Did you add oil at serving, and how much?" Cooking oil and added oil are distinct. "No" and "unknown" are valid answers |
| `DEPTH_UNKNOWN` | A bowl or deep container hides the quantity | Ask for a measure, a known quantity or another view. Without a measure, the user confirms an estimate |
| `HIDDEN_INGREDIENTS` | Composite without an identified recipe or equivalence | Ask for relevant components, filling or the usual recipe, or pick a saved recipe |
| `PREPARATION_UNKNOWN` | Raw, cooked or fried changes the equivalence | Ask before choosing the entry |
| `PORTION_UNKNOWN` | Size or unit matches no available reference | Choose an equivalent portion or log blocks manually |
| `CONSUMED_AMOUNT` | Photo before eating, or leftovers | Ask what part was eaten when the record is closed |
| `CLASSIFICATION_AMBIGUOUS` | Top candidates carry different vectors, such as a `VEG_B` food and a `CHO` food | Choose the equivalence |
| `EQUIVALENCE_MISSING` | No candidate passes the match threshold, or candidates conflict | Choose from the table, add an equivalence in the PWA, or log blocks manually. Agents cannot add equivalences ([D09](07-decisions.md#decision-log)) |
| `OUT_OF_DOMAIN` | The item is not food, or not part of the meal | Remove it or describe it |

The system never fabricates equivalence IDs, conversions or quantities. A question carries `code`, `affected_blocks`, `blocking`, `answer_state` (`unanswered`, `answered`, `unknown`, `skipped`), `answer_text` and `resolution`. The policy asks the minimum, reuses confirmed recipes, and skips questions a recipe or measurement already answers. One answer may resolve several blocks. The target is at most two questions in a typical case, with no cap that would hide a needed question. Oil, container and composite triggers are active from the first version, even when recognition misses them. An ingredient missing from a photo never certifies the absence of allergens or hidden ingredients.

### Unknown stays unknown

An "I don't know" answer is stored as `unknown`. A skipped needed question stays open. The affected block stays `null`, never zero, and is never replaced by a default such as "no oil added". The meal can still be confirmed, and its verdict stays pending. A proposed vector may be shown while questions are open, marked as pending. Confirming an estimate never turns it into a measurement.

### Manual block resolution

After an `unknown` answer, the user can enter the affected blocks directly. The question keeps `answer_state = unknown` and its original `answer_text`, and gains `resolution = {kind: manual_blocks, covered_blocks, meal_revision}` with the actor. The contract also defines the kinds `answer` and `verified_recipe`. `covered_blocks` must include every block in the question's `affected_blocks`, and each covered block must have a known value in the confirmed vector. `meal_revision` is the positive revision that the confirmation creates. The resolution lifts only the calculation blockers those blocks cover, and it certifies no ingredient or allergen.

## Per-block difference

The engine runs only on the server, in Python ([D14](07-decisions.md#decision-log)). For each block with target `[L, U]` and known amount `a`, `deficit = max(L - a, 0)` and `excess = max(a - U, 0)`.

| State | Condition | Deficit | Excess |
|---|---|---|---|
| `not_prescribed` | Target is `null`. The amount is shown as a contribution with no target | `null` | `null` |
| `unknown` | Target set, amount `null` | `null` | `null` |
| `below` | `a < L` | `L - a` | `0` |
| `within` | `L <= a <= U` | `0` | `0` |
| `above` | `a > U` | `0` | `a - U` |

- Values enter as `Decimal` parsed from their decimal text, never through binary floating point, and are stored as PostgreSQL `NUMERIC`. Sums, comparisons and differences are exact. Only linear scaling can produce non-terminating values. Proposed default: quantize each scaled item to 0.01 block with `ROUND_HALF_UP` when it is computed, and store that value.
- Blocks never compensate each other. Extra `PROT` does not cancel missing `CHO`. Deficit and excess stay visible separately. A `before_eating` result is labeled as a simulation and never mixed with the day's consumed results.

## AI verdict

The verdict is the second layer of [D13](07-decisions.md#decision-log). Prompt design, model choice ([O3](07-decisions.md#open-questions)), failure handling and agreement metrics are in [AI and evaluation](05-ai-and-evaluation.md).

**Input:** the per-block facts (target, amount, deficit, excess, state and evidence label for each block), the slot and whether it is required, the day's variant and plan version, item names with their equivalences, and the questions with their answers and resolutions. The judge receives no photo and no account identity.

**Output:** `verdict`, a short `explanation` in the UI language that cites blocks from the facts, and the `prompt_version`, `model_id` and `rules_version` used. The scale below is a proposal to calibrate in [M4](06-roadmap.md#m4-ai-layer) against the author's labels.

| Verdict | Meaning |
|---|---|
| `on_plan` | Every prescribed block is within its interval, or the differences are too small to act on |
| `minor_deviation` | One or more blocks are outside their interval, but the meal still fills its role in the plan |
| `off_plan` | The meal does not fill its role, for example a missing prescribed block or a large excess |
| `pending` | No verdict. Set by the engine without calling the judge, with one or more reasons: `unconfirmed`, `missing_blocks`, `unresolved_questions`, `no_targets` or `preview`. Unknown oil, for example, gives both `missing_blocks` and `unresolved_questions` |
| `computing` | The judge job is queued or running. The facts are final |
| `failed` | The judge job ended with an error class. The facts stay available and the verdict can be requested again ([judge failures](05-ai-and-evaluation.md#judge-failures)) |

- The judge runs only for a confirmed `consumed` meal whose prescribed blocks are all known and whose blocking questions are answered or resolved.
- The facts are always shown first, in the PWA and over [MCP](04-mcp.md#tools). The verdict never alters facts, targets or records, and never recommends restriction, fasting or exercise to compensate.
- Each verdict stores its prompt version, model ID, rules version and input snapshot, so it can be reproduced. Editing a meal or changing the day's variant recomputes the facts and requests a new verdict, and history keeps the previous one.

### Evaluation baseline

The v0.2 score survives only as a baseline in evaluation, not as a user-facing number. Rules version `blocks-v1`. For a prescribed block with interval `[L, U]` and known amount `a`:

- `deficit = max(L - a, 0)`
- `excess = max(a - U, 0)`
- `normalizer = max(U, 1)` blocks
- `component = max(0, 1 - (deficit + excess) / normalizer)`

The meal value is `round_half_up(100 * sum(weight * component) / sum(weight))`. Weights start at 1 per prescribed block, and a change requires a new plan version. A `[0, 0]` target participates with normalizer 1. A block without target does not participate. The value exists only when the slot has prescribed blocks, all their amounts are known, no blocking question is open and the meal is confirmed. Otherwise it is `null` with the cause, and an unknown block is never dropped from the denominator.

The eleven synthetic cases in [adherencia-casos.json](../contracts/examples/adherencia-casos.json) cover exact, fractional, excess, range, explicit-zero and training-variant targets, unknown blocks with and without a question, a slot without targets and an unconfirmed draft. [validate_spec.py](../scripts/validate_spec.py) checks their arithmetic.

## Remaining today and next meal

- The daily target sums the required slots of the day's variant plus activated conditional slots. Deficit and excess are computed per slot and block, then summed, so a lunch excess never cancels a breakfast deficit: breakfast `PROT` 0 of 1 and lunch `PROT` 2 of 1 give deficit 1 and excess 1.
- Slots not yet logged show pending targets, not zero intake. "Blocks left to log today" adds known deficits and pending targets, each labeled. Before the day ends, "missing" means the difference logged so far, not low intake.
- A block prescribed in no slot has `null` remaining and excess. Slots that do not prescribe a block are excluded from its comparison, and their contributions are shown apart. An unknown block in a slot with a target makes that block's daily result incomplete, not an exact remainder.
- The next meal uses its own targets and equivalences, with accumulated differences shown apart. Targets never move between slots automatically, and a previous excess never lowers a later target.
- Suggestions rank known equivalences and saved recipes that cover the slot's blocks, with quantity, reason and gaps, and the engine validates each one ([M5](06-roadmap.md#m5-planning-and-weekly-insights)). No invented recipe is presented as nutritionally validated.
- Allergies and restrictions filter candidates first. An ingredient of unknown composition is never presented as compatible, and the filter never relaxes to find more candidates.

## Coverage and patterns

- A slot is confirmed, skipped (explicitly not eaten), without information, or not applicable. Only a skip records explicit zero intake. Drafts and simulations do not count.
- A day is complete when every required and activated slot is confirmed or skipped. Editing reopens it. Coverage is not evaluability: a confirmed meal can keep unknown blocks and a pending verdict.
- Weeks run Monday to Sunday in local time, with the es-AR locale, metric units and a configurable IANA time zone. A partial day is never averaged as a full day, and an unlogged meal never counts as zero or off plan.
- Patterns are deterministic: recurring deficit or excess per block and slot, and the share of meals outside the interval. Each pattern shows count, denominator and dates, for example "FAT below target in 3 of 5 evaluable lunches", and implies no cause. A pattern needs at least three evaluable meals in the same slot and two similar occurrences, a threshold reviewed during own use.

## Secondary nutrients

Nutrients are computed only when foods, quantities and references allow it: `nutrient = value_per_100_g * grams_consumed / 100`, with `Decimal` and snapshots. Unknown is `null`, not zero. Household measures and volumes need a mass equivalence, raw and cooked are separate, and recipes need known ingredients and yield. Block counts alone yield no nutrients or energy. There is no daily calorie score.

[FoodData Central](https://fdc.nal.usda.gov/api-guide/) offers an API and CC0 data and can be a curated secondary source ([data types](https://fdc.nal.usda.gov/data-documentation/)). [SARA 2](https://iah.msal.gov.ar/doc/720.pdf) is a local reference per 100 g of edible portion, and its permissions need review before extracting or redistributing tables. Neither source defines the plan's blocks.

## Worked example

Synthetic rest-day lunch from [plan-sintetico.json](../contracts/examples/plan-sintetico.json). The fixtures still use `PT`, `GRASA` and `FRUTA` for `PROT`, `FAT` and `FRUIT` until M0 ([D21](07-decisions.md#decision-log)).

| Block | Target | Observed | State | Baseline component |
|---|---|---|---|---|
| `PROT` | `[1, 1]` | 1 | `within` | 1 |
| `CHO` | `[1, 1]` | 2 | `above`, excess 1 | 0 |
| `VEG_B` | `[1, 1]` | 0.5 | `below`, deficit 0.5 | 0.5 |
| `FAT` | `[1, 1]` | unknown, then 1 | `unknown`, then `within` | 1 after resolution |
| `VEG_A`, `FRUIT` | `null` | 0 | `not_prescribed` | none |

1. The proposal raises `OIL_UNKNOWN` with `affected_blocks: [FAT]` and `blocking: true`. The user answers "I don't know", so the question stays `unknown` with `resolution: null` ([pregunta-aceite.json](../contracts/examples/pregunta-aceite.json)). The verdict is `pending` with reasons `unresolved_questions` and `missing_blocks`, and the baseline is `null`. The meal could still be confirmed with that pending verdict.
2. Instead, the user enters `FAT` 1 manually and confirms from `base_revision: 1` with `data_source: manual_blocks`, `evidence: user_estimate` and a `rest` snapshot with rules `blocks-v1`, which creates revision 2 ([confirmacion-manual.json](../contracts/examples/confirmacion-manual.json)). The question keeps `answer_state: unknown` and gains `{kind: manual_blocks, covered_blocks: [FAT], meal_revision: 2}` ([pregunta-resuelta-manual.json](../contracts/examples/pregunta-resuelta-manual.json)).
3. Every prescribed block is now known, so the engine computes the facts and the judge is called. The verdict for one doubled `CHO` and half a `VEG_B` is what the M4 labels calibrate.
4. The baseline is `100 * (1 + 0 + 0.5 + 1) / 4 = 62.5`, rounded half up to 63, the `expected_score` of `desglose_63`. Half-even rounding would give 62, so the rounding mode is part of the contract. The validator checks both the pending state and the value 63.
