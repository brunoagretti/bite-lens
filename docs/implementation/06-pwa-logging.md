# Step 06: PWA day view and meal logging

Milestone M1. Today, date-based history, manual logging, before-eating simulations and meal revisions. The PWA uses the [meals API](03-meals.md) and the [generated client](05-pwa-plan-equivalences.md).

## S06-01: date-scoped diary routes

- **Choice**. Today is the signed-in landing route. Today, logging and History share a date query parameter and initialize it from the account's time zone. Slot links preselect the slot. History opens a date using the same day endpoint, with meal detail on a separate route.
- **Alternatives**. Use the browser time zone, keep the date only in component state or fetch a range of dates.
- **Why**. A diary date stays consistent with the API across midnight and travels in links. The API currently exposes one date at a time.
- **Learn more**. [Day and week views](../01-product.md#day-and-week-views).

## S06-02: render the server's distinctions

- **Choice**. The PWA renders per-slot comparisons, pending questions, verdict reasons and the coverage numerator and denominator directly from the API. Daily deficit, excess, pending targets and remaining minimum have separate labels. Pending targets are shown only when an unlogged required slot prescribes that block. Partial totals identify unknown quantities.
- **Alternatives**. Recompute on the client or present a net daily difference.
- **Why**. The server owns the decimal arithmetic and required-slot policy. A missing log, an unknown count, an explicit zero and a non-prescribed block have distinct meanings.
- **Learn more**. [Per-block difference](../02-domain-and-scoring.md#per-block-difference) and [remaining today](../02-domain-and-scoring.md#remaining-today-and-next-meal).

## S06-03: reuse explicit variant re-evaluation

- **Choice**. Today uses the existing override form. A required re-evaluation loads the server's before-and-after results and requires a separate confirmation. A successful save reloads the day's facts and coverage.
- **Alternatives**. Automatically re-evaluate on variant selection or implement a second save flow for Today.
- **Why**. The write guard respects the variant snapshot on the server and keeps the preview usable from both entry points.
- **Learn more**. [S03-13](03-meals.md#s03-13-day-snapshot-and-explicit-re-evaluation) and [step 05](05-pwa-plan-equivalences.md).

## S06-04: exact item entry with quick counts

- **Choice**. Each whole-unit checkbox sets a count up to that unit, with up to ten checkboxes per planned block. The amount field accepts decimal text, including a comma, and supports fractions and extras without the checkbox cap. Blank prescribed amounts in a standalone count become explicit unknowns. Additional count items can express specific contributions. The search flow loads a pinned equivalence version and uses its reference unit. Descriptions and equivalences can flag leftovers.
- **Alternatives**. Use number inputs and floating-point counts, or force every item to have an equivalence.
- **Why**. An omitted block normalizes to zero at the API. Exact decimal strings and explicit unknowns preserve what the user knows. Item entry keeps the reference unit visible and lets the server decide scaling.
- **Learn more**. [Logging flow](../01-product.md#logging-flow) and [S03-03](03-meals.md#s03-03-three-item-kinds-and-strict-unit-rules).

## S06-05: draft answers and simulations

- **Choice**. The same draft review displays facts before questions and evaluation reasons. Before-eating uses the API's answerable preview draft, with no confirmation action. Where an answer needs an item, users can enter blocks or look up an equivalence. A manual resolution sends all affected totals and preserves an existing unknown answer. Copying from a prior date starts a new consumed draft.
- **Alternatives**. Use the read-only simulation endpoint, answer questions locally, or copy the prior record as confirmed.
- **Why**. The preview draft supports answers without writing consumption. The server applies the same question policy and preserves the distinction between known block totals and unknown ingredients.
- **Learn more**. [S03-05 and S03-06](03-meals.md#s03-05-answers-replace-items-and-never-fill-unknowns) and [S03-16](03-meals.md#s03-16-same-as-yesterday-copies-items-only).

## S06-06: stable confirmation keys and explicit stale-revision recovery

- **Choice**. Keep one idempotency key per confirm or skip attempt on the mounted screen, including network retries. Disable draft changes during an uncertain confirmation. Open an edit from the current revision with no replacement items so prior answers carry forward. Submitting changed items starts a fresh evaluation of that input list. A stale base surfaces a reload action. Deletion has a separate confirmation.
- **Alternatives**. Generate a new key on every click, silently retry an edit on a newer base or replace the prior revision.
- **Why**. A response can be lost after a successful write. A stable key replays that response. A user reviewing an earlier version needs to see the latest revision before making another change.
- **Learn more**. [S03-09 and S03-10](03-meals.md#s03-09-one-active-meal-per-slot-edits-as-revisions).

## S06-07: narrow-layout verification and route loading

- **Choice**. Use the existing labeled controls and 44 px interaction styles with wrapping layouts, local loading and error states, and a focused review heading. Load diary routes on demand. Cover the DOM and HTTP boundary with Vitest and Testing Library and exercise the seeded API through the T3 Chromium preview.
- **Alternatives**. Test only the arithmetic, or test only by clicking through the app.
- **Why**. The PWA is responsible for request payloads, accessibility and transitions even when the server calculations are correct. Local browser checks covered a full synthetic day, a simulation with unchanged coverage, confirmation, edit history, re-evaluation, a free-text question with manual totals, skip, delete, copying and equivalence search. The preview measured 320 CSS px without horizontal overflow. A detail screen also fit at 200% CSS zoom in a 640 px viewport.
- **Learn more**. [Accessibility](../01-product.md#accessibility), [logging tests](../../apps/web/src/logging/logging.test.tsx) and [M1 exit criteria](../06-roadmap.md#m1-domain-core-and-manual-logging).

## Left for later steps

- A full run on the target physical phone and an accessibility audit with assistive technology.
- Photo logging and AI verdict execution and retries in M4.
- Suggested plate adjustments, next-meal suggestions and a weekly history summary in M5.
- Resuming open drafts and replaying an in-flight confirmation after a full page reload would need durable client state or a discovery endpoint.
