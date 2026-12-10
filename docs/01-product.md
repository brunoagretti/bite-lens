# Product

Version 0.3, 2026-12-10. Design only, nothing is implemented.

## What Bite Lens is

Bite Lens helps one person follow a meal plan prescribed by a nutritionist and written as blocks (portions of food groups) per meal. The person loads the plan and its equivalence table, logs what they ate or are about to eat, answers the questions that change the blocks, and gets a deterministic per-block difference against the meal's target plus an AI verdict ([D13](07-decisions.md#decision-log)). It has two interfaces: an MCP server used from everyday AI chat apps and a minimal online PWA ([D06](07-decisions.md#decision-log)). It is a portfolio proof of concept, not a commercial product ([D02](07-decisions.md#decision-log)).

## First user and goals

The first user is the author: an adult in Argentina following a nutritionist's plan with block targets per meal slot and training and rest variants. The UI is in es-AR ([D05](07-decisions.md#decision-log)), and locale, units and time zone follow the [domain defaults](07-decisions.md#domain-defaults-kept-from-v02). A nutritionist review is optional ([D18](07-decisions.md#decision-log)).

The goals are to follow the plan with less effort per meal, understand every difference block by block, resolve uncertainty before any conclusion, choose the next step (adjust a plate before eating or pick the next meal from the plan's equivalences), and produce portfolio evidence from real use. The signals that test them are in [M6](06-roadmap.md#m6-validation-and-case-study).

## Principles

- Bite Lens follows the loaded plan. It never prescribes a plan, changes targets, diagnoses or gives medical advice.
- The block is the primary unit. Two `PROT` blocks do not mean known grams of protein. Calories and macros are secondary and appear only when a source and quantity allow it.
- Facts come before judgment. The per-block difference is shown first, and the verdict is labeled as an automatic assessment, not professional validation.
- Unknown is not zero ([domain defaults](07-decisions.md#domain-defaults-kept-from-v02)). Questions appear next to the data they affect and before the verdict.
- A proposal is not a record. Photos, free text and chat agents produce drafts, and the person confirms what was eaten. Confirming an estimate does not make it a measurement.
- A checkbox is one block unit, with fractions and excess allowed. A generic "done" mark cannot express a difference.
- Suggestions cite the slot and the equivalence they use. They never ask the person to compensate in another meal.
- Copy avoids "good" or "bad" food, guilt and compensation. Measured, estimated and confirmed are separate labels.
- Today comes first: log, adjust before eating and see what is left. Photos and charts never push the quick count out of reach.

Copy examples, with an English gloss:

| Situation | UI copy (es-AR) | Meaning |
|---|---|---|
| Photo proposal | Proponemos los bloques. Revisá porciones y respondé lo que falta antes de compararlo | We propose the blocks. Check portions and answer what is missing before comparing |
| Oil question | ¿Agregaste aceite crudo después de cocinar? | Did you add raw oil after cooking? |
| Unknown | Este dato puede cambiar los bloques. Podés completarlo o guardar pendiente | This can change the blocks. Complete it or save it as pending |
| Before eating | Revisá cómo ajustar este plato según tu plan | See how to adjust this plate to your plan |
| Remaining | Según lo que registraste, estos bloques siguen pendientes | Based on what you logged, these blocks are still pending |
| Verdict pending | Respondé las preguntas pendientes para ver la evaluación | Answer the pending questions to see the assessment |
| Verdict | Evaluación automática según tu plan. No reemplaza a tu nutricionista | Automatic assessment against your plan. It does not replace your nutritionist |
| Pattern | Faltó este bloque en 3 de 5 comidas evaluables | This block was missing in 3 of 5 evaluable meals |

## Functional requirements

These requirements cover the PWA. The rules behind them (targets, equivalences, questions, the difference and the verdict) are in [domain and scoring](02-domain-and-scoring.md). The [roadmap](06-roadmap.md) says which milestone delivers each capability. The chat channel is specified in [MCP](04-mcp.md).

### Setup

| ID | Requirement | Acceptance criteria |
|---|---|---|
| FR-01 | Private account with a minimal profile: time zone and dietary restrictions | Two accounts never read, change or export each other's data or photos. Allergy, intolerance and preference are distinct types. No weight, body measurements, calories or macros are required |
| FR-02 | Versioned plan with meal slots and block targets per slot | The plan activates without calories or macros. Not prescribed, explicit zero and not yet entered are distinct. Overlapping validity and negative values are rejected. A new version keeps history |
| FR-03 | Editable, versioned equivalences, including composite dishes and household measures | A scalable equivalence accepts 1.5 portions and scales its block vector. A discrete one needs its own reference. `VEG_C` counts once, as `CHO`. Changes never alter confirmed meals |
| FR-04 | Training and rest variants, with a weekly calendar and per-date overrides | Changing a day's variant shows the differences before re-evaluating. A missing variant is never invented. Extra activity creates no blocks |

### Logging

| ID | Requirement | Acceptance criteria |
|---|---|---|
| FR-05 | Manual logging by block count, "same as yesterday" and free text | Fractions, excess, zero and unknown are available. `PROT` 1 against a target of 2 shows 1 missing. "Same as yesterday" creates a draft with today's date and variant and copies no photo or verdict. Free text yields an editable draft with questions and never confirms itself. Nutrients without support stay `null` |
| FR-06 | Photo logging from camera or gallery through the server recognizer ([D12](07-decisions.md#decision-log)) | Invalid files are not analyzed. Denied camera access leaves gallery and manual logging available. The proposal records the provider, model, configuration and equivalences used, and never confirms itself. Model confidence is never shown as calibrated. A before-eating photo adds no consumption |
| FR-07 | Questions before the verdict ([D10](07-decisions.md#decision-log)) | Hidden raw oil, a deep container or a hidden ingredient that affects blocks raises a question. "I don't know" is stored as unknown. A confirmed manual block count can resolve the calculation, with its origin recorded, without claiming that ingredients or allergens are known. The verdict stays pending while a required question is open. Answered questions are not asked again |
| FR-08 | Before-eating simulation of a served plate | Shows the per-block difference against the slot target and, when the plan's equivalences allow it, one add, reduce or swap action that cites the slot and equivalence. It changes neither the plan nor the diary. Editing the plate recalculates. A required unknown blocks numeric adjustment. What was eaten is confirmed separately |
| FR-09 | Editing and history for every meal | Adding an ingredient, removing an error or logging leftovers recalculates. A shared plate counts only the part eaten. Origin (`pwa` or `mcp:<client>`) is kept and shown, and meals from any channel can be edited or deleted here ([D09](07-decisions.md#decision-log)). A late recognizer proposal never overwrites a confirmed meal. Earlier versions stay inspectable |

### Day and week

| ID | Requirement | Acceptance criteria |
|---|---|---|
| FR-10 | Meal result with the per-block difference and the AI verdict ([D13](07-decisions.md#decision-log)) | Target, observed, missing, excess and unknown appear per block before the verdict. Estimates are labeled. The verdict appears only for a confirmed meal with no required question pending, with its explanation and the prompt and model versions behind it |
| FR-11 | Day view with remaining blocks and next-meal suggestions | Deficits and excesses add up per slot and never cancel across slots. An unlogged slot shows its pending target, never zero intake. A block without a target shows observed only. Required unknowns make the day partial. Suggestions use the next slot's own targets and the plan's equivalences, apply restrictions first and never label an ingredient of unknown composition as allergy-safe. Choosing one records an intention, not consumption |
| FR-12 | Day closing and coverage | Each required or activated optional slot is logged, skipped or without information. Full coverage needs every one of them declared, even when evaluation stays partial. Editing a meal reopens the day |
| FR-13 | Weekly summary with coverage and patterns | Every percentage shows its numerator and denominator. Patterns count missing or excess blocks over evaluable meals of the same slot and meet the threshold in the [domain defaults](07-decisions.md#domain-defaults-kept-from-v02). Missing logs never count as non-adherence. Variant context is kept, and no cause is attributed |

### Platform, privacy and failures

| ID | Requirement | Acceptance criteria |
|---|---|---|
| FR-14 | Online PWA, installable and usable in the browser ([D14](07-decisions.md#decision-log)) | Every flow completes in a current mobile browser, installed or not, on the test phone ([O6](07-decisions.md#open-questions)). Checks cover camera and gallery, orientation, the on-screen keyboard and returning from the background. The manifest and icons identify Bite Lens. Installation is optional, and its mechanism varies by browser ([web.dev](https://web.dev/learn/pwa/installation/)) |
| FR-15 | Deletion and consent | A photo can be deleted without deleting its meal. A deleted account becomes inaccessible, with purge times published in [operations and privacy](08-operations-and-privacy.md). Analyzing a photo states that it goes to the configured recognizer. Logging meals does not authorize using photos for model training |
| FR-16 | Failure handling and accessibility | Errors keep the entered work. A failed recognizer or judge, or an exhausted model quota, leaves manual logging and the per-block difference available. Critical flows meet the [accessibility target](#accessibility) |

## Experience

The PWA needs a connection to save ([D14](07-decisions.md#decision-log)). Bottom navigation has **Today**, **History**, **Plan** and **Profile**. Remaining blocks and next-meal suggestions live in Today.

| Screen | Shows | Main action |
|---|---|---|
| Setup | Slots, block targets, equivalences, variants | Review and activate |
| Today | Date, variant, slots, per-block status, coverage, origin of each meal | Log |
| Review | Proposal, questions, portions, part eaten | Confirm |
| Before eating | Served plate, questions, slot target | Adjust |
| Meal | Per-block difference, verdict, origin, edit history | Edit or delete |
| History | Days, variants, coverage, weekly summary | Open a day or week |
| Plan | Versions, variants, equivalences | Create a version |
| Profile | Time zone, restrictions, privacy, account deletion | Save |

### Setup flow

1. Sign in.
2. Create meal slots, snacks and an optional dessert. Renaming a slot never duplicates its targets.
3. Enter `PROT`, `CHO`, `VEG_A`, `VEG_B`, `FAT` and `FRUIT` targets per slot, marking each as a range, zero, not prescribed or pending.
4. Review equivalences with base portion, unit, preparation and block vector. `VEG_C` entries show as `CHO`. Composite dishes such as empanadas or tarts need a reference preparation and portion, with no universal equivalence.
5. Enter the training and rest variants and the weekly calendar, and compare them.
6. Check the start date and activate.

### Logging flow

1. From Today, pick the date and slot, and confirm the variant.
2. Choose a method: count, same as yesterday, free text or photo.
3. Count: tap block units, edit fractions and allow excess. Zero means absent, and "I don't know" means unknown.
4. Review the per-block difference and answer pending questions.
5. Confirm as eaten, or mark the slot as skipped. A meal confirmed with open questions keeps its verdict pending.

Reference case: with a `PROT` target of 2, checking one of two units gives observed 1 and missing 1, and editing it to 1.5 keeps the fraction. "Same as yesterday" without a meal yesterday offers the count or an explicitly chosen date. Free text such as "milanesa con ensalada" asks for preparation, portion and relevant ingredients.

### Photo and questions flow

1. Choose camera or gallery, check the preview, and pick eaten or before eating.
2. "Analyze" states that the photo goes to the configured recognizer. The person can switch to manual logging while it runs.
3. The proposal shows foods, portions and blocks, labeled as a proposal with its uncertainty.
4. Questions come before the verdict, ordered by impact, with concrete options and "I don't know".
5. Correct blocks, preparation, quantity and the part eaten, then confirm.

The oil question offers "I didn't add any", a known or estimated amount, and "I don't know". Oil that is not visible is not zero. A deep container is resolved with a household measure from the table or a declared portion, never by demanding grams. Model confidence is labeled as an uncalibrated signal, never a percentage.

### Before-eating flow

1. Pick the slot and variant, then photograph the served plate or enter its blocks.
2. Answer the questions. Estimates stay labeled.
3. See the per-block difference and one concrete action backed by the slot target and a plan equivalence. Adjust the plate and recalculate.
4. After eating, confirm what was eaten. Only then does it enter the diary.

### Day and week views

The remaining-blocks card starts with "Según lo que registraste" and keeps each slot's difference separate, so a lunch excess never hides a breakfast deficit. Meals logged from the chat show their client and can be opened, edited or deleted. Closing a day reviews each slot as logged, skipped or without information. The weekly view states patterns with their counts, and every meal can be opened to check its questions and corrections.

### States and errors

| State | Visible action | Invariant |
|---|---|---|
| Plan or variant incomplete | Complete or choose it | No invented target |
| Slot not logged | Choose a method | Not zero intake |
| Block unknown | Answer now or later | No verdict that depends on it |
| Verdict pending | Answer the questions or resolve blocks manually | Per-block facts stay visible |
| Analysis running | Wait or log manually | Day view stays usable |
| Before eating | Adjust, or keep it as an intention | Adds no consumption |
| Saving | Progress indicator | A retry never duplicates the meal |
| Invalid photo or camera denied | Gallery or manual logging | Nothing is analyzed |
| Recognizer or judge failed, or quota reached | Manual logging, retry later | Per-block difference available |
| Connection lost | Keep the form and retry when online | Values stay while the page is open, and nothing claims to be saved |
| Session expired | Sign in again, then save | Form kept, no data from another account |
| Meal changed elsewhere | Review the current version before saving | Edit history keeps both versions |
| Variant changed after logging | Review the differences and re-evaluate | History keeps its snapshot |

## Accessibility

The target is WCAG 2.2 AA on critical flows (count, questions, photo review, before eating and saving), checked by manual review with the test phone's screen reader and a keyboard. An automated audit is not a conformance claim. Reference: [W3C WCAG 2.2 quick reference](https://www.w3.org/WAI/WCAG22/quickref/).

| Area | Acceptance |
|---|---|
| Count | Keyboard and screen reader announce the block group, observed and target. Fractions and excess need no dragging |
| Questions | Labeled options, including "I don't know". Focus returns to the item and the reason stays visible |
| Contrast and color | 4.5:1 for normal text and 3:1 for large text ([W3C](https://www.w3.org/WAI/WCAG22/Understanding/contrast-minimum.html)). Missing, excess, unknown and pending carry text, never only red or green |
| Focus | Visible and logical, never hidden by the navigation bar or the keyboard |
| Reflow | Usable at 320 CSS px and 200 % zoom, with stacked sections ([W3C](https://www.w3.org/WAI/WCAG22/Understanding/reflow.html)) |
| Controls | Main controls at least 44 CSS px. This is a comfort policy, not a general AA requirement |
| Sign-in | Paste, autofill and password managers work ([W3C](https://www.w3.org/WAI/WCAG22/Understanding/accessible-authentication-minimum.html)) |
| Status | Saving, errors, proposals and verdicts are announced without moving focus or repeating on every poll |

## Acceptance

Each capability is accepted by the exit criteria of the milestone that delivers it in the [roadmap](06-roadmap.md), and the product as a whole by the signals in [M6](06-roadmap.md#m6-validation-and-case-study). The criteria in the requirement tables become tests or manual checks inside that milestone. Manual checks on the phone include hidden oil, a deep container, `VEG_C` counted as `CHO`, a composite dish with variable preparation and a variant change. A lost meal or an unknown turned into zero fails the check.

## Non-goals

- Prescribing or changing a plan, diagnosing, or giving medical advice, including restriction, fasting or exercise to make up for a meal.
- Calories or macros as the primary unit, or blocks derived from energy expenditure.
- Universal equivalences for composite dishes, or a food taxonomy beyond the loaded plan's categories.
- Professional validation of the verdict, or model confidence shown as a calibrated number.
- Recipe generation inside the app.
- Offline use, on-device storage of records and on-device photo analysis ([D14](07-decisions.md#decision-log)).
- Pricing, billing, B2B, multi-patient features and an invited pilot ([D02](07-decisions.md#decision-log), [D15](07-decisions.md#decision-log)).
- Push reminders, PDF report, model training, body composition and health integrations are deferred: see [Later](06-roadmap.md#later).
