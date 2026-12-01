# Project Status — Zolvane

_Last updated: 2026-12-01 (Phase 3 + independent-review fixes)_

## Current phase

**Phase 3 — Design system & core components: implemented and verified.**
The design-token system is complete for both themes, the core component
library is built on the frozen v1 API (additively — ADR 0006), and the
gallery example exercises every component interactively. The independent
Phase 3 review returned *APPROVE WITH FIXES* (one blocker); all fixes are
applied and regression-tested (see the review-fixes milestone below).
Remaining open items carried from Phase 2: a real-browser end-to-end run
(no browser in the development environment) and pushing to GitHub (a
separate step — Phase 3 below is prepared locally, not yet pushed).

## Completed milestones

- **Mode A research & planning** — competitor matrix (Streamlit, NiceGUI,
  Gradio, Shiny for Python, Reflex, Solara, Panel, Dash), architecture
  evaluation, five-name shortlist with collision checks.
- **Naming** — **Zolvane** selected by the maintainer on 2026-12-01.
  (Selection is not legal clearance: registrar, USPTO/EUIPO/WIPO register
  checks and attorney review remain outstanding before any public
  announcement.)
- **Repository inspection (Mode B §B.1)** — target repo
  `mohsinali629/zolvane` initially contained only a `README.md`
  ("# zolvane") and one initial commit on `main`. It now contains the
  **pushed Phase 1 foundation** (35 of 37 files; `.github/workflows/ci.yml`
  and `frontend/package-lock.json` still await manual upload because of
  connector limits). Phases 2–3 are prepared locally and not yet pushed.
- **Phase 1 foundation files** — governance docs, `pyproject.toml`
  (hatchling, `src/` layout), CLI stub, React/TS/Vite frontend scaffold with
  design tokens, smoke tests, CI workflow, architecture docs, ADRs 0001–0004.
- **Independent review (Phase 1)** — APPROVE WITH FIXES; all fixes applied
  before the first push (`uvicorn[standard]`, narrowed `.gitignore` secret
  patterns, CI eslint step, FastAPI wording, PEP 639 license field,
  eslint `dist` ignore, frontend `engines`).
- **Phase 2 runtime** — `zolvane.App` / `zolvane.Page` API (`heading`,
  `text`, `button`, `text_input`, `page.state`); `SessionStore` with
  secure random ids and idle expiry; Starlette server
  (`POST /api/sessions`, `GET /api/sessions/{id}/tree`, WebSocket events,
  full-tree re-render, structured error replies that never leak
  tracebacks); React frontend renderer with reconnect/backoff and tree
  restore; working `zolvane run app.py` CLI; `examples/counter.py` and
  `examples/greeting.py`.
- **API v1 freeze (ADR 0005)** — independent DX review returned *freeze
  with changes*; all fixes applied (`Page.heading()` rename, duplicate
  page registration `ValueError`, zombie-WebSocket fix with regression
  test, counter handler idiom, `text_input` commit semantics documented).
- **Phase 3 design system & components (ADR 0006)** — additive extensions
  to frozen v1 (counter/greeting examples run unmodified):
  - **`key=` element identity** on all interactive elements (id derived
    as `key-<key>`), the ADR 0005 remedy for positional-id shifts,
    proven by a headline test (conditional element inserted before a
    keyed button; its handler still fires; the unkeyed scenario documents
    the positional behaviour).
  - **Containers**: `row` / `column` / `card` / `grid(columns=1..6)` as
    context managers; tree nodes gain recursive `children`; the frontend
    renderer is recursive; rows stack and grids collapse to one column
    under 640px.
  - **Typography/display**: `heading(level=1..3)`, `badge`, `divider`,
    `metric`, `table` (dict/list rows → real `<table>`), `image` with
    required `alt`.
  - **Inputs**: `textarea`, `number_input`, `select`, `checkbox`,
    `slider`; `text_input` `placeholder`/`disabled`; `button`
    `variant`/`disabled`. Change values are strings on the wire; the
    server coerces/validates per element spec (number parsing, select
    membership, slider clamping, checkbox booleans) and rejects invalid
    values without touching the stored value.
  - **Feedback**: `page.toast(...)` one-shot effects in the reply's
    `effects` list (delivered exactly once), rendered in a dismissible
    `aria-live` toast region; `progress` (progressbar ARIA); `spinner`.
  - **Modals**: `page.modal(id, title)` container + `open_modal` /
    `close_modal` helpers; visibility is session framework state;
    `role="dialog"`/`aria-modal` rendering; close button, backdrop
    click and Escape send a `close` event.
  - **Styling hooks**: optional `classes=` / `style=` (kebab-case dict)
    on every element — components look complete with neither; no
    Tailwind classes ever required from Python.
  - **Theming**: complete `--zv-*` token sets for light and dark
    (parity + "no raw colours outside token blocks" enforced by styling
    tests); `App(theme="system"|"light"|"dark")`; built-in sun/moon
    toggle in the app shell persisting to `localStorage`.
  - **`examples/gallery.py`** — one interactive page with every
    component, driven live in verification (below).
- **Phase 3 independent-review fixes** — the review's one blocker plus
  five further findings, all fixed without changing frozen v1 behaviour:
  - **Modal id stability (blocker):** a closed modal built its children
    into the sink but consumed no positional id itself, so opening it
    shifted the ids of its children and of every following element —
    stored input values visibly migrated between inputs. The modal node
    now consumes a positional id in both states; a regression test in
    the reviewer's probe shape (Before / modal-with-Inside / After
    inputs, distinct values stored while closed) proves ids and values
    survive open → close unchanged.
  - **Non-finite numbers rejected:** `nan` / `inf` / `-inf` and
    overflowing literals (e.g. `1e999`, several-hundred-digit integers)
    are dispatch errors for `number_input` and `slider`; the stored
    value is unchanged and the session tree stays strict-JSON
    serialisable (`json.dumps(..., allow_nan=False)` tested).
  - **Disabled inputs enforced server-side:** `text_input` records
    `disabled` in its input spec; a crafted `change` event to a disabled
    input is rejected and the stored value is unchanged.
  - **`table()` row kinds:** mixing dict rows and list rows raises
    `ValueError`; ragged list rows are padded with empty strings to the
    widest row (or header) — documented in the docstring.
  - **Modal focus management:** on open, focus moves into the dialog
    (the dialog container); on close it is restored to the element that
    had focus before opening (vitest-covered). A full focus trap remains
    Phase 6 a11y scope.
  - **Toast effects cap:** at most 20 toasts may be queued per session;
    `page.toast()` calls beyond the cap are dropped silently until the
    queue drains (documented in the docstring; a handler toasting 100
    times yields exactly 20 drained effects in tests).
  - **ROADMAP honesty:** the Phase 3 header now marks tabs/sidebar and
    dataframe as deferred, matching its status note.

## Test status

Verified locally on 2026-12-01 (Python 3.12.3, Node v24.22.1, npm 10.9.4):

| Check | Command | Result |
| ----- | ------- | ------ |
| Python tests | `pytest` | ✅ **110 passed** (90 Phase 1–3 + 20 new review-fix regression tests; unit + integration + real-server e2e) |
| Lint | `ruff check src tests examples` | ✅ all checks passed |
| Format | `ruff format --check src tests examples` | ✅ all files formatted |
| Type check | `mypy src` (strict) | ✅ no issues in 5 source files |
| Build | `python -m build` | ✅ wheel + sdist built (`zolvane-0.1.0.dev0-py3-none-any.whl`, `.tar.gz`) |
| Frontend types | `npx tsc --noEmit` (strict) | ✅ OK |
| Frontend tests | `npx vitest run` | ✅ **15 passed** (14 Phase 1–3 + 1 review-fix: modal focus moves into the dialog on open and is restored on close) |
| Frontend build | `npx vite build` | ✅ built (`dist/index.html` + JS 235.11 kB / CSS 10.56 kB) |
| Frontend lint | `npx eslint .` | ✅ exit 0 |
| Live check | `zolvane run examples/gallery.py` + httpx + real WebSocket | ✅ re-run after the review fixes with the same results: session tree contained all 19 expected node types (modal correctly absent while closed) with `theme: "system"`; select change `Jupiter` updated the summary text; the success-toast click reply carried exactly `effects: [{toast, "Saved successfully.", success}]` and the next reply carried none; the open-modal click reply contained the dialog with empty effects; the `close` event removed it |

Phase 3 test inventory: unit — container nesting/tree shape, heading
levels, display elements, table normalisation, image `alt` required,
styling-hook serialisation, button variants/disabled, input defaults and
dispatch round-trips for every new input (incl. coercion, clamping and
invalid-value rejection), toast queue/drain, modal open/close state flow,
app theme validation, `key=` derivation/duplicates/validation, the
key-stability headline test and its positional counterpart, CSS token
parity/usage/no-raw-colours styling tests; integration (TestClient +
WS) — the gallery app renders every component type, select/checkbox/
number changes update state, toast effect delivered exactly once, modal
open → dialog present → close event / in-dialog close button → gone.
Review-fix regression tests (`tests/unit/test_phase3_review_fixes.py`,
20 tests) — modal-toggle id/value stability in the reviewer's probe
shape, non-finite rejection for `number_input`/`slider` (parametrised:
`nan`, `NaN`, `inf`, `-inf`, `Infinity`, `1e999`, a 400-digit integer)
with strict-JSON tree assertions, disabled-input change rejection,
`table()` mixed-row `ValueError` and ragged-row padding, and the
20-toast effects cap; plus one vitest for modal focus in/out.

**Browser E2E: still NOT run.** No browser or Playwright is installed in
the development environment. "Both themes" and "mobile + desktop
layouts" are therefore verified at the level of token-parity styling
tests, responsive CSS rules and jsdom rendering — not by a visual
browser pass. This remains an open Phase 2/3/6 item and must not be
claimed until it actually runs.

Notes: pytest emits a `StarletteDeprecationWarning` about `httpx` with
`starlette.testclient` (cosmetic; the suite passes). The sandbox's
`*_proxy` environment variables intercept loopback traffic, so live
checks use `trust_env=False` / `proxy=None` for their clients.

## Known limitations

- **Full-tree re-render on every event** — no diffing/patching yet
  (Phase 4). Handler registries are rebuilt per render.
- **In-process sessions only** → single-worker deployment; sessions expire
  after 30 idle minutes and are **not persisted** across restarts.
- **Sessions are bearer capabilities** — whoever holds a session id owns
  that session (its state, inputs and handlers); there is no additional
  authentication in v1. Session creation is **unauthenticated and
  uncapped**: anyone who can reach the server can create sessions. A
  creation cap / rate limiting is on the Phase 6 hardening list; until
  then, production deployments need their own auth and rate limiting in
  front (see docs/ARCHITECTURE.md, "Security posture").
- The styled UI requires the frontend to be built (`frontend/dist`);
  without a build, `/` serves an explanatory placeholder page (the API
  still works). Bundling the built frontend into the wheel is Phase 5.
- Text-like inputs (`text_input`, `number_input`) commit `change` on
  blur/Enter, `textarea` on blur only; `select`/`checkbox`/`slider`
  commit immediately. A slider drag therefore produces one event (and
  one full re-render) per change notification from the browser.
- **Positional element identity remains the default**: ids are call-order
  indices, so conditional elements can shift an interactive element's id
  (and the value/handlers bound to it). `key=` (Phase 3) is the remedy —
  see ADR 0005/0006.
- Elements inside a **closed modal** are built into a sink (so positional
  ids stay stable across renders — the modal node consumes an id in both
  states, so toggling never shifts ids or values) and their handlers are
  registered even though the elements are not rendered; a client that
  somehow learned such an element id could dispatch to it. The ids are
  not exposed in the tree while the modal is closed, but the registry
  does not yet distinguish rendered from sink-built elements.
- **Modal focus management is partial**: focus moves into the dialog on
  open and is restored to the previously focused element on close, but
  there is no full focus trap yet — that is Phase 6 a11y scope.
- No tabs/sidebar components yet (deferred from the original Phase 3
  list; layout primitives cover MVP layouts — tabs are a Phase 4
  candidate). No dataframe component (Phase 3 listed `table`/
  `dataframe`; `table` covers plain data display for now).
- The public API is **frozen as v1** (ADR 0005) with the additive
  Phase 3 extensions recorded in ADR 0006; changes to frozen
  signatures/semantics need a new ADR.
- The name has not had legal/trademark clearance yet.

## Next actions

1. Browser E2E test once a browser/Playwright is available (also closes
   the visual both-themes / responsive-layout verification honestly).
2. Push Phases 2–3 to `mohsinali629/zolvane` (separate step), and complete
   the two pending Phase 1 manual uploads (CI workflow, package-lock).
3. Phase 4: interactivity & state (fine-grained reactivity, forms &
   validation, file upload, SSE streaming, charts).
