# Step 02: accounts, plans and equivalences

Milestones M0 and M1. This step implements D08, D21, D22 and D24 for the setup API. The [generated contract](../../contracts/openapi.json) lists the routes, and the [backend README](../../backend/README.md#development-sign-in) describes local sign-in and seeding.

## S02-01: transport-independent use cases

- **Choice:** each setup module has typed SQLAlchemy models, Pydantic commands and views, and synchronous services. REST routes resolve an account and pass it and a request-scoped SQLAlchemy session to the service. Each use case owns one transaction. Session resolution completes its own read transaction first.
- **Alternatives:** commit at the end of each HTTP request, or implement use cases directly in routers.
- **Why:** the future MCP entrypoint needs the same validated arguments, ownership rules and commit boundary without running HTTP. Returning views also keeps lazy ORM reads out of serialization.
- **Learn more:** [SQLAlchemy transactions](https://docs.sqlalchemy.org/en/20/orm/session_transaction.html), [FastAPI dependencies with yield](https://fastapi.tiangolo.com/tutorial/dependencies/dependencies-with-yield/).

## S02-02: account-scoped rows and references

- **Choice:** use UUIDs, scoped selects and composite foreign keys on owned child rows. The account comes from the authenticated principal. Child references include the parent account, even when the parent's ID is globally unique.
- **Alternatives:** rely on ID uniqueness or add row-level security in this step.
- **Why:** application scoping makes a foreign resource indistinguishable from a missing one. The database also rejects a cross-account reference if a future call path misses a check.
- **Learn more:** [PostgreSQL foreign keys](https://www.postgresql.org/docs/18/ddl-constraints.html#DDL-CONSTRAINTS-FK).

## S02-03: opaque browser sessions

- **Choice:** mint 32 random bytes per sign-in and store the token's SHA-256 digest, expiry and revocation time. The default lifetime is 24 hours. Re-signing in revokes the previous browser token, logout revokes the current one, and a disabled account cannot use an existing session. Serve session and profile data with `Cache-Control: no-store`.
- **Alternatives:** signed stateless tokens or storing plaintext session identifiers.
- **Why:** sessions need immediate revocation and a database leak should yield no usable browser credentials. Random session identifiers have enough entropy to use a fast digest for lookup.
- **Learn more:** [OWASP session management](https://cheatsheetseries.owasp.org/cheatsheets/Session_Management_Cheat_Sheet.html), [Python secrets](https://docs.python.org/3/library/secrets.html).

## S02-04: development identity and loopback cookies

- **Choice:** default to production. Only development and test mount the handle-based sign-in adapter, and production also rejects sessions tied to the reserved `dev:` subject namespace. Local Compose selects development explicitly. HTTPS uses `__Host-bitelens_session` with `Secure`, `HttpOnly`, `Path=/` and `SameSite=Lax`. Development and test on loopback HTTP use a separate host-only cookie name.
- **Alternatives:** require local TLS or relax the attributes of the production cookie.
- **Why:** the HTTP fallback supports the existing loopback development stack. Separating the cookie names keeps the production cookie's guarantees and the identity namespaces keep local users separate from future OIDC identities.
- **Learn more:** [MDN Set-Cookie and cookie prefixes](https://developer.mozilla.org/en-US/docs/Web/HTTP/Reference/Headers/Set-Cookie#cookie_prefixes), [FastAPI metadata and docs URLs](https://fastapi.tiangolo.com/tutorial/metadata/).

## S02-05: explicit CSRF and exact origins

- **Choice:** require an allowed browser origin and `X-CSRF-Token` for each mutation. `GET /auth/csrf` sets a ten-minute HttpOnly bootstrap cookie in development. Login exchanges its derived CSRF token for a distinct session CSRF token. Both header values are domain-separated HMACs keyed by their associated opaque cookies.
- **Alternatives:** exempt dev login from CSRF or store an independent CSRF secret per session.
- **Why:** sign-in changes browser identity, so it needs a pre-session guard. The cookie-bound token lets the browser keep the session credential HttpOnly and fetch the header value after a reload. The configured origin must match exactly, including the port.
- **Learn more:** [OWASP CSRF prevention](https://cheatsheetseries.owasp.org/cheatsheets/Cross-Site_Request_Forgery_Prevention_Cheat_Sheet.html), [Python hmac](https://docs.python.org/3/library/hmac.html).

## S02-06: private error and audit metadata

- **Choice:** generate request UUIDs at the API boundary and return them in `X-Request-ID` and the error envelope. Validation returns field paths and error types. Write services can attach an audit record in the same transaction using the HTTP method, route template, account, UTC time and affected UUIDs.
- **Alternatives:** echo Pydantic's default validation details or write audit events after committing a change.
- **Why:** request IDs correlate errors without echoing submitted values. Route templates omit user-supplied path values. A rollback also rolls back its audit record.
- **Learn more:** [FastAPI error handlers](https://fastapi.tiangolo.com/tutorial/handling-errors/), [SQLAlchemy transactions](https://docs.sqlalchemy.org/en/20/orm/session_transaction.html).

## S02-07: profile and local dates

- **Choice:** default to `es-AR`, the `America/Argentina/Buenos_Aires` IANA zone and metric display units. Update the profile with a full `PUT`. The profile's time zone determines local today, and each plan revision snapshots that zone. Explicit catalog units remain part of each reference quantity.
- **Alternatives:** store UTC offsets, use server-local dates or convert persisted quantities on a unit preference change.
- **Why:** IANA names retain daylight saving rules, while a profile edit should leave earlier plan dates and reference quantities intact.
- **Learn more:** [Python zoneinfo](https://docs.python.org/3/library/zoneinfo.html).

## S02-08: append-only effective plan dates

- **Choice:** keep one plan per account. A version takes effect on its inclusive start date and ends at the next version's exclusive start date. The current tail has no end. Append only after the latest start date. Lock the account while choosing the effective date and writing the version, and enforce a unique account and start date in PostgreSQL.
- **Alternatives:** store editable end dates with a PostgreSQL exclusion constraint or insert versions into an existing timeline.
- **Why:** one increasing date sequence gives non-overlapping intervals without updating earlier rows. A same-day request moves to tomorrow when the injected record check finds meals. Future meal confirmation can use the same account lock so it cannot race the check.
- **Learn more:** [PostgreSQL row locks](https://www.postgresql.org/docs/18/explicit-locking.html#LOCKING-ROWS), [PostgreSQL unique constraints](https://www.postgresql.org/docs/18/ddl-constraints.html#DDL-CONSTRAINTS-UNIQUE-CONSTRAINTS).

## S02-09: versioned slots and exact targets

- **Choice:** store version-local slot UUIDs with stable client-supplied keys, wall-clock times, required flags and unique positions. Commands carry both variants, with targets keyed by slot key and canonical block. Build intervals through the engine's `Target`. Store prescribed rows in PostgreSQL and expand absent targets to `null` when reading the version.
- **Alternatives:** global slot identities or a JSON document for the entire plan.
- **Why:** stable keys identify corresponding slots across revisions. Version-local rows keep the label, time, order and targets used by an earlier version available. A prescribed zero remains a real target row.
- **Learn more:** [PostgreSQL date and time types](https://www.postgresql.org/docs/18/datatype-datetime.html), [Pydantic model validators](https://docs.pydantic.dev/latest/concepts/validators/#model-validators).

## S02-10: calendar resolution and re-evaluation seam

- **Choice:** store a weekly list of named training days and one optional override per account and local date. The override takes precedence. A `null` variant clears it. An optional service hook receives the account, date and old and new resolved variants in the override transaction when the variant changes.
- **Alternatives:** generate a row for every date or have calendar writes edit recorded meal snapshots.
- **Why:** the weekly pattern covers ordinary dates with minimal storage. Scoped overrides capture exceptions. The hook lets the meals step enforce confirmation and write new evaluations atomically.
- **Learn more:** [Python date.weekday](https://docs.python.org/3/library/datetime.html#datetime.date.weekday), [SQLAlchemy transactions](https://docs.sqlalchemy.org/en/20/orm/session_transaction.html).

## S02-11: exact decimals at the boundary

- **Choice:** accept decimal strings and JSON integers, reject fractional JSON numbers, booleans and non-finite values, and emit decimal strings. Limit setup amounts to 14 digits before and 12 after the decimal point. Use PostgreSQL `NUMERIC` and Python `Decimal`. Pass the input vector through `normalize_vector` so `VEG_C` combines into `CHO` once and explicit `null` remains unknown.
- **Alternatives:** accept JSON floats, or store scaled integers.
- **Why:** binary floats can round before validation. The supported range leaves room for alias addition at Python's default precision, and using the same validation for REST and later MCP calls keeps both boundaries aligned.
- **Learn more:** [Python decimal](https://docs.python.org/3/library/decimal.html), [PostgreSQL numeric](https://www.postgresql.org/docs/18/datatype-numeric.html#DATATYPE-NUMERIC-DECIMAL).

## S02-12: immutable equivalence revisions and pinned recipes

- **Choice:** keep archive state on the catalog identity and keep contents append-only in revisions. A revision command needs the base revision and takes a row lock. Archive removes an entry from current results while preserving version reads. Household units require a description and mass for the reference amount. Recipes store pinned ingredient versions and quantities in those versions' reference units. The listed quantities describe the recipe's reference yield. Calculate its vector with the engine's per-ingredient scaling and addition, using extra decimal precision for intermediate ratios. Keep included and added oil markers. Optional per-100-g nutrient entries each carry a source.
- **Alternatives:** edit equivalences in place, use current ingredient IDs or accept both a direct block vector and a recipe.
- **Why:** later meals can reproduce their block vectors with the exact versions used on entry. A recipe and a direct vector are mutually exclusive, including for oil. Nutrients do not supply block values.
- **Learn more:** [PostgreSQL foreign keys](https://www.postgresql.org/docs/18/ddl-constraints.html#DDL-CONSTRAINTS-FK), [Python decimal rounding](https://docs.python.org/3/library/decimal.html#rounding-modes).

## S02-13: indexed Spanish lexical search

- **Choice:** use a stored `tsvector` with a GIN index and a Spanish text search configuration that applies `unaccent` before stemming. Weight the food name ahead of preparation. Search only current, unarchived versions for the account, optionally requiring a positive amount of a canonical block. Return up to 25 results sorted by rank, name and UUID.
- **Alternatives:** use substring search, normalize text in application code or add vector retrieval now.
- **Why:** shared query and document configuration handles inflection and accents consistently. The service and its candidate query give hybrid ranking an account-scoped starting point.
- **Learn more:** [PostgreSQL text search indexes](https://www.postgresql.org/docs/18/textsearch-tables.html), [PostgreSQL unaccent](https://www.postgresql.org/docs/18/unaccent.html).

## S02-14: migrations and savepoint-based isolation

- **Choice:** revision `0002` creates the setup schema and configures text search. Install migrations once in a throwaway database for the test run. Each database test rolls back one external transaction and gives every request its own SQLAlchemy session joined with a savepoint.
- **Alternatives:** truncate tables after each test or make service transactions conditional during testing.
- **Why:** tests exercise the same service commit and rollback paths against the migrated schema, while each test starts without another test's rows.
- **Learn more:** [SQLAlchemy external test transactions](https://docs.sqlalchemy.org/en/20/orm/session_transaction.html#joining-a-session-into-an-external-transaction-such-as-for-test-suites), [Alembic autogenerate](https://alembic.sqlalchemy.org/en/latest/autogenerate.html).

## S02-15: generated OpenAPI and synthetic seed

- **Choice:** generate the contract from a development-mode app with sorted keys and a trailing newline. Test byte-for-byte equality and remove the superseded validator and examples. Seed the reserved `synthetic-demo` account with the existing English plan and a new synthetic equivalence fixture. The seed translates fixture slot UUIDs to keys and runs the setup services in one outer transaction. A plan on the demo account makes subsequent runs skip seeding.
- **Alternatives:** hand-maintain the API schema, or seed tables directly from SQL.
- **Why:** the contract includes the local sign-in routes needed for PWA development and stays reproducible in CI. The seed exercises normal domain validation and leaves an already configured demo account alone.
- **Learn more:** [FastAPI OpenAPI generation](https://fastapi.tiangolo.com/how-to/extending-openapi/), [Python JSON encoding](https://docs.python.org/3/library/json.html).

## Left for later steps

- Meal drafts and revisions, questions, simulations and day status. Wire the plan effective-date check into meal records, wire the override hook into explicit re-evaluation, and capture the plan, variant and ingredient versions on each logged meal.
- PWA setup screens and same-origin auth proxy, MCP, worker, vector retrieval and production identity. The equivalence catalog has its own version history. Plan-level catalog snapshots can be added when meal and plan snapshot requirements are implemented together.
