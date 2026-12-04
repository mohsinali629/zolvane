# Project Status — Zolvane

_Last updated: 2026-12-02 (Phase 5)_

## Current phase

**Phase 5 — CLI, packaging & deployment: implemented and verified.**
The wheel now bundles the built frontend automatically (hatch build
hook), `zolvane run` is hardened (`--reload`, `--open`,
`--proxy-headers`, env defaults, `--workers` refusing anything but
`1`), a `GET /health` liveness endpoint exists, deployment guides
cover direct runs, nginx, systemd and Docker, and a CI packaging job
installs the wheel and serves the examples with no Node present. All
Phase 1–4 tests keep passing (194 passed). Remaining open items
carried from Phase 2: a real-browser end-to-end run (no browser in
the development environment); the Dockerfile is **unverified** (no
Docker in the environment); and pushing to GitHub (a separate step —
Phases 2–5 are prepared locally, not yet pushed).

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
  **pushed Phases 1–4** (head `372a2b9`; the two connector-blocked
  files `.github/workflows/ci.yml` and `frontend/package-lock.json`
  were uploaded manually by the maintainer on 2026-12-02 and verified
  byte-for-byte — CI is now live). Phase 5 is prepared locally and not
  yet pushed.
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
- **Phase 4 interactivity & state (ADR 0007)** — additive extensions to
  frozen v1 (counter/greeting/gallery examples run unmodified;
  protocol-1 behaviour byte-identical):
  - **Patch protocol (protocol 2, opt-in):** session creation accepts
    `"protocol": 2`; a recursive id-matched tree differ
    (`zolvane.differ`) produces `update_props` (changed props only) /
    `replace` / `insert` / `remove` ops, and the server replies with a
    patch only when it encodes smaller than the tree reply — otherwise
    (including sibling reorders and root changes) it falls back to the
    full tree. The frontend applies patches to its local tree copy
    (`applyPatch`, vitest-covered for every op incl. nested children).
    **Measured budget:** on a 322-node tree where one text node
    changes, the patch reply is **110 bytes** vs **31,364 bytes** for
    the full-tree reply — **0.35%** of the tree size (Phase 4 budget:
    ≤ 10%), enforced by an automated test.
  - **Forms & validation:** `page.form(on_submit=...)` +
    `page.submit_button(...)`; `validate=` on text_input / textarea /
    number_input / select plus the `zolvane.validators` module
    (`required`, `min_length`, `max_length`, `email`, `number_range`),
    exported as `ui.validators`. Submit stores the collected values,
    validates server-side, and calls `on_submit` only when all fields
    pass; errors attach as node `error` props and render under the
    field (`aria-invalid`, `role="alert"`); a later `change`
    re-validates the edited field.
  - **File upload:** `page.file_upload(...)` → in-memory
    `UploadedFile` (`name`/`size`/`content_type`/`read()`/`text()`);
    multipart POST `/api/sessions/{id}/upload` enforced against the
    render-time spec (size → 413, accept list → 400, unknown session →
    404); bytes are held in session memory — never persisted or
    written to a path by the framework (the multipart transport may
    transiently spool large parts to a temp file while parsing) — and
    drop with the session; the follow-up `change` event flows through
    normal dispatch.
    (`python-multipart` added as a runtime dependency.)
  - **Streaming & handler kinds:** dispatch is async
    (`dispatch_event_async`; the sync `dispatch_event` remains as a
    compatibility wrapper). Coroutine handlers are awaited. Generator
    handlers (`page.button(..., on_click=gen, stream_into="key")`)
    run in a background task — the sync generator executes in a worker
    thread so it never blocks the event loop — appending chunks to the
    session's stream buffer and publishing them on the SSE channel
    `GET /api/sessions/{id}/events` (`event: stream` with
    `{"key", "chunk", "text"}`), finishing with a re-render +
    `event: refresh`. `page.stream_output(key)` renders the buffer,
    so streamed text survives reconnects. Async generator handlers are
    rejected with a clear dispatch error.
  - **Deferred Phase 3 components:** `page.tab_group()`/`page.tab()`
    (active index in session framework state; inactive tabs sink-built
    for id stability), `page.sidebar()` (frontend shell splits it
    into an `<aside>` beside the main column), `page.dataframe(...)`
    (server-side sort + pagination on `table` semantics; state keyed
    by element id — no leakage across dataframes or sessions, tested).
  - **Built-in charts:** `page.chart("bar"|"line", data)` — minimal,
    dependency-free inline SVG with `role="img"`, an aria-label data
    summary and a visually hidden data table; data validated
    server-side (non-empty, finite numeric values).
  - **Loading state (frontend-only):** a clicked button is disabled
    with `aria-busy` and a spinner while its reply is outstanding.
  - **Examples:** `examples/streaming.py` (fake AI generator, word by
    word), `examples/form.py` (validated signup), `examples/upload.py`
    (text-file upload preview) — all driven live in verification.
- **Phase 4 independent-review fixes** (verdict: APPROVE WITH FIXES,
  one Blocker — all items implemented and regression-tested):
  - **B1 (Blocker):** the differ now builds id→parent maps for both
    trees; an element that moved to a *different parent* falls back
    to a full tree instead of being diffed in place (which corrupted
    the client's tree).
  - **S6:** duplicate ids *anywhere* in a tree (not just among
    siblings) fall back to a full tree.
  - **S1:** the upload "never touches disk" claim was false above
    ~1 MB (Starlette's multipart parser spools large parts to a temp
    file) — reworded everywhere to the accurate claim: bytes are held
    in session memory and never persisted or written to a path *by
    the framework*; the transport may transiently spool.
  - **S2:** upload size is enforced in two layers — a Content-Length
    pre-check (element `max_bytes` + 64 KB multipart overhead) rejects
    oversize bodies *before* parsing; the post-read check remains the
    backstop for chunked bodies.
  - **S3:** `accept=` is documented as a hint-level check (filename
    extension + client-asserted content type, no content sniffing —
    not a security boundary), and `UploadedFile.name` as
    attacker-controlled metadata that must never be used as a
    filesystem path unsanitised.
  - **S4:** a streaming generator that raises now publishes an SSE
    `error` event (`{"key", "message"}`, generic — no traceback)
    before the closing `refresh`; the frontend shows it in the error
    banner, the partial buffer is not treated as final, and the
    session stays usable.
  - **S5:** change-validation is gated as documented — a field's
    validator runs on `change` only once the field has been validated
    before (an error state, or a submit attempt on its form, tracked
    per session). Before any submit attempt, changing a field
    produces no validation error.
  - **Nit:** session-creation `protocol` must be exactly the int 1
    or 2 — `2.0` and `True` are now rejected with 400.
- **Phase 5 CLI, packaging & deployment (ADR 0008)** — additive;
  no frozen v1 behaviour changed:
  - **Wheel bundles the frontend:** a hatchling custom build hook
    (`hatch_build.py`, wheel-target only) runs `npm ci && npm run
    build` at wheel-build time and force-includes the result as
    `zolvane/static` in the wheel — or reuses a pre-staged
    `src/zolvane/static/` (the multi-stage Dockerfile stages the
    frontend there). The server already looked for packaged
    `static/` first, so no server change was needed. Measured:
    **wheel 124,593 B** (frontend JS 243.52 kB / CSS 12.97 kB /
    `index.html` 0.41 kB); **sdist ≈185 kB** (89 files).
  - **Phase 5 review fixes:** the build hook now validates a
    pre-staged or freshly built frontend before force-including it
    (`index.html` + `assets/` + every local `src`/`href` must
    resolve) and fails the wheel build loudly on an incomplete
    staging; the Docker image runs as a dedicated non-root `zolvane`
    user. Docker remains unverified.
  - **Loud failure:** a wheel build with no Node/npm (and no
    pre-staged frontend) fails with a clear `RuntimeError` and no
    wheel is produced; a failed frontend build fails the build the
    same way. The sdist builds without Node (it carries the frontend
    source, the lockfile and `hatch_build.py`), and a wheel built
    from the sdist still builds and bundles the frontend. (Found
    empirically: copying the built files into `src/zolvane/static/`
    inside the hook does *not* work — hatchling has already
    enumerated the package files — so the hook uses
    `build_data["force_include"]`.)
  - **Hardened `zolvane run`:** `--reload` (uvicorn reloader via the
    `zolvane.cli:_reload_app` factory, which re-loads the app file
    on every reload — verified live: an edit to the app file changed
    the served heading), `--open`, `--proxy-headers`, `ZOLVANE_HOST`
    / `ZOLVANE_PORT` env defaults, `--workers` refusing anything but
    `1` with a clear error, port-in-use refused before starting
    (exit 1), `zolvane --version` (`zolvane 0.1.0.dev0`).
  - **`GET /health`** returns `{"status": "ok"}` — a liveness check
    for proxies, systemd and Docker; it answers even without a built
    frontend and says nothing about session health.
  - **Deployment guides:** `docs/DEPLOYMENT.md` (direct run, nginx
    with WebSocket upgrade + unbuffered SSE + 3600 s read timeout,
    systemd unit, health check, the single-worker limitation stated
    plainly, auth/rate-limiting in front) and a multi-stage
    `Dockerfile` + `docker-compose.yml`. **The Docker files are
    unverified** — no Docker is available in the development
    environment — and CI deliberately has no Docker job until they
    are verified.
  - **CI packaging job:** builds the wheel, installs it in a fresh
    venv and runs the packaging tests with Node removed from the
    server process's PATH (the tests assert Node is genuinely
    unreachable there).

## Test status

Verified locally on 2026-12-02 (Python 3.12.3, Node v24.22.1, npm 10.9.4):

| Check | Command | Result |
| ----- | ------- | ------ |
| Python tests | `pytest` | ✅ **194 passed, 6 skipped** (181 Phase 1–4 + 13 new Phase 5 CLI/health/e2e tests; the 6 skipped are the gated packaging tests, run separately) |
| Packaging tests | `ZOLVANE_PACKAGING_TESTS=1 pytest tests/packaging` | ✅ **6 passed** (wheel contains frontend; wheel build without Node fails loudly; incomplete pre-staged frontend fails loudly; sdist builds without Node and carries frontend source; wheel built from sdist contains frontend; headline no-Node wheel install serves counter + greeting) |
| Lint | `ruff check src tests examples` | ✅ all checks passed |
| Format | `ruff format --check src tests examples` | ✅ all files formatted |
| Type check | `mypy src` (strict) | ✅ no issues in 7 source files |
| Build | `python -m build` | ✅ wheel + sdist built (`zolvane-0.1.0.dev0-py3-none-any.whl`, `.tar.gz`) |
| Frontend types | `npx tsc --noEmit` (strict) | ✅ OK |
| Frontend tests | `npx vitest run` | ✅ **33 passed** (15 Phase 1–3 + 9 patch/applyStreamText + 9 Phase 4 renderer) |
| Frontend build | `npx vite build` | ✅ built (`dist/index.html` + JS 243.52 kB / CSS 12.97 kB) |
| Frontend lint | `npx eslint .` | ✅ exit 0 |
| Wheel build | `python -m build` | ✅ wheel 124,593 B + sdist ≈185 kB (89 files); wheel contains `zolvane/static/index.html` + JS/CSS assets; no staging dir left in the checkout |
| No-Node install (headline) | fresh venv, `pip install <wheel>`, `zolvane run` with Node removed from PATH | ✅ counter + greeting serve the real frontend (bundle `/assets/` present, placeholder absent); WebSocket click → `Count: 1`; `node --version` fails in that environment (verified) |
| Wheel build w/o Node | `python -m build --wheel` with Node removed from PATH | ✅ fails with clear `RuntimeError: Zolvane wheel build requires Node.js (>= 20) and npm...`; no wheel produced |
| sdist w/o Node | `python -m build --sdist` with Node removed from PATH | ✅ succeeds; contains `hatch_build.py`, `frontend/package.json`, `frontend/package-lock.json`; no `zolvane/static` leak |
| Wheel from sdist | unpack sdist, `python -m build --wheel` | ✅ contains `zolvane/static/index.html` + JS/CSS assets |
| CLI `--reload` | real server, edit app file | ✅ serves, then picks up the edit (heading changes `Version one` → `Version two`) without a restart |
| CLI port-in-use | second server on the same port | ✅ exits 1 with "already in use" |
| CLI `--workers 2` / `--version` | `main([...])` | ✅ exit 2 with "not supported" / prints `zolvane 0.1.0.dev0` |
| Health check | `GET /health` | ✅ 200 `{"status": "ok"}` |
| Patch budget | differ test on a 322-node tree, one text change | ✅ patch reply **110 B** vs tree reply **31,364 B** = **0.35%** (budget ≤ 10%) |
| Live check (a) | `zolvane run examples/streaming.py` + httpx SSE + real WebSocket | ✅ subscribed to `/events`, clicked Generate: all 22 `stream` events arrived in order with the accumulated `text` growing word by word, then a `refresh` event; the final `GET tree` stream_output text equals the full answer |
| Live check (b) | `zolvane run examples/form.py` + real WebSocket | ✅ invalid submit → reply tree carried `error` on exactly the name and email nodes, `effects: []` and no summary (on_submit NOT called); corrected submit → success toast effect and the `Welcome, Ada! (ada@example.com), age 18.` summary |
| Live check (c) | `zolvane run examples/upload.py` + httpx multipart POST | ✅ 200 with metadata; the tree shows `notes.txt — 20 bytes (text/plain)` and the server-side preview `First characters: 'hello zolvane upload'` — i.e. the Python-side `UploadedFile` bytes match what was sent |
| Live check (d) | `zolvane run examples/counter.py`, protocol 2 vs 1 | ✅ protocol-2 click reply is `{"type": "patch"}` with a single `update_props` op (`Count: 1`); protocol-1 (default) click reply is still a full `tree` |
| Live check (e) | review-fix e2e: a generator yielding 2 chunks then raising, driven over real SSE + WebSocket | ✅ both `stream` events arrived, then one `error` event (`{"key", "message"}`, generic — no exception text anywhere in the payloads), then `refresh`; a subsequent click dispatched normally (`Count: 1`) — the session survived the failed stream |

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

Phase 4 test inventory: unit — the differ (every op kind, nested
inserts, replace on prop-key change, reorder/theme fallbacks, and the
measured ≤10% patch-size budget on a 322-node tree), every validator,
form submit (invalid → errors on the right fields + handler not
called; valid → handler called + errors cleared; change-after-failure
re-validation; coercion failure as field error; submit to a
non-submit element; submit_button outside a form), tabs (only the
active tab renders; values/ids survive switching), dataframe (sort
toggle asc/desc, pagination, no state leakage across two dataframes
or two sessions), chart validation (bad kind, empty/non-finite/bool/
string values), stream_output buffers, the file_upload return model,
async handlers awaited, async-generator and sync-dispatch generator
errors; integration (TestClient + WS) — protocol 1 unchanged,
protocol 2 patch replies that rebuild the exact server tree under a
client-side applier, patch→tree fallback when a patch is not smaller,
invalid protocol 400, the form round-trip over the wire, upload
round-trip / 413 oversize / 404 unknown session / 400 wrong element
and wrong type / change-without-upload error, SSE 404 for unknown
sessions and a 200 event-stream for known ones; real-server e2e —
the four live checks in the table above; frontend — `applyPatch`
(every op, nested children, root inserts, input not mutated) and
`applyStreamText`, form submit DOM value collection, field-error
rendering (`role="alert"` + `aria-invalid`), tab headers/panels,
dataframe header buttons + pager, chart SVG accessibility + hidden
data table, stream_output, sidebar layout split, file-upload
rendering, and the busy button state.

Phase 4 review-fix regression tests (14 new): unit
(`tests/unit/test_phase4_review_fixes.py`) — cross-parent moves
(top-level→card, card→top-level, card→card) fall back, duplicate ids
under different parents / in nested sibling lists fall back, a
same-parent nested change still patches, change-before-submit
produces no validation error, change-after-failed-submit clears and
re-adds errors, change-after-successful-submit re-validates;
integration — `protocol` 2.0/True rejected with 400, the upload
Content-Length pre-check (413 for a small file padded by a huge form
field, proving rejection happens before parsing; 413 without the
query parameter; a normal upload via the query-parameter path still
succeeds); real-server e2e — a generator that yields two chunks then
raises publishes the SSE `error` event after the stream events (no
exception text in any event payload) and the session keeps
dispatching afterwards.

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

- **Builders still re-render the whole page per event** — Phase 4's
  patching is a transport optimisation (protocol 2, opt-in), not a
  change to the execution model: handler registries are rebuilt per
  render, and protocol-1 sessions still receive full trees. The
  differ falls back to a full tree for structural cases it does not
  handle (sibling reorders, root theme/type changes, prop key sets
  changing on container nodes it cannot express, duplicate ids).
- **In-process sessions only** → single-worker deployment; sessions expire
  after 30 idle minutes and are **not persisted** across restarts.
- **Sessions are bearer capabilities** — whoever holds a session id owns
  that session (its state, inputs and handlers); there is no additional
  authentication in v1. Session creation is **unauthenticated and
  uncapped**: anyone who can reach the server can create sessions. A
  creation cap / rate limiting is on the Phase 6 hardening list; until
  then, production deployments need their own auth and rate limiting in
  front (see docs/ARCHITECTURE.md, "Security posture").
- **Docker is unverified:** the multi-stage `Dockerfile` and
  `docker-compose.yml` (Phase 5) have never been built or run — no
  Docker binary exists in the development environment. They are
  reviewed-but-unrun examples; build the image and run the counter
  example in it before relying on them. CI has no Docker job until
  the Dockerfile is verified.
- The styled UI requires a built frontend: an installed wheel bundles
  it (Phase 5), but an editable install without a frontend build
  still serves the explanatory placeholder page at `/` (the API
  still works) until `npm run build` is run in `frontend/`.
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
- **Streaming completion is a tree re-fetch, not a patch:** when a
  generator finishes, SSE subscribers get a `refresh` event and the
  frontend re-fetches the whole tree (deliberate simplicity — ADR
  0007). Stream buffers are per-session server state and are lost
  with the session; a second click on a generator button appends to
  the same buffer (there is no clear/reset API yet).
- **Uploads are memory-resident and bounded per element** by
  `max_bytes` (default 5 MB), but there is no per-session total
  upload quota yet; the session-creation cap / rate limiting from the
  security posture below remains Phase 6 work.
- **Stream buffers are unbounded and generator tasks are not
  cancellable:** a stream's accumulated text grows without a cap for
  as long as its generator runs, and once started a generator task
  runs to completion (or failure) — disconnecting the client does
  not stop it. Buffer caps and task cancellation are Phase 6
  hardening items.
- **Idle SSE connections postpone session expiry:** the events
  channel's ~15 s keep-alive touches the session, so a session with
  an open (even idle) SSE connection does not expire. This is known
  behaviour; Phase 6 hardening will revisit whether keep-alives
  should count as activity.
- **Forms:** one `validate=` callable per field (chain manually for
  several checks); cross-field validation is app code in `on_submit`
  (which cannot itself attach field errors in this version — it can
  only toast/state-message). File inputs inside a form are not part
  of the submit `values` (uploads travel via the upload endpoint).
- Built-in charts are intentionally minimal (bar/line, no axes
  labels, legends or tooltips); richer charting is a later phase.
- The public API is **frozen as v1** (ADR 0005) with the additive
  Phase 3 extensions recorded in ADR 0006; changes to frozen
  signatures/semantics need a new ADR.
- The name has not had legal/trademark clearance yet.

## Next actions

1. Browser E2E test once a browser/Playwright is available (also closes
   the visual both-themes / responsive-layout verification honestly).
2. Push Phase 5 to `mohsinali629/zolvane` (separate step).
3. Verify the Dockerfile: build the image and run the counter example
   in it on a machine with Docker, then add the CI Docker job.
4. Phase 6: quality, security, accessibility, performance (full test
   matrix, threat review, a11y audit incl. modal focus trap, session
   creation cap / rate limiting, measured benchmarks).

Note: `/tmp` in this development environment is a small (512 MB)
tmpfs. Packaging tests create venvs and isolated build environments,
so run them with `TMPDIR` pointed at a roomier disk (see
`tests/README.md`).
