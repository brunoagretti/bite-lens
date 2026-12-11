# Step 04: PWA foundation

Milestone M1. Install metadata, private navigation, development sign-in and the UI and API foundations for step 05.

## S04-01: React Router 8 in declarative mode

- **Choice:** `BrowserRouter` on the Vite SPA, with a session gate, a private layout, a public sign-in route and a private catch-all. Spanish paths group equivalences under Plan and history and settings under Más. Sign-in resumes the original path, query and fragment.
- **Alternatives:** Data Mode loaders and actions, Framework Mode, hash routing.
- **Why:** The API is separate and the current routes only need navigation and shared session state. URL paths support deep links. The eventual static host must send `index.html` for application routes and route `/auth`, `/api` and `/health` to the API.
- **Learn more:** [React Router modes](https://reactrouter.com/start/modes), [SPA fallback](https://vite.dev/guide/static-deploy.html).

## S04-02: Tailwind 4 and locally owned shadcn components

- **Choice:** Use Tailwind's Vite plugin and `@/` via Vite and TypeScript paths. Copy the New York v4 components from the official shadcn registry and configure `components.json` for future additions. Keep Radix behavior for dialogs, selects and checkboxes. Use Sonner's system theme directly.
- **Alternatives:** A packaged component library, handwritten interactive primitives, a theme provider for manual switching.
- **Why:** The project can adapt component source for size, keyboard behavior and Spanish labels without maintaining its own interaction primitives. Semantic CSS tokens and the system preference cover both palettes without client persistence.
- **Learn more:** [Tailwind Vite integration](https://tailwindcss.com/docs/installation/using-vite), [shadcn Vite setup](https://ui.shadcn.com/docs/installation/vite), [Radix accessibility](https://www.radix-ui.com/primitives/docs/overview/accessibility), [Sonner](https://sonner.emilkowal.ski/).

## S04-03: Mobile navigation, focus and copy

- **Choice:** Four bottom tabs put Registrar one tap away. The header, scrollable main region and nav occupy separate grid rows with safe-area insets. Use visible focus outlines, a skip link, focused route headings, `aria-current`, live statuses and at least 44 CSS pixel targets for primary controls. Keep React UI strings in `src/strings.ts` and the HTML language in `index.html`.
- **Alternatives:** Put logging under Hoy, float the navigation above the content, or add an i18n runtime.
- **Why:** Stable nav and labels support scanning at narrow widths. The separate scroll region keeps the nav from covering focused controls. One es-AR locale needs a string module and voseo.
- **Learn more:** [WCAG 2.2 quick reference](https://www.w3.org/WAI/WCAG22/quickref/), [React Router accessibility](https://reactrouter.com/how-to/accessibility), [CSS safe areas](https://developer.mozilla.org/en-US/docs/Web/CSS/env).

## S04-04: Same-origin fetch and typed errors

- **Choice:** Proxy `/auth` as well as the existing API and health routes. The fetch wrapper uses `credentials: 'same-origin'` and `cache: 'no-store'`, rejects redirects and other origins, and attaches the applicable in-memory token as `X-CSRF-Token` on mutations. Parse the error envelope as `ApiError`, preserving the status, code, fields and request ID.
- **Alternatives:** Cross-origin API calls, a client-managed cookie or tokens in browser storage, an HTTP client package.
- **Why:** The BFF owns the HttpOnly cookie. Keeping credentials on one origin and responses out of the browser HTTP cache follows the security design. Status remains usable when an upstream error has an empty or non-JSON body.
- **Learn more:** [Fetch request options](https://developer.mozilla.org/en-US/docs/Web/API/RequestInit), [OWASP CSRF Prevention Cheat Sheet](https://cheatsheetseries.owasp.org/cheatsheets/Cross-Site_Request_Forgery_Prevention_Cheat_Sheet.html).

## S04-05: Session state and development sign-in

- **Choice:** Bootstrap with `GET /auth/session` and keep only the account ID and CSRF token in React state. A 401 is signed out. Network or server failures show a retry. Development sign-in validates the handle with React Hook Form and Zod, fetches a short-lived login token from `GET /auth/csrf`, sends it with `POST /auth/dev-login`, and re-reads the session to confirm the cookie. Vite's development branch is the only importer of the adapter. Logout sends CSRF and clears the session and private component state when the API returns success or 401. A failed logout keeps the current session and offers a retry.
- **Alternatives:** Trust the login response alone, render the private layout optimistically, or add TanStack Query now.
- **Why:** A successful login POST can still be followed by a blocked cookie. The login challenge matches the backend's CSRF contract for unauthenticated mutations. Re-reading checks the session the browser will actually use. There are no feature queries yet, so React Context and unmounting the account-keyed layout cover the current client state.
- **Learn more:** [React Context](https://react.dev/reference/react/useContext), [Vite mode constants](https://vite.dev/guide/env-and-mode.html#built-in-constants), [React Hook Form resolvers](https://github.com/react-hook-form/resolvers).

## S04-06: Stage the generated API client for step 05

- **Choice:** `pnpm generate:api` reads `../../contracts/openapi.json` from the web workspace and writes the ignored `src/api/schema.generated.ts`. The pnpm workspace package `tooling/openapi` isolates the generator's TypeScript 5 AST dependency from the application's TypeScript 7 compiler. Install `openapi-fetch` now and wire the runtime client once the current schema lands.
- **Alternatives:** Generate against the v0.2 reference, downgrade the application compiler, or track generated TypeScript in Git.
- **Why:** The session surface can be implemented from the agreed contract while the backend publishes the replacement schema. Keeping the generator and both compilers in the same lockfile preserves the seven-day release-age policy and reproducibility.
- **Learn more:** [openapi-typescript CLI](https://openapi-ts.dev/cli), [openapi-fetch middleware](https://openapi-ts.dev/openapi-fetch/middleware-auth), [pnpm workspaces](https://pnpm.io/workspaces).

## S04-07: Manifest, icon and online-only operation

- **Choice:** Use `/` as the manifest ID, start URL and scope. Serve a standalone manifest, an Apple touch icon and an original SVG showing a plate with blocks. Rasterize it with `@resvg/resvg-js` 2.6.2 using `new Resvg(svg, { fitTo: { mode: 'width', value: size } }).render().asPng()` for 180, 192 and 512 px. The artwork fits within the central 80% diameter safe area, with a full-bleed background for masking. Register no service worker.
- **Alternatives:** Separate maskable artwork, browser-side SVG icons only, or a worker that caches the versioned public shell.
- **Why:** PNGs cover home-screen icon formats, and a single source keeps the sizes in sync. Platform-provided installation can be used where supported. D14 keeps the app online-only and removes any need for a runtime cache.
- **Learn more:** [MDN manifest reference](https://developer.mozilla.org/en-US/docs/Web/Progressive_web_apps/Manifest), [web.dev maskable icons](https://web.dev/articles/maskable-icon), [resvg-js](https://github.com/thx/resvg-js).

## S04-08: Test the session boundary and production output

- **Choice:** Use Vitest and Testing Library with MemoryRouter and mocked fetch for protected navigation, loading, retry, logout, login and error handling. The existing web job runs an artifact check after the build for manifest and icon output and the absence of the development adapter.
- **Alternatives:** Start browser automation in step 04, or inspect the build by hand.
- **Why:** The backend work can progress independently while the client tests its HTTP and routing boundaries. The CI artifact check verifies Vite's compile-time branch against the emitted files.
- **Learn more:** [Testing Library principles](https://testing-library.com/docs/guiding-principles/), [Vitest environments](https://vitest.dev/guide/environment.html).

## Left for later steps

- Step 05 implements the meal screens and runs `pnpm generate:api` against the FastAPI contract. Import the generated `paths` into `createClient<paths>` from `openapi-fetch`. Reuse `CSRF_HEADER`, same-origin credentials and the error parser in the generated client's transport or middleware. On authenticated API 401s, invalidate the provider session and preserve the active draft in memory for the same account. If remote query caching is introduced, cancel and clear queries on expiry, logout and account changes.
- Once the FastAPI exporter is available, CI should export the schema, compare it with `contracts/openapi.json` and fail on drift. Then generate the ignored TypeScript file before typecheck and build. Type checking the feature calls against fresh types catches client and contract mismatches without a second checked-in schema.
- Full-stack tests with the cookie and CSRF flow, mobile browser installation, 320 px and 200% zoom checks, and keyboard and screen reader review belong with the real meal flows. The after-first-meal install guidance and OIDC sign-in come with those milestones.
