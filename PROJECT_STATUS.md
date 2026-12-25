# Project Status — Zolvane

_Last updated: 2026-12-25 (0.1.0b8 prepared for PyPI — M4 components radio/switch/menu, independent-review PASS; 0.1.0b7 on PyPI until upload; desktop real window verified on Windows 2026-12-25 by maintainer smoke, macOS/Linux unverified)_

## Current phase

**Phase 10 — Quality gates & documentation: built and verified
locally** (2026-12-09). Phase 9 was pushed and its CI run is
fully green (all 7 jobs, including the pip-audit `security` job).
Phase 10 delivered: (1) a **coverage gate** — `pytest-cov` in the
dev extras, `[tool.coverage]` config in `pyproject.toml`, and
`cli.py` coverage raised from **68% to 100%** with 13 new tests
(the serve paths with `uvicorn.run` stubbed, the `--reload`
factory, the browser-opener poll loop, the `__main__` guard, the
loader's no-loader branch), taking the measured total from
**88% to 91%**; the CI gate is `--cov-fail-under=90` (one point
of headroom under the measured floor) and passes locally;
(2) **README fixes** — the Quickstart's "not on PyPI" warning now
precedes the install commands, with checkout-based install
routes, and the development setup lists
`ruff format --check src tests` as CI enforces; (3)
**`.env.example`** documenting `ZOLVANE_HOST` / `ZOLVANE_PORT`;
(4) **CI preparations in `.github/workflows/ci.yml`** — all
`actions/*` references pinned to commit SHAs (resolved from the
GitHub API: checkout v4.4.0, setup-python v5.6.0, setup-node
v4.4.0) and two new jobs prepared: `browser` (Playwright/Chromium
smoke against the packaged wheel; script
`tests/browser/smoke_counter.py`) and `docker` (image build +
`/health` smoke). The frozen v1 API is untouched. Verification:
**286 passed, 6 skipped** on both Python 3.12 and CPython
3.10.22; packaging tests not re-run in this phase (no packaging
changes; the gated suite last ran green at Phase 9); vitest 49
passed; ruff/format/mypy strict clean; wheel built
(141,213 B) with `pytest-cov` present only in the dev extras.
(The Phase 10 follow-up below re-ran everything after the
staged-frontend fix: 286 passed, 7 skipped; packaging 7 passed;
wheel unchanged at 141,213 B.)
Stated plainly: **the ci.yml changes are prepared locally and
take effect only when the maintainer uploads the file** —
workflow files cannot be pushed by the automation. (First-run
outcome, recorded in the Phase 10 follow-up milestone below: the
`browser` job went green; the `docker` job failed on a real
staged-frontend wheel-build bug, since fixed — and the follow-up
CI run on the fixed head (2026-12-09) was fully green across all
six jobs, so the Dockerfile is verified and its UNVERIFIED label
is retired.)
**Phase 11 — release track: beta prep complete** (2026-12-09;
see the Phase 11 milestone below). The version is bumped to
`0.1.0b1`, the CHANGELOG's Unreleased content moved under
`## [0.1.0b1] - 2026-12-09`, release artifacts are built and
verified, and the full battery is green. **`0.1.0b1` is
published on TestPyPI** (2026-12-09,
https://test.pypi.org/project/zolvane/0.1.0b1/) and a fresh-venv
install from TestPyPI passed the serve smoke (Node unreachable:
`/health` OK, real frontend at `/`). **PyPI has not been
uploaded** — it awaits a second, separate maintainer go-ahead.
**Batch A — release credibility** (2026-12-12, after the expert
panel re-review scored the beta 8.5/10 and flagged the README as
contradicting the beta status; see the Batch A milestone below):
version bumped to **`0.1.0b2`**; README/docs truth pass (working
TestPyPI install command first, limitations describe the real
beta); classifier `2 - Pre-Alpha` → `4 - Beta`; both test-suite
warnings eliminated (plus a tarfile warning in the packaging
tests); dev extras migrated `httpx` → `httpx2`; **Python 3.14
verified** (full suite green on CPython 3.14.10, all dependencies
from wheels) with a prepared ci.yml (3.14 matrix entry + packaging
job httpx2 fix) awaiting the maintainer's upload. **b2 is prepared
and verified locally, not published**: TestPyPI still serves b1,
PyPI still pending. No functional changes in b2 (docs, metadata,
test-suite and a coverage-pragma comment only).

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
  ("# zolvane") and one initial commit on `main`. It now contains
  **all pushed phases through Phase 9** (Phase 9 pushed 2026-12-08,
  head `50a260d`, with the full CI matrix green including the
  pip-audit security job; the two connector-blocked files
  `.github/workflows/ci.yml` and `frontend/package-lock.json`
  were uploaded manually by the maintainer and verified
  byte-for-byte — CI has been live since 2026-12-02).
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
- **Phase 6 quality, security, accessibility, performance (ADR 0009)**
  — additive to frozen v1 (the only API addition is four optional
  keyword-only `App(...)` limits; all examples run unmodified):
  - **Resource caps (server-enforced):** `max_sessions=1000`
    (`POST /api/sessions` → 503 at the cap; `SessionStore.live_count()`
    reaps expired sessions before counting), `max_upload_bytes_per_
    session=50_000_000` (an upload crossing the session's total held
    upload bytes → 413; replacing a file frees its old bytes),
    `max_stream_chars=1_000_000` (the crossing chunk is truncated to
    the cap and the stream ends with the SSE `error` event),
    `max_concurrent_streams=4` (extra stream starts refused with an
    SSE `error` event). Invalid limit values raise at `App(...)`
    construction.
  - **Security headers:** an ASGI middleware on `create_app` sets
    `X-Content-Type-Options: nosniff`, `Referrer-Policy: no-referrer`
    and a Content-Security-Policy on every HTTP response
    (`default-src 'self'`; `script-src 'self'` — no inline scripts;
    `style-src 'self' 'unsafe-inline'` for React style attributes;
    `img-src 'self' data:`; `connect-src 'self'`; `object-src 'none'`;
    `base-uri 'self'`; `frame-ancestors 'self'`; `form-action
    'self'`). The suite drives the app with the headers present, and
    a live check fetched the page, boot script, JS and CSS and
    completed a WebSocket round-trip under them.
  - **WebSocket origin check:** a handshake whose `Origin` header is
    present and does not match `Host` is closed with code 1008
    before accept; a missing `Origin` (non-browser clients) is
    allowed.
  - **SSE keep-alives are not activity:** the `/events` keep-alive
    comment no longer touches the session, so an idle SSE connection
    no longer postpones session expiry forever.
  - **Threat model:** `docs/THREAT_MODEL.md` — assets, actors, trust
    boundaries (app-author Python is trusted code; Zolvane is not a
    sandbox), the bearer-session model and its consequences,
    threats→mitigations, deployer responsibilities (authentication,
    TLS, network rate limiting), known limitations. No security
    theatre.
  - **Accessibility:** full modal focus trap (Tab/Shift+Tab cycle;
    only the topmost modal answers Escape — previously one press
    closed every open modal); error toasts render `role="alert"`
    (assertive), info/success stay `role="status"`; an external
    `theme-init.js` boot script sets `data-theme` before first paint
    (external, so the CSP needs no inline-script exception);
    `prefers-reduced-motion` disables the spinner animation and the
    progress-bar transition; metric deltas are coloured by sign
    (positive success / negative danger / zero-or-label neutral);
    `styleFor` passes CSS custom properties through verbatim and
    ignores non-string values; the DraftInput Enter-commit + blur
    double-fire is deduped.
  - **Computed WCAG contrast check:** `tests/unit/test_contrast.py`
    parses the token values from `index.css` and asserts ≥ 4.5:1 for
    25 text pairs in both themes (21 originally; the Phase 6 review
    fixes added the four metric-delta direction pairs). Exactly one
    pair failed (light warning badge text, 4.02:1);
    `--zv-color-warning` was darkened `#b25e09` → `#9c5206` and now
    measures 4.98:1. All 50 pair/theme values pass (light
    4.57–17.76, dark 4.78–16.43); the full table is in ADR 0009.
  - **Measured performance:** `benchmarks/benchmark.py` against a
    real server (gallery example), two full runs on 2026-12-04:
    session creation mean 1.83/1.91 ms; WS round-trip ~1 ms for both
    protocols (protocol 2's win is payload size, not latency);
    50 sessions × 5 clicks → 636/601 clicks/s, mean click latency
    19.7/17.8 ms; memory ≈ 25.8/25.7 KB of tracemalloc-traced state
    per gallery session. Method, environment (shared sandbox) and
    honest reading in `docs/PERFORMANCE.md`. Nothing was
    embarrassingly slow; no optimisation was bundled in.
  - **CI:** an explicit contrast-check step and a benchmark smoke
    step (tiny parameters; asserts completion only — no timing
    thresholds, with the reason in a YAML comment).
- **Independent review (Phase 6)** — APPROVE WITH FIXES, no blocker;
  all fixes applied and re-verified on 2026-12-05:
  - **Malformed `Origin` no longer crashes the WS handshake:** an
    Origin that `urlsplit` cannot parse (e.g. `http://[::1`) raised
    `ValueError` out of `websocket_endpoint`; it is now treated as a
    mismatch and the handshake is refused cleanly (close 1008 before
    accept). Regression test in
    `tests/integration/test_phase6_security.py` plus a real-server
    probe (handshake refused; zero tracebacks in the server log).
  - **Capped-stream event consistency:** the stream-cap branch's
    final `stream` event published the full untruncated `chunk`
    alongside the truncated `text`; it now publishes only the chunk
    portion that survived truncation, so `{key, chunk, text}` stays
    consistent.
  - **Failed initial render frees its cap slot:** `create_session`
    discards the just-created session when the first render raises,
    instead of leaving it to hold a `max_sessions` slot until idle
    expiry (its id is never returned to the client).
  - **Contrast check guards metric deltas:** the four metric-delta
    direction pairs (success/danger on `--zv-color-surface` and
    `--zv-color-surface-raised`) joined the computed check — 25
    pairs × 2 themes, all ≥ 4.5:1 (the new pairs measure 5.04–5.43
    in light, 5.45–7.87 in dark).
  - **`theme-init.js` comment** now references `src/theme.tsx`
    (was `src/theme.ts`).
- **Phase 7 documentation & examples (ADR 0010)** — docs and
  examples only; no framework code changed, frozen v1 untouched:
  - **User guide** (`docs/GUIDE.md`): installation (wheel/source,
    Python ≥ 3.10, no Node to run apps), the counter quickstart,
    and the core concepts — apps/pages, the re-render execution
    model and the patch protocol in plain terms, per-session
    state, the input return-value model with the commit-semantics
    table, handler kinds, positional identity and the `key=`
    remedy, layout/components, styling hooks and theming, forms &
    validation, uploads (with the hint-level `accept=` and
    untrusted-name warnings), streaming (with its current limits),
    feedback, running/deploying, and the honest limits section.
  - **API reference** (`docs/API.md`): every public name — the
    `App` constructor with all six parameters (incl. the Phase 6
    caps), `app.page`/`builder_for`/`render`/`paths`, `page.state`,
    all 33 public `Page` methods with signatures, parameters and
    returns, `UploadedFile`, `zolvane.validators` (all five
    factories + the `Validator` alias), and `__version__`.
  - **Tutorials** (`docs/TUTORIALS.md`): (1) an interactive
    dashboard in four steps (metrics → dataframe → charts →
    sidebar filters); (2) a streaming chat app in three steps
    (fixed stream → prompt input → transcript). Every step is a
    complete runnable app.
  - **Example gallery:** four new examples — `dashboard.py`
    (sidebar filters driving metrics with a computed delta, a
    dataframe and both chart kinds), `ai_chat.py` (chat UI;
    keyword-matched canned replies streamed word by word; a fresh
    stream key per exchange — see the limitations note below),
    `admin.py` (tab group: users dataframe with status editing and
    a modal-confirmed delete; a validated settings form),
    `education.py` (four-question quiz: progress bar, scoring,
    per-question feedback). `examples/README.md` is a gallery index
    (one line + concepts + run instructions per example). The six
    existing examples are unchanged and still pass.
  - **Docs accuracy tests (ADR 0010):** `tests/unit/test_docs.py`
    introspects the public surface and fails if any name is
    missing from `API.md`; extracts every `python` block from
    GUIDE.md/TUTORIALS.md, compiles all of them, and executes the
    ones that construct an `App` (asserting an `App` results);
    `tests/integration/test_examples.py` loads every
    `examples/*.py` through the CLI loader and asserts a non-empty
    initial tree over the real session endpoint.
  - **README** rewritten: features reflect Phases 2–7 (incl. the
    corrected reactivity wording — builders re-render server-side;
    protocol 2 patches are the wire optimisation), quickstart
    matches the guide, links to all docs, and an honest limitations
    section (single worker, bearer sessions, browser E2E not run,
    Docker unverified, not on PyPI). The only badge is the CI
    badge (CI exists); no PyPI badge — not published.
  - **Docs index** (`docs/README.md`) linking GUIDE/API/
    TUTORIALS/ARCHITECTURE/DEPLOYMENT/PERFORMANCE/THREAT_MODEL/
    DECISIONS/ROADMAP and this status file.
- **Independent review (Phase 7)** — APPROVE WITH FIXES, no blocker;
  the API reference was verified error-free. All fixes applied and
  re-verified on 2026-12-05:
  - **ai_chat keyword matching is whole-word:** `canned_reply`
    matched keywords as substrings, so "Which planet…?", "What do
    they think…?" and "…architecture" all wrongly returned the
    greeting. The prompt is now tokenised and every branch (greeting,
    streaming, pricing) matches whole words. Regression tests in
    `tests/integration/test_examples.py` cover the three probe
    sentences, real greetings, and the other branches; a live
    re-check against real uvicorn confirmed the planet question
    streams the echo reply (not the greeting) and "hello" still
    streams the greeting.
  - **Empty chat sends toast instead of streaming:** in
    `examples/ai_chat.py` and Tutorial 2 (Steps 2–3), an empty send
    streamed the "Type a message…" warning into the reply buffer and
    the next real answer appended after it. The Send handler is now
    chosen at render time — an empty prompt registers a plain
    handler that shows the warning as a toast; no stream key is
    consumed. Covered by an integration test (toast effect, empty
    stream region) and the live re-check (zero stream events on the
    empty send; the following real answer starts clean).
  - **Guarantee prose aligned with the tests:** the GUIDE and
    TUTORIALS headers and ADR 0010 described the docs tests as
    executing the complete apps / making snippets "copy-paste
    runnable by construction". The tests in fact check API
    completeness by name presence, execute App-building blocks at
    module level only (builders/handlers are not invoked), and
    compile the rest; the prose now says exactly that, matching ADR
    0010's "deliberately structural, not semantic".
  - **API.md `page.table` clause corrected:** the header comes from
    the first row's keys — keys appearing only in later rows are
    dropped, missing keys render as empty cells.
- **First full CI run (2026-12-05, on the Phase 7 push)** — five of
  six jobs green (Python 3.11, 3.12, 3.13, Frontend, Packaging);
  the Python 3.10 job failed exactly one test
  (`test_sse_known_session_opens_an_event_stream`,
  `asyncio.exceptions.TimeoutError`; 229 passed there). Root cause:
  the SSE keep-alive handler caught the builtin `TimeoutError`, but
  on Python 3.10 `asyncio.wait_for` raises `asyncio.TimeoutError`,
  a distinct class until the 3.11 unification. Fixed by catching
  `asyncio.TimeoutError` (alias of the builtin from 3.11 on). The
  fix's CI run then hung in the 3.10 job: with the stream correctly
  staying open, Starlette 1.7's test transport (the version
  resolved for Python 3.10) blocks forever entering
  `TestClient.stream` over an infinite SSE response. Reproduced
  locally after installing CPython 3.10.22; the single affected
  test now drives a real uvicorn server (the app was never at
  fault — the real-server e2e tests pass on 3.10). Full suite on
  3.10.22: 230 passed + 6 skipped in ~22 s; 3.12 unchanged.
  **Final confirmation (2026-12-05): CI on the fix commit is fully
  green — all six jobs successful (Python 3.10 in 1 m, 3.11, 3.12,
  3.13, Frontend, Packaging).** (Note: the fix commit's first CI
  run, #503, never started — GitHub blocked all jobs over an
  account billing/spending-limit issue; that was unrelated to the
  code, and the repository has since been made public.)
  - **Guide wording:** "Treat session URLs like credentials" —
    session ids live in `sessionStorage`, not URLs; the text now
    gives the accurate bearer-capability statement.
  - **README limitations** gained the two gaps the guide already
    disclosed: no stream-buffer reset API, and no radio-group
    component.
  - **Sdist size quoted approximately** (the gzip layer drifts a
    few bytes between builds, so the test-status table quotes it as
    ≈256.4 kB after this fix round; the wheel figure there is
    exact).
- **Phase 8 confirmed-fix batch (2026-12-07)** — the five bugs
  confirmed by the external expert panel review, each independently
  reproduced against this tree first (probe: a page whose tree
  contains only `el-0`, dispatching the closed modal's button
  `el-2` over direct dispatch executed its handler):
  - **Fix 1 (High) — dispatch is limited to the rendered tree:**
    `dispatch_event_async` now raises `DispatchError` for any
    registered element id absent from the session's current tree
    (new `_rendered_ids()` walk in `server.py`). Covers closed
    modals and inactive tabs (both sink-built). Id consumption is
    deliberately unchanged — a closed modal still consumes its
    positional id, so the Phase 3 id-stability property holds; the
    one existing test that planted a value in a closed modal's
    input *via dispatch* (`test_modal_toggle_keeps_input_ids_and_values`)
    was restructured to plant it while the modal is open — its
    id/value-stability assertions are unchanged, and a real client
    could never have sent that event (it cannot see the input).
    `docs/THREAT_MODEL.md`: the gap moved from "Known limitations"
    to the mitigations table.
  - **Fix 2 — `_port_in_use()` address family:** `AF_INET6` when
    the host contains a colon, else `AF_INET` (IPv6 hosts always
    reported "in use" on a free port).
  - **Fix 3 — table header union:** `_normalize_table` derives the
    header from the union of dict-row keys in first-seen order;
    explicit `columns` still win; missing keys still produce the
    same `None` empty cell. `docs/API.md` corrected (it documented
    the dropping behaviour).
  - **Fix 4 — dataframe `None` last both ways:** `Page.dataframe`
    partitions `None`-valued rows out before sorting and appends
    them after, in original relative order; the mixed-type
    `_sort_key` ordering for present values is untouched.
  - **Fix 5 — hygiene:** `pydantic` removed from dependencies
    (declared, never imported); `starlette>=0.37,<2`;
    `asyncio_default_fixture_loop_scope = "function"` pinned in
    the pytest config (the deprecation warning no longer fires);
    `Cache-Control: no-store` added by the security-headers
    middleware for `/api/` paths only (static assets stay
    cacheable); `.github/dependabot.yml` added (weekly pip / npm /
    github-actions). **Follow-up for the repo owner:** a pip-audit
    CI job is still pending — `.github/workflows/ci.yml` cannot be
    pushed through the connector, so the owner must add that job
    manually (same route as previous workflow updates).
  - **Fix 1 extension — submit payloads (verification round,
    2026-12-07):** the independent static review noted that the
    tree check guards the dispatched element but not the field ids
    inside a submit payload; a dynamic probe confirmed it — a form
    field inside a closed modal is registered as a form field, and
    a crafted submit stored its value (`session.inputs`) and let
    the builder see it in `on_submit`, and its validator could
    block a legitimate submit. `_dispatch_submit` now filters the
    form's fields to those present in the rendered tree at both
    stages (store/validate), silently ignoring hidden fields'
    payload values. Three regression tests cover: crafted value
    not stored, hidden validator not blocking, and the same field
    storing normally once its modal is open.
  - **Tests:** 16 new — `tests/unit/test_phase8_fixes.py` (15:
    closed-modal button/input rejection, open-modal dispatch,
    inactive-tab rejection + activation, free/bound port checks
    for IPv4 and IPv6, table header union/order/explicit-columns,
    dataframe `None`-last for numbers and strings, and the three
    submit-payload tests above) and one
    integration test for `Cache-Control: no-store` in
    `tests/integration/test_phase6_security.py`. All four
    behavioural probes re-run after the fixes: hidden dispatch
    rejected (handler not run), `_port_in_use("::", free)` now
    `False`, table header `['a', 'b']` with body
    `[[1, None], [2, 99]]`, dataframe descending now
    `[2, 1, None]`. An independent verification pass (separate
    from the builder) re-ran the full battery — both Pythons,
    packaging, build, lint/typecheck — and its own probes,
    including live-server counter and gallery modal flows.

- **Phase 9 hardening batch (2026-12-08)** — the panel review's
  static-only findings, each addressed test-first (failing test
  against the pre-fix code, then the fix):
  - **Per-session lock:** `Session.lock` (`asyncio.Lock`);
    `dispatch_event_async` and `run_stream`'s completion render
    hold it. Pre-fix probe: two concurrent dispatches on one
    session interleaved (`['enter', 'enter', 'exit', 'exit']`);
    post-fix strictly serial. The lock is never held while a
    generator runs (only around the completion render), and the
    upload/create render sections needed no lock (no `await`
    inside their mutation sections — recorded in code comments).
  - **Upload early abort:** the body is counted at the ASGI
    receive level (`_receive_with_limit`); crossing the cap raises
    into the form parser and the request is refused 413 without
    consuming the rest. Pre-fix drip-feed evidence: all 61 chunks
    of a 120 KB chunked body were pulled before the 413; post-fix
    the 413 arrives mid-body.
  - **Bounded queues + WS cap:** SSE subscriber queues and the
    stream producer queue bounded at 1000 (producer additionally
    backpressured by a semaphore; a non-consuming SSE subscriber
    is dropped and its stream ends so the client re-syncs);
    WebSocket messages over 1 MiB get an error reply + 1009
    close. A 5,000-chunk stream still arrives complete and in
    order.
  - **Per-client cap + HTTP Origin:** `App(max_sessions_per_client
    =100)` enforced in `create_session` by direct peer address
    (503, "per-client" message; expired sessions reap first);
    `_origin_matches_host` shared by the WS handshake, session
    creation and uploads (mismatch → 403, missing → allowed,
    malformed → clean 403).
  - **Frontend:** path-aware restore (`zv-session-path` stored
    alongside the id); slider coalescing (draft state + ≤1 send
    per 100 ms + release flush, final value exactly once);
    busy ids as a FIFO-matched set (a reply ends only the oldest
    outstanding send; socket close clears all); modal trap effect
    keyed on `[nodeId, send]` so re-renders can't reshuffle the
    open-modal stack.
  - **CLI + select:** `load_app` removes a failed module from
    `sys.modules` and fails loudly on multiple distinct `App`
    instances (same instance under two names still counts as one;
    `app` attribute still wins); `select()`'s stale-value reset
    moved to `_add_input`'s `sanitize` hook on the real allocated
    id — `_peek_id` remains only for `dataframe`'s read-only state
    keying. Behaviour pinned by regression tests (persistence,
    keyed conditional insertion, reset permanence).
  - **Tests:** 26 new Python tests — `tests/unit/
    test_phase9_concurrency.py` (4), `tests/integration/
    test_phase9_hardening.py` (15), `tests/unit/test_cli_load.py`
    (+4), `tests/unit/test_phase9_select.py` (3) — and 5 new
    vitest cases in `frontend/src/phase9.test.tsx` (restore ×2,
    busy set, slider, modal stack).
  - **Review fix S1 (post-review):** the synchronous
    `dispatch_event` wrapper hung forever if the session lock was
    held on another thread's event loop (reproduced with a probe:
    the call never returned, even after the holder released). The
    wrapper now checks `session.lock.locked()` and raises
    `DispatchError` immediately in that case; the constraint is
    documented in its docstring and at the `Session.lock`
    definition. Regression test added to
    `test_phase9_concurrency.py` (now 5 tests); totals after the
    fix: **273 passed, 6 skipped** on both Python 3.12 and
    CPython 3.10.22.

- **Phase 10 quality gates & documentation (2026-12-09)** —
  coverage gate, README honesty fixes, `.env.example`, and CI
  preparations (SHA pinning + browser/docker jobs):
  - **Coverage:** baseline reproduced before changes (total 88%,
    1,507 statements / 174 missed; `cli.py` weakest at 68% —
    40 missed: the serve block, the `--reload` factory, the
    browser-opener poll loop, the loader's no-loader branch, the
    `__main__` guard). 13 new tests in `tests/unit/test_cli.py`
    (+12) and `tests/unit/test_cli_load.py` (+1) cover those paths
    with `uvicorn.run` stubbed and the opener's thread/clock/socket
    faked, so no real server or browser is involved. After:
    **`cli.py` 100%**, total **91%** (134 missed). `pytest-cov`
    added to the dev extras; `[tool.coverage.run]` /
    `[tool.coverage.report]` added to `pyproject.toml`; the CI
    test step becomes `pytest --cov=zolvane --cov-fail-under=90`
    (measured floor 91.11%, one point of headroom), verified
    passing locally on Python 3.12. The plain `pytest` run is
    unchanged in shape: **286 passed, 6 skipped** on both
    Pythons.
  - **README:** Quickstart warning moved before the install
    commands (checkout routes: build the wheel, or
    `pip install -e ".[dev]"`); development setup gained
    `ruff format --check src tests`.
  - **`.env.example`:** `ZOLVANE_HOST` / `ZOLVANE_PORT` with
    defaults, flag precedence, and the internal
    `ZOLVANE_RELOAD_APP_FILE` noted as not user-set.
  - **ci.yml (prepared; owner upload required):** actions pinned
    by SHA — `actions/checkout@11d5960a…` (v4.4.0),
    `actions/setup-python@a26af69b…` (v5.6.0),
    `actions/setup-node@49933ea5…` (v4.4.0), each resolved from
    the GitHub API tags endpoint with the moving major tag
    cross-checked to point at the same commit; new `browser`
    job (build wheel → install into a clean venv → serve
    `examples/counter.py` → Chromium via Playwright runs
    `tests/browser/smoke_counter.py`, which asserts the Counter
    heading, clicks Increment and waits for `Count: 1` with
    polling expects, never fixed sleeps) and new `docker` job
    (`docker build`, container polled on `/health` for ~30 s,
    logs dumped on failure). The YAML parses; jobs are now
    python / frontend / packaging / security / browser / docker.
    **Neither new job has run yet** — first run pending the
    ci.yml upload.

- **Phase 10 follow-up — staged-frontend wheel build fix
  (2026-12-09):** the maintainer uploaded the Phase 10 ci.yml and
  its first run split the two new jobs: `browser` went **green**
  (first real-browser verification), while `docker` **failed** in
  `pip install .` — the Dockerfile's staged-frontend path was
  broken. Root cause: the Python stage stages the built frontend
  at `src/zolvane/static/` and the build hook force-includes it,
  but hatchling's package enumeration follows `.gitignore`, and
  the Dockerfile's COPY set contains neither `.git` nor
  `.gitignore`, so in the Docker tree the staged files were
  enumerated as package files too and the wheel build died with
  `ValueError: A second file is being added to the wheel archive
  at the same path: zolvane/static/index.html`. (In a normal
  checkout `.gitignore` hides the staging directory, which is why
  no local build ever saw this; the packaging suite only tested
  *incomplete* staging, whose validation failure fires before the
  collision.) Fix: the wheel target in `pyproject.toml` now
  excludes `src/zolvane/static` from enumeration, mirroring the
  sdist target. Regression coverage: a new packaging test builds
  a wheel from a valid hand-staged frontend in a copied tree with
  no `.git` and no `.gitignore`, Node off PATH, and asserts the
  staged files land in the wheel (it fails on the pre-fix
  configuration and passes after); the incomplete-staging test
  now pins its failure to the hook's validation wording and
  asserts the duplicate-path error is absent. Verified: full
  suite **286 passed, 7 skipped** on both Pythons (the extra
  skip is the new gated packaging test); packaging suite
  **7 passed**; a Docker-stage simulation against the real tree
  (Dockerfile COPY set, real `frontend/dist` staged, fresh venv,
  `pip install --no-cache-dir .`) installs cleanly and the
  installed server answers `/health` and serves the real
  frontend. **Docker status: the follow-up CI run on the fixed
  head (08dd08d, 2026-12-09) was fully green — image build +
  `/health` — so the Dockerfile is verified and its UNVERIFIED
  label is retired. The compose file itself remains unrun.**

- **Phase 11 — beta release prep (2026-12-09):** version bumped
  to **`0.1.0b1`** in `pyproject.toml` and
  `src/zolvane/__init__.py` (they agree; `zolvane --version`
  prints `zolvane 0.1.0b1`); current-state mentions updated in
  `README.md`, `SECURITY.md` and `docs/API.md`. The CHANGELOG's
  `[Unreleased]` content moved verbatim under
  `## [0.1.0b1] - 2026-12-09`, leaving a fresh empty
  `[Unreleased]`. Release notes prepared at
  `~/workspace/your_files/ZOLVANE_0.1.0b1_RELEASE_NOTES.md`
  (outside the repo). Artifacts built with `python -m build`:
  `zolvane-0.1.0b1-py3-none-any.whl` (141,188 B, sha256
  `0c1d341f81151338414cbfdda390e17563b05146e0c903b52d3479a95a0c1e0f`)
  and `zolvane-0.1.0b1.tar.gz` (301,765 B, sha256
  `56bd7d9289b8e13f091186e2064c7b9749bfd31fc06c80e832c37fd3ea5353a6`);
  `twine check` PASSED on both. Full battery: **286 passed,
  7 skipped** on Python 3.12 and CPython 3.10.22 with the
  coverage gate green (**91.11%**, gate 90); packaging suite
  **7 passed**; vitest **49 passed**; ruff check + format, mypy
  strict, tsc and eslint all clean. Two install smokes in fresh
  venvs with Node off PATH: (a) the built wheel installs, serves
  `examples/counter.py`, `/health` OK and the real frontend at
  `/`; (b) a wheel rebuilt from the sdist (Node on PATH for the
  build, as designed) is **byte-identical** to the direct wheel
  (same sha256) and passes the same install + serve smoke.
  **Status: published to TestPyPI on 2026-12-09** with the
  maintainer's token and go-ahead (a first token was rejected by
  TestPyPI with "invalid or non-existent authentication
  information"; a fresh account-wide token succeeded). Fresh-venv
  install from TestPyPI verified: version `0.1.0b1`, bundled
  frontend present, `/health` OK and the real frontend served
  with Node unreachable. PyPI upload still pending a second
  separate go-ahead.

- **Batch A — release credibility (2026-12-12):** triggered by the
  expert panel re-review (8.5/10, up from 7.5) whose top finding
  was a stale, contradictory README. Done: (1) **README truth
  pass** — beta status, working TestPyPI install command first
  (plain `pip install zolvane` noted as arriving with the PyPI
  release), limitations rewritten for the real beta (single
  worker/in-memory state, bearer session credentials, no built-in
  auth, Dockerfile + browser smoke CI-verified, compose file
  unrun, Python 3.10–3.14 tested, name clearance pending); the
  same alignment in `docs/GUIDE.md`, `docs/DEPLOYMENT.md` (which
  still claimed session creation was uncapped and Phase 6 work),
  `docs/ARCHITECTURE.md`, and a dated status note appended to
  `docs/ROADMAP.md`. Historical records (ADRs, old CHANGELOG
  sections, dated roadmap/status notes) untouched. (2)
  **Classifier** `Development Status :: 2 - Pre-Alpha` →
  `4 - Beta`; Python 3.14 classifier added. (3) **Warnings to
  zero** — the `zolvane.cli` RuntimeWarning (the `__main__` guard
  test now runs `python -m zolvane.cli --version` in a subprocess;
  the guard line carries a justified coverage pragma), the
  StarletteDeprecationWarning from `starlette.testclient` (dev
  extras and all test/benchmark imports migrated `httpx` →
  `httpx2`), and a tarfile extraction DeprecationWarning in the
  packaging tests (PEP 706 `filter="data"`). Full runs on 3.12 and
  3.10.22 show an **empty warnings summary**. (4) **npm audit**
  could not run in this environment either — the registry audit
  endpoint returns 403 `policy_denied` through the sandbox proxy,
  the same block the panel hit; frontend dependency vulnerability
  status remains **unknown**, not clean (lockfile-pinned;
  Dependabot configured). No frontend dependency or lockfile
  change was made. (5) **Version `0.1.0b2`** in `pyproject.toml` +
  `src/zolvane/__init__.py` (verified agreeing); CHANGELOG
  `## [0.1.0b2] - 2026-12-12` sectioned; release notes at
  `~/workspace/your_files/ZOLVANE_0.1.0b2_RELEASE_NOTES.md`.
  Artifacts: `zolvane-0.1.0b2-py3-none-any.whl` (141,479 B,
  sha256
  `316337d7ffb181698f010789f303dce5e359ce790e80b053ffb98e693682c191`)
  and `zolvane-0.1.0b2.tar.gz` (304,401 B, sha256
  `297ca34217ac6d632238e670dd0ba9ba70caf5d02e4e8a2f341da3d20debef6e`);
  `twine check` PASSED on both; wheel METADATA verified (Beta +
  3.10–3.14 classifiers, long description carries the TestPyPI
  command, no "pre-alpha"/"unverified" text; runtime
  `Requires-Dist` unchanged, httpx2 dev-extra only). (6)
  **Python 3.14 verified**: CPython 3.14.10 (uv) with dev extras —
  every dependency, including compiled uvloop/httptools/
  watchfiles/websockets, installed from wheels; full suite
  **286 passed, 7 skipped**, no warnings. Prepared ci.yml (local
  tree + `~/workspace/your_files/ci.yml` for the maintainer's
  manual upload): 3.14 added to the Python matrix, packaging job
  install line `httpx` → `httpx2` (**required** — without it the
  packaging tests would silently skip in CI now that they import
  httpx2), stale browser/docker job comments refreshed. Battery:
  **286 passed, 7 skipped** on 3.12, 3.10.22 and 3.14.10;
  coverage **91.10%** (gate 90) on 3.12/3.10, `cli.py` 100%;
  packaging **7 passed**; vitest **49 passed**; ruff/format/mypy
  strict/tsc/eslint clean; fresh-venv install of the b2 wheel
  with Node off PATH serves the counter (`/health` OK, real
  frontend). **Status: b2 prepared, NOT published** — publishing
  to TestPyPI and then PyPI each await the maintainer's go-ahead.
- **M0-lite — baseline evidence (2026-12-25):** first step of the
  maintainer-approved M0-lite → M1a (accessible tabs) → M1b (log
  redaction) sequence, with independent review by budy (Muse of
  yourstoreno00@gmail.com), who reproduced the e30fe90 baseline
  exactly (286 tests, packaging 7/7, vitest 49/49, ~91% coverage,
  Chromium/Playwright screenshots) and confirmed the tabs, log
  exposure and b2-claim findings, plus focus-after-save landing on
  BODY, unlinked validation errors, 320/390 px overflow and a
  generic browser title. New evidence only, no framework changes:
  Project Inbox example (47 logical UI lines, public API only),
  patch/stream cost fixtures (322 nodes: 140 B vs 25,530 B;
  3,000 nodes: 141 B vs 241,911 B, diff+serialize ~6.5 ms; stream
  1,000×4 B chunks: 2,068,000 B actual SSE frames vs 65,893 B
  delta model), synthetic-ID log check (session id in default
  uvicorn access logs on every ID-bearing route), tabs audit.
  Record: `docs/next/M0-baseline.md`. Docs truthfulness fixes in
  the same change: README/GUIDE state b1 is on TestPyPI today, b2
  prepared-not-published; GUIDE session-id URL claim corrected.
  Suite: **292 passed, 7 skipped**.
- **M1b — log redaction (2026-12-25):** moved ahead of M1a on
  reviewer budy's suggestion (default logs keep accumulating live
  session credentials). `create_app` installs a
  `SessionIdRedactionFilter` (`src/zolvane/_log_redaction.py`) on
  the uvicorn access/error and `zolvane.server` loggers: id-bearing
  paths log as `/api/sessions/<redacted>/...` / `/ws/<redacted>`
  with method and status preserved; the seven app-logger call
  sites that printed the raw session id now log a correlation tag
  (`sess:xxxxxxxx`, SHA-256 prefix). No public API change; covers
  CLI and embedded use. Reverse-proxy logs remain a documented
  boundary. `benchmarks/log_exposure_check.py` now gates on the
  fixed state (exit 1 on regression). Suite: **303 passed,
  7 skipped** (292 + 11 new: 9 unit, 1 integration, 1 real-CLI
  e2e).
- **M1a — accessible tabs + form focus (2026-12-25):** ARIA tabs
  pattern with manual activation (named tablist via new optional
  `page.tab_group(label=...)`, additive; tab/panel ids +
  `aria-controls`/`aria-labelledby`; hidden inactive panel shells;
  roving tab stop; RTL-aware arrows/Home/End move focus without
  dispatching; Enter/Space/click activate once via native click;
  focus tracked separately from server selection and preserved
  across delayed/failed replies; disappearing focused tab hands
  focus to the selected tab). Validation errors linked via
  `aria-describedby` + `aria-invalid` on every field kind; submit
  reply moves focus to the first invalid field, or back to the
  submit button on success (was: `<body>`). Decision record
  `docs/DECISIONS/0011`. Suite: **305 passed, 7 skipped**;
  vitest **64 passed** (49 + 15 new in `frontend/src/m1a.test.tsx`);
  tsc/eslint/ruff/format/mypy clean; frontend build OK (JS
  247.77 kB, gzip 76.92 kB). Keyboard behaviour proven in
  vitest/jsdom only — no local browser; real-browser/screen-reader
  verification is the independent reviewer's to confirm.
- **Small-screen overflow fix (2026-12-25):** narrow CSS-only
  change for reviewer finding B03 (page-wide horizontal overflow
  at 320/390px, worse at 200% text; 768+ clean). Root causes:
  no `box-sizing: border-box` (width:100% controls overflowed by
  padding+border), no `overflow-wrap` for long unbreakable
  strings, `.zv-table-wrap`/row/grid children unable to shrink
  below content size, tab-header and dataframe-footer rows unable
  to wrap, and column-mode `.zv-layout` keeping flex-start
  alignment. Wide tables still scroll locally. Six CSS contract
  tests pin the guard rules (`tests/unit/test_styles.py`); jsdom
  cannot prove layout, so 320/390px + 200% verification remains
  budy's Chromium retest (B03) — not claimed done here.
- **M1a fix pass (2026-12-25):** reviewer budy verdicts: M0-lite
  PASS, M1b PASS, M1a CHANGES REQUIRED — P2 focus-after-validation
  race reproduced in Chromium (fast keyboard flow: blur-commit
  `change` reply retired the submit's busy state early because
  only click/submit sends were queued; form focus resolved
  against the pre-error tree and landed on Save). Fix: every send
  queued FIFO in the app shell (server replies exactly once per
  event, in order); busy state still click/submit only. P3s:
  panel tab stop now conditional on no focusable descendants;
  tablist re-entry lands on the selected tab. ADR 0011 amended;
  three M0-lite doc nits fixed (baseline pushed-at line, 77.6 KiB
  gzip incl. theme-init, README Python 3.14 CI wording). Suite:
  **311 passed, 7 skipped**; vitest **67 passed** (64 + 3 new:
  change/submit interleaving, panel tab stop, re-entry);
  ruff/format/mypy/tsc/eslint clean; frontend build OK. The race
  proof remains budy's Chromium retest — jsdom interleaving test
  only here.
- **M2a — client patch path-copying (2026-12-25):** `applyPatch`
  and `applyStreamText` in `frontend/src/patch.ts` no longer
  deep-clone the whole tree via JSON on every protocol-2 patch /
  stream event. Application is path-copying: only ancestors of
  changed nodes are copied, untouched subtrees keep reference
  identity, and a patch that changes nothing returns the input
  tree itself. Op semantics, ordering and unknown-id behaviour
  unchanged (there is no client resync-on-bad-patch path; input
  never mutated). Independent review returned CHANGES REQUIRED:
  the first cut had no default case for unknown op kinds, so a
  newer server's op crashed an older cached frontend instead of
  being ignored as the clone-based code did — fixed with a default
  case returning the tree unchanged, plus tests. The bench now
  inlines the clone-based reference so both columns reproduce.
  Measured with `benchmarks/patch_apply_bench.ts` (Node v24.22.1,
  Linux x86_64 sandbox, 4 CPUs, median of 50, ranges over three
  runs): single `update_props` 322 nodes 0.21–0.23 → 0.004–0.013
  ms, 3,000 nodes 2.07–2.10 → ~0.013 ms; mixed 21-op batch 322
  nodes 0.22–0.23 → 0.019–0.036 ms, 3,000 nodes 2.16–2.26 →
  0.16–0.18 ms. The remaining cost is the per-op depth-first id
  search, still linear in tree size. Suite: pytest **311 passed,
  7 skipped** (no Python change); vitest **77 passed** (67 + 7
  M2a: reference identity, no-change identity, malformed-op
  atomicity, seeded equivalence vs the clone-based implementation;
  + 3 unknown-op cases from the review fix). Independent re-review
  PASS; M2a closed.
- **M2b step 1 — stream batching (2026-12-25):** SSE `stream`
  frames are coalesced server-side (`_StreamBatcher` +
  `_consume_stream_chunks` in `src/zolvane/server.py`): one frame
  per 50 ms window (fixed from the first pending chunk, ~20
  frames/s/stream cap) or 1,024 pending characters, whichever
  first. Terminal items (done, generator error, buffer cap,
  cancellation) flush pending text immediately; ordering, final
  text, error/cancel semantics and the `{key, chunk, text}` wire
  format are unchanged (`chunk` is now the coalesced delta since
  the previous frame), the session buffer still appends per chunk
  so renders/reconnects see full text, and no public API or
  frontend change was needed. Internal tuning constants only.
  Measured with `benchmarks/cost_fixtures.py` (1,000 × 4 B chunks,
  simulated offline in the exact wire format): rapid producer
  2,068,000 B in 1,000 frames → **14,392 B in 4 frames** (0.70%);
  a producer slower than the window still flushes per chunk
  (2,068,000 B — batching does not help slow streams; that is
  step 2, sequenced deltas, not done here). A dropped SSE
  subscriber can still miss a terminal `error` (pre-existing
  Phase 9 behaviour; fewer frames make the drop less likely).
  Suite: pytest **325 passed, 7 skipped** (311 + 14 new batching
  tests: fake-clock batcher rules, consumer threshold/error/cap/
  window/cancel, integration coalescing + failing-stream order;
  three pre-existing tests updated where they encoded
  one-frame-per-chunk). Independent review PASS; step 1 closed.

- **M2b step 2 — sequenced stream deltas (2026-12-25):** protocol 3
  negotiates `{key, seq, chunk}` delta frames (seq per key from 1,
  monotonic for the session's life, one shared batcher/sequence per
  key so concurrent runs stay contiguous); snapshots render the
  published prefix + `stream_seq` (pending chunks excluded for at
  most one batch window); frontend appends only in exact sequence,
  ignores duplicates, resyncs from the re-rendered tree on
  gap/unknown/reconnect, and reconciles snapshots so they cannot
  regress applied deltas. Terminal `refresh`/`error` carry
  `{key, seq, length}`, not full text or a hash (ADR 0012).
  Protocol-1/2 sessions keep legacy full-text frames; frontend
  falls back to protocol 2 on an older server. Measured
  (`benchmarks/cost_fixtures.py`, 1,000 × 4 B): slow producer
  2,068,000 B → **65,893 B**; rapid batched + delta **4,240 B in
  4 frames**; legacy batched rapid now 14,432 B (`seq` added).
  Suite: pytest **333 passed, 7 skipped** (325 + 8 new: delta seq/
  batching interaction, terminal/error/cap metadata, snapshot
  pending exclusion, concurrent same-key, resync re-render);
  vitest **86 passed** (77 + 9: gap/duplicate/unknown/legacy/
  reconciliation state machine + app-shell SSE resync/fallback);
  ruff/format/mypy strict/tsc/eslint clean; frontend build OK
  (JS gzip 78.67 kB). No browser check run locally — independent
  Chromium review pending. Bounded mixed-version case: an older
  frontend restoring a protocol-3 session blanks the stream region
  until the terminal refresh (ADR 0012). Independent review PASS;
  M2b closed.
- **M3a — auth hook + session/principal separation (2026-12-25):**
  additive `App(auth=callable)` + `AuthRequest` export +
  `page.principal` + optional `max_sessions_per_principal`
  (ADR 0013). Hook runs at creation (generic 401, no slot
  consumed) and on every scoped request — tree, upload before
  body read, SSE connect + keep-alive re-check, WS handshake +
  every message — requiring the bound principal (constant-time,
  identical generic 403; auth runs before session lookup so
  unauthenticated probing cannot distinguish known/unknown ids).
  Exceptions/invalid returns fail closed (generic 500, exception
  type only logged). Framework sets no auth cookies, no built-in
  login; no-hook behaviour unchanged; no frontend change.
  Suite: pytest **350 passed, 7 skipped** (333 + 17 new auth
  integration tests); vitest **86 passed** (frontend untouched);
  ruff/format/mypy strict clean. Independent review PASS,
  including Chromium cookie-transport proof through the real
  frontend (no-cookie refusal, principal rendering, mid-tab
  cookie swap restoring as the new principal with no prior data).
  Remaining
  honestly: ids still in URLs/proxy logs, no login/user store,
  SSE revocation latency ≤ one keep-alive interval.
- **M3b — session expiry/rotation hardening (2026-12-25):**
  additive `App(session_idle_timeout=1800, session_max_lifetime=
  86400, session_rotation_interval=3600)`, each `None`-disable-able
  (ADR 0014). Secure-by-default fork: absolute 24 h cap and hourly
  id rotation are ON by default (behaviour change vs b3; opt-out
  documented). Activity = validated event/tree fetch/upload/
  stream progress; SSE keep-alives and handshakes do not count.
  Expired = gone (state/uploads/streams freed, stream tasks
  cancelled, generic unknown-session answers, WS/SSE terminated
  within ~15 s by watchers; lazy reaping, no background thread).
  Rotation preserves state + principal binding, 60 s grace alias,
  replies/responses carry current `session_id`; frontend adopts
  transparently and restarts fresh with a notice on expiry.
  Fake-clock tests throughout. Suite: pytest **366 passed, 7
  skipped** (350 + 16 new); vitest **90 passed** (86 + 4 new);
  ruff/format/mypy strict/tsc/eslint clean. Independent review
  PASS, including Chromium rotation adoption and idle-expiry
  restart proof and a clean-venv suite run from declared deps.
  Remaining
  honestly: ids still in URLs/proxy logs (rotation bounds, not
  stops, the leak), active-replay attacker without `auth` bounded
  only by absolute cap, channel expiry enforced within ~15 s.
- **0.1.0b4 release prep (2026-12-25):** version bumped
  0.1.0b3 → 0.1.0b4; CHANGELOG `[Unreleased]` moved under
  `## [0.1.0b4] - 2026-12-25` with a prominent behaviour-change
  callout for the M3b secure-by-default session bounds (24 h
  absolute lifetime, hourly id rotation, opt-outs); README/GUIDE/
  SECURITY/API truth pass (b3 on TestPyPI today, b4 prepared,
  nothing on real PyPI). Wheel + sdist built into `dist/`
  alongside the older artifacts and `twine check` passed;
  packaging suite 7 passed; fresh-venv install smoke from the b4
  wheel passed (version/CLI, counter served with Node off PATH).
  **b4 is prepared and verified locally, not published** — upload
  to TestPyPI uses the maintainer's token; real PyPI still needs
  its own explicit go-ahead.

- **M1c — reference experience (2026-12-25, independent review
  PASS):** design tokens completed (motion
  90/150/200 ms driving all transitions + modal/toast entrances,
  removed under `prefers-reduced-motion`; 40 px control height;
  completed spacing scale; semantic canvas/layer/action/selection
  aliases; tabular numbers) and two computed contrast failures
  fixed (light focus ring 2.98:1 → 5.37:1; essential control
  borders via new `--zv-color-border-strong` ≥ 3.08:1 both themes;
  text pairs ≥ 4.57:1 — all asserted numerically from the CSS).
  Additive API for the M0 Inbox gaps: `page.alert`,
  `page.empty_state`, `page.announce` (capped live-region effect),
  `page.button(selected=True)` (aria-current; deliberately not a
  listbox), `page.form(error_summary=True, dirty_indicator=True)`.
  Inbox uses all of it at 52 logical builder lines (≤ 60 budget);
  gallery extended. ADR 0015 records deferrals (live search,
  listbox, adaptive split, Python-visible pending). Also fixed:
  `NodeView` dropped `onSessionId`, so upload responses could not
  adopt rotated ids. Suite: pytest **381 passed, 7 skipped**
  (366 + 15 new); vitest **98 passed** (90 + 8 new);
  ruff/format/mypy strict/tsc/eslint clean; JS+CSS gzip
  79,701 + 3,572 = 83,273 B (81.3 KiB ≤ 120 KiB budget). Honest
  gaps: no browser in the build environment — entrance motion,
  live-region timing, dirty-indicator layout at 320/390 px and
  200% text, and border visual weight need Chromium verification;
  no real screen-reader testing.

- **0.1.0b5 release prep (2026-12-25):** version bumped
  0.1.0b4 → 0.1.0b5; CHANGELOG `[Unreleased]` moved under
  `## [0.1.0b5] - 2026-12-25` with a visual-change callout
  (stronger control borders, darker light focus ring, 40 px
  minimum control height, short transitions removed under
  `prefers-reduced-motion`) and the upload rotation-adoption
  fix recorded under Fixed; GUIDE/SECURITY/API truth pass (b4 on
  TestPyPI today, b5 prepared, nothing on real PyPI); README
  status line stays version-neutral. Wheel + sdist built into
  `dist/` alongside the older artifacts and `twine check`
  passed; packaging suite and fresh-venv install smoke from the
  b5 wheel verified (see release report). **b5 is prepared and
  verified locally, not published** — upload to TestPyPI uses
  the maintainer's token; real PyPI still needs its own explicit
  go-ahead.

- **Desktop spike — pywebview shell (2026-12-25, independent review
  PASS for code/gate; real window unverified):** `app.run_desktop()` + `zolvane desktop app.py`
  (additive, ADR 0016). pywebview is the optional `zolvane[desktop]`
  extra, imported lazily only in `zolvane.desktop`; core install
  unchanged, missing extra is a clear `DesktopError`. Server binds
  `127.0.0.1` ephemeral (socket bound before serving) in a thread,
  window loads the loopback URL, close shuts the server down and
  joins the thread. Loopback is gated by a per-launch secret:
  one-time launch token exchanged for an HttpOnly SameSite=Strict
  cookie, exact-Host check, generic 403/WebSocket close otherwise;
  composes with `App(auth=...)`. `examples/desktop_counter.py`
  added. Suite: pytest **394 passed, 7 skipped** (381 + 12 desktop
  + 1 example); ruff/format clean; mypy strict clean (9 files).
  pywebview 6.2.1 API-shape checked from a scratch venv install.
  Honest gaps: **no real window verified** on Windows/macOS/Linux
  (rendering, cookie exchange in each webview, close behaviour,
  Linux system libraries); private-mode storage does not persist;
  installer packaging out of scope.
- **M4 first slice — patterns, key helpers, typed tokens
  (2026-12-25, independent review PASS):** `page.key_scope(...)`
  prefixes explicit keys; unkeyed fields/submit inside a keyed
  form derive keys from form key + label slug (Inbox migrated, no
  per-field key boilerplate, drafts still per-record, builder
  within the ≤60-line budget). `ui.Design(accent/accent_dark/
  radius/density)` via `App(design=...)` derives the accent family
  for both themes and contrast-checks it at construction
  (label/badge ≥ 4.5:1, focus ≥ 3:1, measured ratios in the
  error); tokens ride the tree and the frontend applies them per
  theme. `docs/PATTERNS.md` recipes tied to runnable examples;
  `docs/SUPPORT.md` support matrix (desktop window stated
  unverified); gallery brands itself via `ui.Design` and shows the
  record-form pattern. ADR 0017. Suite: pytest **417 passed, 7
  skipped** (394 + 23 M4); vitest **102** (98 + 4); tsc/eslint/
  prettier clean; ruff/format clean; mypy strict clean (9 files);
  JS+CSS gzip **81.3 KiB** ≤ 120 KiB. Remaining M4: external
  developer trials (not doable by the builders), component-order-B
  gaps (radio/switch/menu), public-contract statement.

## Test status

Verified locally on 2026-12-12 (Python 3.12.3, CPython 3.10.22 and CPython 3.14.10, Node v24.22.1, npm 10.9.4):

| Check | Command | Result |
| ----- | ------- | ------ |
| Python tests | `pytest` | ✅ **286 passed, 7 skipped** (273 through Phase 9 + 13 Phase 10 CLI coverage tests; the 7 skipped are the gated packaging tests, run separately — the count grew by one with the Phase 10 follow-up's staged-frontend regression test). Same totals on Python 3.10.22 and CPython 3.14.10 (Batch A). **Zero warnings** — empty warnings summary on 3.12 and 3.10 (Batch A: guard-test RuntimeWarning, Starlette httpx deprecation and packaging tarfile warning all fixed at the root) |
| Coverage | `pytest --cov=zolvane --cov-report=term-missing` (Python 3.12) | ✅ **91% total** (1,506 statements, 134 missed; Phase 10 baseline was 88% / 174 missed). Per file: `cli.py` **100%** (was 68%; the `__main__` guard line is subprocess-covered and pragma-annotated since Batch A), `app.py` 95%, `differ.py` 97%, `session.py` 98%, `validators.py` 91%, `server.py` 84%, `__init__.py` 100%. CI gate `--cov-fail-under=90` passes locally (91.10% on 3.12 and 3.10) |
| Packaging tests | `ZOLVANE_PACKAGING_TESTS=1 pytest tests/packaging` | ✅ **7 passed** (wheel contains frontend; wheel build without Node fails loudly; incomplete pre-staged frontend fails loudly — now pinned to the validation wording; **valid pre-staged frontend in a non-VCS, `.gitignore`-less tree builds without Node** (Phase 10 follow-up regression test); sdist builds without Node and carries frontend source; wheel built from sdist contains frontend; headline no-Node wheel install serves counter + greeting). Re-run in full for Batch A, 2026-12-12, warning-free |
| Lint | `ruff check src tests examples` | ✅ all checks passed |
| Format | `ruff format --check src tests examples` | ✅ all files formatted |
| Type check | `mypy src` (strict) | ✅ no issues in 7 source files |
| Build | `python -m build` | ✅ wheel + sdist built for 0.1.0b2 (`zolvane-0.1.0b2-py3-none-any.whl`, `zolvane-0.1.0b2.tar.gz`); `twine check` PASSED on both |
| Frontend types | `npx tsc --noEmit` (strict) | ✅ OK |
| Frontend tests | `npx vitest run` | ✅ **49 passed** (App 1 + renderer 4 + patch 9 + Phase 3 10 + Phase 4 9 + Phase 6 11 + Phase 9 5) |
| Frontend build | `npx vite build` | ✅ built (`dist/index.html` 0.86 kB + JS 244.50 kB / CSS 13.19 kB) |
| Frontend lint | `npx eslint .` | ✅ exit 0 |
| Wheel build | `python -m build` | ✅ wheel 141,479 B + sdist 304,401 B at version 0.1.0b2 (Batch A; the sdist byte count drifts a few bytes between builds in the gzip layer); wheel contains `zolvane/static/index.html` + `theme-init.js` + JS/CSS assets; no staging dir left in the checkout. METADATA verified: `Development Status :: 4 - Beta`, Python 3.10–3.14 classifiers, long description carries the TestPyPI install command with no stale pre-alpha/unverified text; runtime `Requires-Dist` unchanged (starlette, uvicorn, python-multipart); `httpx2`/`pytest-cov` appear only under `extra == 'dev'` |
| No-Node install (headline) | fresh venv, `pip install <wheel>`, `zolvane run` with Node removed from PATH | ✅ counter + greeting serve the real frontend (bundle `/assets/` present, placeholder absent); WebSocket click → `Count: 1`; `node --version` fails in that environment (verified) |
| Wheel build w/o Node | `python -m build --wheel` with Node removed from PATH | ✅ fails with clear `RuntimeError: Zolvane wheel build requires Node.js (>= 20) and npm...`; no wheel produced |
| sdist w/o Node | `python -m build --sdist` with Node removed from PATH | ✅ succeeds; contains `hatch_build.py`, `frontend/package.json`, `frontend/package-lock.json`; no `zolvane/static` leak |
| Wheel from sdist | unpack sdist, `python -m build --wheel` | ✅ contains `zolvane/static/index.html` + JS/CSS assets |
| CLI `--reload` | real server, edit app file | ✅ serves, then picks up the edit (heading changes `Version one` → `Version two`) without a restart |
| CLI port-in-use | second server on the same port | ✅ exits 1 with "already in use" |
| CLI `--workers 2` / `--version` | `main([...])` | ✅ exit 2 with "not supported" / prints `zolvane 0.1.0b2` (verified from the installed 0.1.0b2 wheel; `python -m zolvane.cli --version` proven by subprocess test since Batch A) |
| Health check | `GET /health` | ✅ 200 `{"status": "ok"}` |
| Patch budget | differ test on a 322-node tree, one text change | ✅ patch reply **110 B** vs tree reply **31,364 B** = **0.35%** (budget ≤ 10%) |
| Live check (a) | `zolvane run examples/streaming.py` + httpx SSE + real WebSocket | ✅ subscribed to `/events`, clicked Generate: all 22 `stream` events arrived in order with the accumulated `text` growing word by word, then a `refresh` event; the final `GET tree` stream_output text equals the full answer |
| Live check (b) | `zolvane run examples/form.py` + real WebSocket | ✅ invalid submit → reply tree carried `error` on exactly the name and email nodes, `effects: []` and no summary (on_submit NOT called); corrected submit → success toast effect and the `Welcome, Ada! (ada@example.com), age 18.` summary |
| Live check (c) | `zolvane run examples/upload.py` + httpx multipart POST | ✅ 200 with metadata; the tree shows `notes.txt — 20 bytes (text/plain)` and the server-side preview `First characters: 'hello zolvane upload'` — i.e. the Python-side `UploadedFile` bytes match what was sent |
| Live check (d) | `zolvane run examples/counter.py`, protocol 2 vs 1 | ✅ protocol-2 click reply is `{"type": "patch"}` with a single `update_props` op (`Count: 1`); protocol-1 (default) click reply is still a full `tree` |
| Live check (e) | review-fix e2e: a generator yielding 2 chunks then raising, driven over real SSE + WebSocket | ✅ both `stream` events arrived, then one `error` event (`{"key", "message"}`, generic — no exception text anywhere in the payloads), then `refresh`; a subsequent click dispatched normally (`Count: 1`) — the session survived the failed stream |
| Live check (f) | Phase 7: `zolvane run examples/dashboard.py` + real WebSocket | ✅ session creation 200 with sidebar/metric/chart/dataframe in the tree; changing the region filter to North re-rendered with the dataframe's `total` = 6, every row's Region = North, and the "Showing 6 of 24 monthly rows." summary |
| Live check (g) | Phase 7: `zolvane run examples/ai_chat.py` + SSE + real WebSocket | ✅ session creation 200; committing the prompt "hello" and clicking Send produced 20 ordered `stream` events for key `reply-0`, then `refresh`; the final tree's transcript contains `You: hello` and the full canned `Assistant: Hello! …` reply |
| Live check (h) | Phase 7: `zolvane run examples/admin.py` + real WebSocket | ✅ session creation 200 with the Users tab active (dataframe present, settings form sink-built only); clicking the Settings tab rendered the `form`, `submit_button` and `number_input` nodes |
| Live check (i) | Phase 7: `zolvane run examples/education.py` + real WebSocket | ✅ session creation 200 ("Answered 0 of 4 questions."); answering all four questions correctly and clicking Check answers produced the badge `Score: 4 / 4` and "Answered 4 of 4 questions." |
| Live check (j) | Phase 7 review fixes: `zolvane run examples/ai_chat.py` + SSE + real WebSocket | ✅ "Which planet is known as the Red Planet?" streamed the echo reply, NOT the greeting (whole-word matching); "hello" still streamed the greeting; an empty send delivered exactly one toast effect with zero stream events, and the following real answer started clean (no stale warning in the buffer); no tracebacks in the server log |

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

Phase 6 test inventory: unit — the computed WCAG contrast check (25
text token pairs × 2 themes, ≥ 4.5:1, parsing the real `index.css`);
integration (`tests/integration/test_phase6_security.py`, 12 tests) —
`App(...)` limit validation incl. defaults, session cap 503, expiry
freeing capacity, `live_count` reaping, security headers on `/`,
`/health`, session create/tree and error responses with CSP content
assertions, WS origin reject (1008) / malformed origin (1008) /
matching origin / missing origin, the upload-quota sequence (fill,
413, replace-frees-bytes, exact-quota boundary), and a session
expiring with an open modal over a live WebSocket; real-server e2e
(`tests/e2e/test_phase6_real_server.py`, 5 tests) — WebSocket
disconnect → reconnect with state intact, session cap + headers over
real HTTP, the origin check over a real WebSocket, the stream buffer
cap (final buffer exactly at the cap, one error event before
`refresh`), and the concurrent-stream cap (second stream refused,
first completes); frontend (`frontend/src/phase6.test.tsx`, 11
tests) — focus-trap Tab/Shift+Tab cycling, stacked-modal
topmost-only Escape, toast roles, metric delta classes, `styleFor`
custom properties, DraftInput Enter+blur single-fire, and the theme
boot script (stored/system/light resolution).

Phase 7 test inventory: unit (`tests/unit/test_docs.py`, 6 tests) —
API completeness by introspection (`zolvane.__all__`, all public
`Page` methods + `page.state`, `App` methods + all constructor
parameters, `UploadedFile` methods/attributes, all public
`zolvane.validators` functions + `Validator`) against
`docs/API.md`; every `python` block in `docs/GUIDE.md` and
`docs/TUTORIALS.md` compiles, and blocks constructing an `App`
execute and yield an `App` instance. Integration
(`tests/integration/test_examples.py`, 10 tests) — every
`examples/*.py` (counter, greeting, gallery, form, streaming,
upload, dashboard, ai_chat, admin, education) loads via the CLI
loader and builds a non-empty initial tree over the real session
endpoint. The four new examples were additionally driven live
against real uvicorn servers (see the live-check rows in the table
above). Phase 7 review fixes added two more integration tests in
the same file (12 total): ai_chat's whole-word keyword matching
(the reviewer's probe sentences) and the empty-send toast (toast
effect delivered, stream region left empty).

**Browser E2E: still NOT run.** No browser or Playwright is installed in
the development environment. "Both themes" and "mobile + desktop
layouts" are therefore verified at the level of token-parity styling
tests, the computed contrast check, responsive CSS rules and jsdom
rendering — not by a visual browser pass. The Content-Security-Policy
is likewise verified at the HTTP/resource level (headers present,
assets load, WebSocket round-trip succeeds) rather than by a browser
executing the page under the policy. This remains an open item and
must not be claimed until it actually runs. Phase 10 prepared the
route to closing it: a CI `browser` job (Playwright + Chromium
against the packaged wheel, script `tests/browser/smoke_counter.py`)
is written and statically checked (compiles; deliberately not
pytest-collected), but it has **never run** — its first CI run,
after the maintainer uploads the updated ci.yml, is the proof.

Phase 8 test inventory: unit (`tests/unit/test_phase8_fixes.py`,
15 tests) — closed-modal button and input dispatch rejected with
the handler never running and no value stored, the same elements
dispatching normally once the modal is open, an inactive tab's
button rejected and dispatchable after switching to its tab,
submit payloads unable to write or validate a form field inside a
closed modal (and storing it once the modal is open),
`_port_in_use` False for free IPv4/IPv6 ports and True for a bound
port, table header union (content, first-seen order, explicit
`columns` precedence), dataframe `None`-last in both directions
for numeric and string columns; integration — one
`Cache-Control: no-store` test (session create, tree fetch and API
error responses carry it; `/` and `/health` do not) added to
`tests/integration/test_phase6_security.py` (13 tests there now).

Phase 10 test inventory: 13 new unit tests, all in the CLI files —
`tests/unit/test_cli.py` (+12: serve success with stubbed
`uvicorn.run` incl. exact kwargs, ZOLVANE_HOST/ZOLVANE_PORT env
defaults reaching uvicorn, `--open` wiring to the browser opener,
`--reload` factory invocation + `ZOLVANE_RELOAD_APP_FILE` set to
the resolved app path, uvicorn `OSError` → exit 1, in-process
port-in-use → exit 1, the `__main__` guard via `runpy`, the
`_reload_app` factory with and without its env var, and the
browser-opener poll loop — success via loopback for a wildcard
host, browser-open failure reported not fatal, and the
never-comes-up path on a fake clock) and
`tests/unit/test_cli_load.py` (+1: a file with an extension the
import system has no loader for → "could not load a Python
module"). Together they take `cli.py` from 68% to 100% statement
coverage. Not a test: `tests/browser/smoke_counter.py`, the
Playwright script for the CI `browser` job — named and placed so
pytest never collects it (verified: collection count is the 292
above, smoke script absent).

Notes: pytest emits a `StarletteDeprecationWarning` about `httpx` with
`starlette.testclient` (cosmetic; the suite passes). The
pytest-asyncio fixture-loop-scope deprecation warning no longer
fires — the scope is pinned in `pyproject.toml` (Phase 8). The sandbox's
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
  authentication in v1. Session creation is unauthenticated but
  **capped** (Phase 6: `max_sessions`, default 1000 → 503 beyond the
  cap; Phase 9: `max_sessions_per_client`, default 100, so one client
  can no longer fill the global cap — client identity is the direct
  peer address, which behind a reverse proxy is the proxy's address
  unless the server runs with `--proxy-headers`); there is still no
  request *rate* limiting in the framework. Production deployments
  still need their own auth and rate limiting in front (see
  docs/THREAT_MODEL.md and docs/ARCHITECTURE.md, "Security posture").
- **Docker is CI-verified; compose is not run:** the multi-stage
  `Dockerfile` (Phase 5) is built and smoke-tested by the CI
  `docker` job (image build + container `/health`); its first run
  failed on a real staged-frontend wheel-build bug (see the
  Phase 10 follow-up milestone), the fix landed, and the follow-up
  run on 2026-12-09 was fully green. No Docker binary exists in
  the development environment, so Dockerfile changes are proven by
  CI, not locally. `docker-compose.yml` itself has never been run
  and remains a reviewed example.
- The styled UI requires a built frontend: an installed wheel bundles
  it (Phase 5), but an editable install without a frontend build
  still serves the explanatory placeholder page at `/` (the API
  still works) until `npm run build` is run in `frontend/`.
- Text-like inputs (`text_input`, `number_input`) commit `change` on
  blur/Enter, `textarea` on blur only; `select`/`checkbox` commit
  immediately. Slider commits are coalesced by the frontend since
  Phase 9 (at most one event per 100 ms during a drag, the final
  value flushed on release) — each delivered event still costs one
  full re-render server-side.
- **Positional element identity remains the default**: ids are call-order
  indices, so conditional elements can shift an interactive element's id
  (and the value/handlers bound to it). `key=` (Phase 3) is the remedy —
  see ADR 0005/0006.
- Elements inside a **closed modal** (or an inactive tab) are built
  into a sink, so positional ids stay stable across renders — the
  modal node consumes an id in both states, so toggling never shifts
  ids or values — and their handlers are registered even though the
  elements are not rendered. Since Phase 8 that registration is no
  longer reachable: dispatch rejects any element id that is not
  present in the session's current rendered tree, so a client cannot
  invoke a hidden handler even if it guesses the id.
- **Streaming completion is a tree re-fetch, not a patch:** when a
  generator finishes, SSE subscribers get a `refresh` event and the
  frontend re-fetches the whole tree (deliberate simplicity — ADR
  0007). Stream buffers are per-session server state and are lost
  with the session; a second click on a generator button appends to
  the same buffer (there is no clear/reset API yet). Buffers are
  capped per key since Phase 6 (`max_stream_chars`).
- **Generator streams cannot be force-cancelled:** the Phase 6
  buffer cap stops *accumulation* and sets a stop flag the producer
  thread checks at each chunk boundary, but a Python thread cannot
  be killed — a generator stuck in one long computation between
  yields finishes that step, and disconnecting the client does not
  stop a running generator.
- **Forms:** one `validate=` callable per field (chain manually for
  several checks); cross-field validation is app code in `on_submit`
  (which cannot itself attach field errors in this version — it can
  only toast/state-message). File inputs inside a form are not part
  of the submit `values` (uploads travel via the upload endpoint).
- Built-in charts are intentionally minimal (bar/line, no axes
  labels, legends or tooltips); richer charting is a later phase.
- **No radio-group component:** single-choice input today is
  `select` (the Phase 7 education example uses it as the
  single-choice control, with a placeholder option counting as
  unanswered). A radio group would be an additive later-phase
  component. Relatedly, the Phase 7 chat example works around the
  missing stream-buffer reset (above) by streaming each exchange
  into a fresh stream key.
- The public API is **frozen as v1** (ADR 0005) with the additive
  Phase 3 extensions recorded in ADR 0006; changes to frozen
  signatures/semantics need a new ADR.
- The name has not had legal/trademark clearance yet.

## Next actions

1. **Publish 0.1.0b8 to PyPI (maintainer only):** b8 artifacts
   built and verified locally 2026-12-25 (M4 components,
   independently reviewed PASS; desktop window verified on
   Windows, macOS/Linux unverified). PyPI currently serves
   0.1.0b7 until the b8 upload lands; upload uses the
   maintainer's pypi.org token (project-scoped). After upload:
   fresh-venv install-from-PyPI smoke, docs flip. Also still
   open: revoke the b6 account-scoped token if not yet done,
   claim free GitHub-org/npm/Docker names, update landing page
   version.
2. Push the Batch A changes to `mohsinali629/zolvane` and upload
   the prepared `.github/workflows/ci.yml` (copy at
   `~/workspace/your_files/ci.yml`) — **required before the next
   CI run**: the packaging job must install `httpx2` or its tests
   silently skip, and the Python matrix gains 3.14. Tag the
   release once published.
3. Keep the coverage gate honest: raise `--cov-fail-under` as
   coverage improves (next candidate: `server.py`, 84%); never
   lower it silently.
4. Complete the name's legal clearance (registrar, trademark
   registers, attorney) before any public announcement of the
   beta; enable GitHub private vulnerability reporting in the
   repo Settings (`SECURITY.md` depends on it).

Note: `/tmp` in this development environment is a small (512 MB)
tmpfs. Packaging tests create venvs and isolated build environments,
so run them with `TMPDIR` pointed at a roomier disk (see
`tests/README.md`).
