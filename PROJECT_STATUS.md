# Project Status — Zolvane

_Last updated: 2026-12-01 (Phase 2)_

## Current phase

**Phase 2 — Core runtime vertical slice: implemented and verified.**
The runtime slice (server, sessions, WebSocket events, React renderer,
CLI, two examples) works end to end. The public API has been through its
DX review and is now **frozen as v1** (ADR 0005, including the review
fixes below). The one remaining Phase 2 acceptance item is a real-browser
end-to-end run, which is still outstanding — no browser is available in
the development environment (see Test status).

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
  connector limits). The Phase 2 runtime below is prepared locally and
  not yet pushed.
- **Phase 1 foundation files** — governance docs, `pyproject.toml`
  (hatchling, `src/` layout), CLI stub, React/TS/Vite frontend scaffold with
  design tokens, smoke tests, CI workflow, architecture docs, ADRs 0001–0004.
- **Independent review** — APPROVE WITH FIXES; every builder claim was
  reproduced by the reviewer in clean environments. Fixes applied before the
  first push: `uvicorn[standard]` (WebSocket support for Phase 2), narrowed
  `.gitignore` secret patterns (no longer able to swallow legitimate files
  such as `src/zolvane/secrets.py`), eslint step added to the CI frontend
  job, FastAPI wording corrected in ARCHITECTURE.md / ADR 0001 (Starlette is
  the backend; FastAPI is not a dependency), PEP 639 SPDX license field,
  eslint `dist` ignore, frontend `engines` (Node ≥ 20).
- **Phase 2 runtime** — `zolvane.App` / `zolvane.Page` API (`heading`,
  `text`, `button`, `text_input`, `page.state`); `SessionStore` with
  secure random ids and idle expiry; Starlette server
  (`POST /api/sessions`, `GET /api/sessions/{id}/tree`, WebSocket events,
  full-tree re-render, structured error replies that never leak
  tracebacks); React frontend renderer with reconnect/backoff and tree
  restore; working `zolvane run app.py` CLI; `examples/counter.py` and
  `examples/greeting.py`. Protocol documented as built in
  docs/ARCHITECTURE.md.
- **API v1 freeze (ADR 0005)** — independent DX review returned *freeze
  with changes*; all fixes applied: `Page.title()` renamed to
  `Page.heading()` (no alias — the freeze is what makes the rename
  final); duplicate page registration now raises `ValueError`; the
  zombie-WebSocket bug (an open connection dispatching events after its
  session expired) is fixed by re-validating the session on every
  message, with a regression test; the counter example's handler now
  reads/writes `page.state` inside the handler; the `text_input`
  docstring states that change events fire on blur/Enter.

## Test status

Verified locally on 2026-12-01 (Python 3.12.3, Node v24.22.1, npm 10.9.4):

| Check | Command | Result |
| ----- | ------- | ------ |
| Python tests | `pytest` | ✅ **54 passed** (unit + integration + real-server e2e; includes the duplicate-registration guard test and the zombie-WebSocket regression test) |
| Lint | `ruff check src tests` | ✅ all checks passed |
| Format | `ruff format --check src tests` | ✅ 14 files already formatted |
| Type check | `mypy src` (strict) | ✅ no issues in 5 source files |
| Build | `python -m build` | ✅ wheel + sdist built (`zolvane-0.1.0.dev0-py3-none-any.whl`, `.tar.gz`) |
| Frontend types | `npx tsc --noEmit` (strict) | ✅ OK |
| Frontend tests | `npx vitest run` | ✅ **5 passed** (1 App smoke + 4 renderer, incl. DOM click/change dispatch) |
| Frontend build | `npx vite build` | ✅ built (`dist/index.html` + JS/CSS assets) |
| Frontend lint | `npx eslint .` | ✅ exit 0 |
| Live demo | `zolvane run examples/counter.py` + curl + WebSocket script | ✅ `/` 200 (built frontend), session created at "Count: 0", WS clicks returned "Count: 1" then "Count: 2", malformed message answered with an error reply, `GET .../tree` showed "Count: 2" |
| Phase 1 checks (for reference) | see git history | ✅ all passed at Phase 1 (pytest 2, vitest 1) |

Test inventory (Phase 2): unit — tree building/serialisation, stable ids,
duplicate page registration guard, SessionStore isolation/expiry,
message validation, CLI loader;
integration (Starlette TestClient) — session creation, click round trip,
**session isolation** (events in session A provably leave session B
unchanged), text-input change round trip, unknown session, malformed
messages, handler exceptions, expired-session WebSocket rejection
(zombie-connection regression), SPA fallback; e2e — a real uvicorn server
in a subprocess driven over real HTTP + WebSocket.

**Browser E2E: NOT run.** No browser or Playwright is installed in the
development environment, so no real-browser click test exists yet. The
frontend behaviour is covered by jsdom renderer tests and the protocol by
the real-server test; a browser test remains an open Phase 2/6 item and
must not be claimed until it actually runs.

Notes: pytest emits a `StarletteDeprecationWarning` about `httpx` with
`starlette.testclient` (cosmetic; the suite passes). The sandbox's
`*_proxy` environment variables intercept loopback traffic, so the e2e
test deliberately uses `trust_env=False` / `proxy=None` for its clients.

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
- **Session expiry vs. open WebSockets — FIXED.** Previously an open
  WebSocket could keep dispatching events after its session expired
  (the session was only checked at connect time). The server now
  re-validates the session on every message and closes the connection
  with an error reply once the session is gone; a regression test
  (`test_websocket_cannot_dispatch_after_session_expiry`) covers it.
- The styled UI requires the frontend to be built (`frontend/dist`);
  without a build, `/` serves an explanatory placeholder page (the API
  still works). Bundling the built frontend into the wheel is Phase 5.
- Text input `change` events fire on blur/Enter in the browser, not per
  keystroke.
- Only four element types exist (`heading`, `text`, `button`,
  `text_input`); the component library is Phase 3.
- **Element identity is positional** in v1: ids are call-order indices,
  so conditional elements can shift an interactive element's id (and the
  value/handlers bound to it). An optional `key=` parameter is the
  scheduled remedy (Phase 3) — see ADR 0005.
- The public API is **frozen as v1** (ADR 0005); changes to the frozen
  signatures/semantics need a new ADR.
- The name has not had legal/trademark clearance yet.

## Next actions

1. Browser E2E test once a browser/Playwright is available.
2. Push Phase 2 to `mohsinali629/zolvane` (separate step), and complete
   the two pending Phase 1 manual uploads (CI workflow, package-lock).
3. Phase 3: design system completion + core component library (including
   the optional `key=` parameter from ADR 0005).
