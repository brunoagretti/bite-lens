# Step 05: PWA plan and equivalences

Milestone M1. Plan and equivalence setup, the training calendar and profile settings.

## S05-01: track the generated web contract

- **Choice:** Run the existing `pnpm generate:api` command against the FastAPI OpenAPI contract and check in `schema.generated.ts`. The web CI job regenerates it and fails on a Git diff before running the web checks. This supersedes the ignored generated file in S04-06. Keep the existing workspace and seven-day dependency age policy.
- **Alternatives:** Generate on every local build, or maintain handwritten request and response types.
- **Why:** A fresh checkout can type-check immediately. CI checks the generated types against the source contract, and endpoint changes show up in review.
- **Learn more:** [Client generation in step 04](04-pwa-foundation.md#s04-06-stage-the-generated-api-client-for-step-05), [OpenAPI contract](../../contracts/openapi.json).

## S05-02: reuse authenticated transport

- **Choice:** Use `openapi-fetch` with the generated paths for setup endpoints. Adapt its JSON requests through `apiFetch` so it uses the existing same-origin guard, CSRF header, cache policy and typed errors. Keep the existing auth bootstrap, sign-in and logout methods. Keep form data in the account-keyed layout. A setup 401 hides that layout and clears the usable session token. The same account can resume the form after signing in. A different account gets fresh component state.
- **Alternatives:** Duplicate the HTTP rules in client middleware, redirect on every 401, or persist drafts across navigation.
- **Why:** One transport applies the same credential rules. Account-scoped memory preserves the draft on expiry without storing private data on disk.
- **Learn more:** [Session foundation](04-pwa-foundation.md#s04-05-session-state-and-development-sign-in), [PWA architecture](../03-architecture.md#pwa).

## S05-03: load resources in their routes

- **Choice:** Keep setup under the existing private routes. Load data with component-local state and abort each route read when its parameters change or it unmounts. Use a manual retry for failed reads and keep form inputs on failed writes. Keep setup mutations behind the PWA as specified in D09.
- **Alternatives:** Use React Router loaders or add TanStack Query with account-specific cache keys.
- **Why:** These screens have finite reads and explicit writes. Route-local state handles retries and isolates account data using the layout that already owns the session boundary.
- **Learn more:** [Routing in step 04](04-pwa-foundation.md#s04-01-react-router-8-in-declarative-mode), [D09](../07-decisions.md#decision-log).

## S05-04: validate structured forms with exact decimal strings

- **Choice:** Use React Hook Form and Zod with discriminated form schemas for conditional fields. Accept a comma or dot as the decimal separator and send dot-separated strings. Compare target bounds as scaled integers at the contract's 12 decimal places. Validate structured inputs in Spanish and leave authorization, effective dates, version conflicts and business rules to the API.
- **Alternatives:** Browser-only validation, floating-point form values, or a second copy of the server's domain engine.
- **Why:** The forms can identify the field to fix without losing decimal precision. The server still validates commands from every caller.
- **Learn more:** [Forms in the PWA architecture](../03-architecture.md#pwa), [Plan targets and scoring](../02-domain-and-scoring.md#plan-versions-and-targets).

## S05-05: edit the latest version and preserve slot identity

- **Choice:** Plan shows the currently effective version and links to all versions, including scheduled ones. Copy the latest version into a new draft so it follows the end of the version timeline. Let the API assign an effective date when the field is blank. Start new plans with the five product slots and preserve the slot key when a label, time or requirement changes. Generate stable keys for added slots and derive position from form order.
- **Alternatives:** Copy only the active version, require a date for every write, or derive keys from editable labels.
- **Why:** A pending scheduled version can contain later edits. Existing slot keys keep the two variants and subsequent versions aligned through renames.
- **Learn more:** [Effective dates and slot identity](02-accounts-plans-equivalences.md#s02-08-append-only-effective-plan-dates), [Default slots](../02-domain-and-scoring.md#plan-versions-and-targets).

## S05-06: distinguish pending, not prescribed and explicit zero

- **Choice:** A target can be pending, not prescribed, or a range with a positive weight. Omit pending keys on submit, send `null` for not prescribed and send both zero bounds for a zero limit. The editor states that the API reads saved missing keys as not prescribed. New ranges default to weight 1, and earlier versions retain the stored weight when copied.
- **Alternatives:** Use zero as the empty default, store a PWA-only pending flag, or require completing every target before the first save.
- **Why:** The setup form can show which data is still being entered. The current API persists prescribed rows and expands missing rows to `null` on reads. Zero remains a prescribed range through the round trip.
- **Learn more:** [Server storage of slot targets](02-accounts-plans-equivalences.md#s02-09-versioned-slots-and-exact-targets), [FR-02](../01-product.md#setup).

## S05-07: resolve calendar overrides through the server

- **Choice:** Save the named weekdays independently from a date override. A date can explicitly pick training or rest or clear its override with `null`. Resolve the date again after saving the weekly pattern. If the API requests confirmation, show its before-and-after block facts and send `re_evaluate: true` only after confirmation. When clearing an override, check the saved weekly pattern again before confirming that preview.
- **Alternatives:** Make the PWA recalculate comparisons, send confirmation up front, or require meal navigation to finish an override.
- **Why:** The weekly pattern and day snapshot can diverge. The API previews the snapshot change and applies the override and resulting revisions in one transaction.
- **Learn more:** [Re-evaluation in step 03](03-meals.md#s03-13-day-snapshot-and-explicit-re-evaluation), [Calendar resolution in step 02](02-accounts-plans-equivalences.md#s02-10-calendar-resolution-and-re-evaluation-seam).

## S05-08: keep the catalog searchable and versions inspectable

- **Choice:** Put the submitted search and block filter in the URL. Use the lexical endpoint when there's text and filter the active list by a positive block amount when only a block is selected. Browse archived entries separately. Route each version to its own detail view, copy the latest revision into the editor and submit its `base_revision`. Confirm archiving and keep the version history accessible afterward.
- **Alternatives:** Search every entry in JavaScript, update a revision in place, or remove archived entries and their detail routes.
- **Why:** The API's lexical ranking stays authoritative. Version routes support deep links, and the base revision lets the API reject concurrent edits.
- **Learn more:** [Immutable equivalence revisions](02-accounts-plans-equivalences.md#s02-12-immutable-equivalence-revisions-and-pinned-recipes), [FR-03](../01-product.md#setup).

## S05-09: model reference quantities, aliases and recipe inputs directly

- **Choice:** Use a shared CHO amount with a choice of input code, `CHO` or `VEG_C`. Submit that code for server normalization. Direct entries send a block vector, where blank means unknown and explicit zero means absent. Recipe entries send ingredient version IDs, quantities in each pinned reference unit and optional oil information. A catalog picker offers available versions and shows their reference quantity. The ID field retains historical pins. Show household fields only for household units. Nutrient entries are opt-in and carry an amount or explicit unknown plus a source.
- **Alternatives:** Normalize aliases in the PWA, allow two carbohydrate inputs, pin the latest ingredient by catalog ID, or ask users to edit JSON.
- **Why:** The form reflects the API's mutually exclusive composition modes. Per-version quantities and a single carbohydrate input keep the command unambiguous.
- **Learn more:** [Equivalence rules and VEG_C](../02-domain-and-scoring.md#equivalences), [Reference quantities](02-accounts-plans-equivalences.md#s02-12-immutable-equivalence-revisions-and-pinned-recipes).

## S05-10: save profile preferences together

- **Choice:** Load and replace the profile through one form for IANA time zone, locale and units. Show the server's time zone rejection next to the input. Keep the PWA copy in es-AR.
- **Alternatives:** Save per field, limit time zones to Argentina, or translate the interface from the profile locale.
- **Why:** The endpoint expects a full profile. Stored preferences support server date handling and future display formatting, while M1 has one interface locale.
- **Learn more:** [Profile defaults](02-accounts-plans-equivalences.md#s02-07-profile-and-local-dates), [Product audience](../01-product.md#first-user-and-goals).

## S05-11: native controls and route-level tests

- **Choice:** Use native labeled date, time, select, checkbox and disclosure controls with the existing UI styles. Stack fields at narrow widths, group related targets and ingredients with fieldsets, focus route headings and describe field errors. Announce loading, saving and failures. Test the rendered routes and forms with Vitest, Testing Library and mocked fetch, including cookie and CSRF options, payload distinctions, historical routes and session expiry.
- **Alternatives:** Use a wide target matrix, custom picker controls, or test only the pure schemas.
- **Why:** Native controls give the setup forms keyboard and mobile input behavior. Rendering through the router exercises validation, navigation and the generated transport together.
- **Learn more:** [Accessibility requirements](../01-product.md#accessibility), [Test approach in step 04](04-pwa-foundation.md#s04-08-test-the-session-boundary-and-production-output).

## Left for later steps

- Meal logging, the day screen, history, the full production sign-in flow and profile restrictions.
- Persist a pending target as a distinct server state if it must survive saving. The current backend stores either a prescribed range or no prescription.
- Add permanent end-to-end setup tests and check the author's phone with a screen reader. Reflow and keyboard checks in desktop Chromium cover only part of the accessibility acceptance.
