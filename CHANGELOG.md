# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [0.1.0b11] - 2026-12-31

Studio phase 2 release (ADR 0021, independently reviewed PASS
incl. Chromium flow; depth-8 save/load round-trip verified).

### Added

- **Studio phase 2 — nested containers and undo/redo (ADR 0021):**
  `examples/studio.py` gains card/row/column/grid containers with a
  recursive design model (palette adds into the selected container,
  Indent/Outdent, subtree duplicate/delete, depth capped at 8),
  snapshot undo/redo (50-step cap, buttons only — no keyboard hook in
  the public API), nested `with page.card():` code export with the
  preview↔export node-for-node round-trip intact, and design JSON
  version 2 (flat version-1 designs still load). Still dogfooded on
  the public API with no frontend changes. Remaining Studio limits:
  no drag-and-drop, no file persistence, no handler editing.

## [0.1.0b10] - 2026-12-26

Subpath mounting fix release (ADR 0020, independently reviewed
PASS incl. Chromium verification mounted at `/ui` and nested
paths).

### Fixed

- **Subpath mounting now actually works end to end (ADR 0020).**
  The architecture docs claimed a Zolvane app could be mounted
  inside a larger Starlette/FastAPI application, but the served
  shell referenced root-absolute assets, the frontend called
  root-absolute API/WebSocket/SSE/upload URLs, session creation
  sent the prefixed pathname as the page path, and API responses
  lost `Cache-Control: no-store` under a mount. Serving is now
  `root_path`-aware: asset URLs are prefixed, a `zv-base` meta tag
  carries the prefix to the frontend, and the no-store check
  compares the path relative to `root_path`. Unmounted serving is
  unchanged. Regression tests in `tests/unit/test_subpath_mount.py`
  and `frontend/src/base.test.ts`.

## [0.1.0b9] - 2026-12-25

Studio spike release: the dogfooded visual builder (ADR 0019,
independently reviewed PASS incl. Chromium flow and adversarial
export probing). Honest spike scope: click-to-add, flat component
list, eleven components; no drag-and-drop, nested containers,
file persistence, or handler editing yet.

### Added

- **M6 Studio spike — visual builder proof (ADR 0019):**
  `examples/studio.py` is a visual builder that is itself a Zolvane
  app (dogfood: public API only, no new runtime dependencies, no
  frontend changes). Click-to-add palette of eleven core components
  (heading, text, button, text input, select, checkbox, switch,
  radio group, metric, alert, divider), canvas with select / move /
  copy / delete, a property editor (label/text, key, variant,
  options, placeholder) whose edits reflect immediately, a live
  preview rendering the design as real components, and export of a
  complete runnable Python app (input values assigned to variables
  named after their keys; button handlers are TODO stubs).
  Designs save/load as copy-paste JSON with validation. Builder
  logic is plain functions over a design list, unit-tested including
  exec-ing the generated code with hostile label strings. Honest
  spike limits: no drag-and-drop, flat component list (no nested
  containers), no file persistence, no handler editing. Runs in the
  browser (`zolvane run examples/studio.py`) and as a desktop window
  (`zolvane desktop examples/studio.py`).

## [0.1.0b8] - 2026-12-25

Ships the M4 components (radio group, switch, menu), independently
reviewed with the keyboard patterns verified in Chromium. Desktop
mode remains a **preview**: since 0.1.0b7 a real pywebview window
has been verified on Windows (rendering, interaction and clean
close, maintainer smoke 2026-12-25); macOS and Linux windows are
still unverified.

### Added

- **M4 components — radio group, switch, menu (ADR 0018):**
  `page.radio_group(label, options, ...)` is the single-choice
  input for a small, visible set of options (strings or
  `{"value", "label", "disabled"}` mappings, mirroring `select`):
  APG radio pattern with roving tab stop, arrows move and select
  skipping disabled options, Home/End/Space, `help=` text and
  validation errors linked via `aria-describedby`. The server
  rejects values outside the options and values of disabled
  options. `page.switch(label, ...)` is the immediate-effect
  boolean (`role="switch"`, Space/Enter toggles, commits like
  `checkbox`). Both are form fields like `select`/`checkbox`
  (collected on submit, `validate=` supported, keyed-form key
  derivation applies) and accept `disabled=`, which the server
  enforces. `page.menu(label, items)` is an APG menu button —
  `(label, handler)` tuples or `{"label", "on_click", "disabled",
  "danger"}` mappings; arrows/Home/End/typeahead/Escape/Tab/
  click-outside all follow the pattern. Each menu item is a real
  tree node with its own id, so dispatch's rendered-tree check
  covers items exactly like buttons, and disabled items register
  no handler. The gallery shows all three ("Choice controls &
  menu"); PATTERNS.md gains a settings recipe. Additive only;
  existing apps render identical trees. Honest gaps: menu popup
  has no viewport flip logic, no submenus or checkable items,
  radio options are a vertical list.

## [0.1.0b7] - 2026-12-25

Ships the desktop spike and the M4 first slice, each independently
reviewed. Desktop mode is a **preview**: the launch gate and
lifecycle are verified against the real loopback server with a
fake webview, but no real window has been verified yet on
Windows, macOS or Linux — treat it as experimental until that
smoke test lands. Everything else is additive; existing apps
render identical trees.

### Added

- **M4 first slice — key helpers, typed design tokens, patterns
  (ADR 0017):** `page.key_scope(record_id)` prefixes explicit keys
  inside the block, and unkeyed fields/submit inside a keyed form
  derive keys from the form key + label slug, so record editors
  need no per-field `key=f"name-{id}"` boilerplate (the Project
  Inbox migrated; drafts stay per-record). `ui.Design(accent=...,
  accent_dark=..., radius=..., density=...)` passed as
  `App(design=...)` re-skins every component in both themes
  through the existing CSS variables — the accent family is
  derived deterministically and contrast-checked at construction
  (button label/badge ≥ 4.5:1, focus ring ≥ 3:1), failing loudly
  with measured ratios. New docs: [PATTERNS.md](docs/PATTERNS.md)
  copy-paste recipes tied to runnable examples, and
  [SUPPORT.md](docs/SUPPORT.md) stating what is actually verified
  (desktop window still unverified). The gallery brands itself via
  `ui.Design` and shows the record-form pattern. Additive only;
  apps using neither feature render identical trees.

- **Desktop mode (preview/spike, ADR 0016):** `app.run_desktop()` and
  `zolvane desktop app.py` run an app in a native pywebview window
  (WebView2 / WKWebView / GTK-WebKit or Qt). pywebview is an
  optional extra (`pip install 'zolvane[desktop]'`), imported
  lazily; the core install is unchanged. The app is served on
  `127.0.0.1` at an ephemeral port behind a per-launch secret gate
  (one-time launch token exchanged for an HttpOnly cookie; generic
  403 for everyone else), which composes with `App(auth=...)`.
  Closing the window shuts the server down. Verified with a fake
  webview against the real loopback server; not yet verified in a
  real window on Windows/macOS/Linux.

## [0.1.0b6] - 2026-12-25

First release on real PyPI (`pip install zolvane`). No code
changes since 0.1.0b5 — this release corrects the package
metadata and documentation for the PyPI debut (homepage now
https://zolvane.vercel.app/, install instructions point at PyPI)
and republishes the independently reviewed M1c code from b5.

## [0.1.0b5] - 2026-12-25

M1c reference-experience release: design tokens (motion,
contrast, control sizing) and additive components for the Project
Inbox workflow (`alert`, `empty_state`, `announce`, selected
buttons, form error summary and dirty indicator). Independently
reviewed (real-browser Chromium checks included, PASS) before
this release was prepared. `0.1.0b5` is prepared for TestPyPI
(`0.1.0b4` is the version on TestPyPI until the b5 upload;
nothing is on real PyPI yet).

> **Visual change vs 0.1.0b4:** existing apps will look slightly
> different with no code changes — essential control borders are
> stronger (inputs, selects, secondary buttons), the light-theme
> focus ring is darker (iris accent, 5.37:1; was 2.98:1, below
> the WCAG 3:1 non-text threshold), buttons/inputs/selects have a
> 40 px minimum height, and components gain short transitions
> (90/150/200 ms motion tokens), all removed under
> `prefers-reduced-motion`.

### Added

- **Reference-experience components (M1c):** additive
  `page.alert(message, variant="info"|"success"|"warning"|"error",
  title=...)` (persistent inline status; error is `role="alert"`,
  other variants `role="status"`, variant named for screen
  readers), `page.empty_state(title, description=...)`
  (`role="status"` no-results panel), `page.announce(message,
  politeness="polite"|"assertive")` (one-shot visually hidden
  live-region effect, capped like toasts), `page.button(...,
  selected=True)` (selection styling + `aria-current="true"` for
  list items), and form opt-ins `page.form(...,
  error_summary=True)` (count + focus-moving link per failing
  field, derived from the same error state) and
  `dirty_indicator=True` ("N unsaved change(s)" from text-field
  drafts, computed in the browser). The Project Inbox example uses
  all of them; see ADR 0015 for what was deferred (live search,
  listbox, adaptive split) and why.
- **Design tokens (M1c):** motion tokens (90/150/200 ms) driving
  all component transitions and modal/toast entrances, removed
  under `prefers-reduced-motion`; `--zv-control-height` (40 px
  minimum for buttons/inputs/selects); completed 4 px spacing
  scale; semantic colour aliases (`canvas`/`layer`/`action`/
  `selection`); tabular numbers for metric/table/slider values.

### Changed

- **Contrast fixes (M1c):** the light-theme focus ring is now the
  iris accent (5.37:1 on the page background; was 2.98:1, below
  the WCAG 3:1 non-text threshold), and essential control borders
  (inputs, selects, secondary buttons) use a new
  `--zv-color-border-strong` token at ≥ 3.08:1 against every
  surface in both themes. Text pairs remain ≥ 4.57:1. Both are
  computed from the CSS by the test suite. Existing apps see
  slightly stronger control borders, a darker light focus ring,
  40 px minimum control height, and short transitions.

### Fixed

- **Upload session-rotation adoption:** the frontend node view
  dropped the session-id callback, so upload responses could not
  adopt a rotated session id (M3b intent); the environment is now
  threaded through whole.

## [0.1.0b4] - 2026-12-25

M2/M3 release: client patch path-copying, stream batching and
protocol-3 sequenced delta frames, an auth hook with
session/principal binding, and session expiry/rotation hardening.
Each change was independently reviewed (real-browser Chromium
checks included) before this release was prepared. `0.1.0b4` is
prepared for TestPyPI (`0.1.0b3` is the version on TestPyPI until
the b4 upload; nothing is on real PyPI yet).

> **Behaviour change vs 0.1.0b3 — secure-by-default session
> bounds:** sessions now die after 24 hours however active they
> are (`session_max_lifetime=86400`) and session ids rotate
> hourly on activity (`session_rotation_interval=3600`, old id
> valid for a 60-second grace window); the 30-minute idle timeout
> is unchanged but now configurable (`session_idle_timeout=1800`).
> Long-lived sessions (e.g. a wall dashboard) reset daily — the
> bundled frontend restarts transparently with a visible notice.
> Opt out per bound with `None`, e.g.
> `App(session_max_lifetime=None, session_rotation_interval=None)`.
> Non-browser clients must adopt the current `session_id` carried
> in replies/responses, or disable rotation. See ADR 0014.

### Added

- **Session expiry + id rotation (M3b):** additive `App` options
  `session_idle_timeout` (default 1800 s — the previous internal
  TTL, now configurable), `session_max_lifetime` (default
  86400 s absolute cap, however active the session is), and
  `session_rotation_interval` (default 3600 s; the id rotates on
  activity, state and principal binding preserved, old id valid
  for a 60-second grace window). Each bound can be disabled with
  `None`. Activity is a validated event, tree fetch, successful
  upload, or stream progress — SSE keep-alives do not count.
  Expired sessions are freed (state/uploads/streams, stream tasks
  cancelled), answer exactly like unknown sessions, and their
  WS/SSE channels terminate within ~15 s; reaping is lazy plus
  connection watchers, no background thread. Replies/responses
  carry the current `session_id`; the bundled frontend adopts
  rotated ids transparently and starts a fresh session with a
  visible notice on expiry. Behaviour change vs 0.1.0b3:
  sessions now die at 24 h by default and ids rotate hourly —
  see ADR 0014 for the trade-offs and opt-outs.

- **Auth hook + session/principal separation (M3a):** additive
  `App(auth=callable)` — the hook receives an `AuthRequest`
  (method, path, headers, cookies, client host; new export) and
  returns the principal identity or `None`/`False` to reject
  (sync or async). Sessions bind to the principal at creation
  (rejection → generic 401, no slot consumed) and every
  session-scoped request re-checks it — tree, upload (before the
  body is read), SSE connect and keep-alive re-check, WebSocket
  handshake and every message — with a constant-time comparison
  and identical generic 403 refusals, so a stolen session id
  alone is not enough and revocation takes effect on the next
  event. Hook exceptions/invalid returns fail closed (generic
  500; only the exception type is logged). `page.principal`
  exposes the bound identity to builders/handlers; optional
  `max_sessions_per_principal` caps live sessions per principal.
  No auth hook = pre-M3a bearer behaviour exactly; the framework
  sets no auth cookies and has no built-in login (ADR 0013). No
  frontend change (same-origin cookie transport already applies).

### Changed

- **Sequenced stream delta frames (M2b step 2, protocol 3):** SSE
  `stream` frames for protocol-3 sessions are now
  `{key, seq, chunk}` deltas instead of carrying the full
  accumulated `text`; `seq` numbers frames per stream key from 1
  for the session's life, and tree snapshots render the published
  prefix with its `stream_seq`. The frontend appends deltas only
  in exact sequence — duplicates are ignored, gaps/unknown keys
  resync from the tree (which now re-renders authoritatively), and
  SSE reconnects resync — so text is never guessed. Terminal
  `refresh`/`error` events carry `{key, seq, length}` metadata
  instead of full text. Protocol-1/2 sessions keep legacy full-text
  frames (with `seq` added), and the frontend falls back to
  protocol 2 against an older server. Measured
  (`benchmarks/cost_fixtures.py`, 1,000 × 4 B chunks): slow
  producer 2,068,000 B → **65,893 B**; rapid batched + delta
  **4,240 B in 4 frames**. Decision record:
  `docs/DECISIONS/0012`. No public Python API change.
- **Stream chunks are batched server-side (M2b step 1):** SSE
  `stream` frames are coalesced — one frame per 50 ms window or
  1,024 pending characters, whichever first — instead of one frame
  per yielded chunk. Terminal events (done, generator error,
  buffer cap, cancellation) flush pending text immediately, and
  ordering, final text and the `{key, chunk, text}` wire format
  are unchanged (`chunk` is the coalesced delta since the previous
  frame; `text` is still the full accumulated buffer). Measured
  (`benchmarks/cost_fixtures.py`, 1,000 × 4 B chunks): a rapid
  producer drops from 2,068,000 B in 1,000 frames to 14,392 B in
  4 frames; a producer slower than the window still flushes per
  chunk, so slow streams are unchanged until sequenced delta
  frames (M2b step 2). No public API or frontend change.
- **Client patch application is path-copying (M2a):** applying a
  protocol-2 patch (and stream-text updates) no longer deep-clones
  the whole UI tree via JSON. Only ancestors of changed nodes are
  copied; untouched subtrees keep reference identity, and a patch
  that changes nothing returns the current tree unchanged. Wire
  format and op semantics are identical, including ignoring ops of
  an unknown kind (a newer server talking to an older cached
  frontend degrades instead of crashing). Measured (Node, median of
  50, `benchmarks/patch_apply_bench.ts`, which measures the inlined
  clone-based reference too): single-prop patch on a 3,000-node
  tree ~2.1 ms → ~0.013 ms; on 322 nodes ~0.22 ms → ~0.01 ms.

## [0.1.0b3] - 2026-12-25

M0-lite/M1 release: Project Inbox reference example and baseline
evidence, session-id log redaction, accessible tabs with form
focus/error linkage, and the small-screen overflow fix. Each change
was independently reviewed (real-browser Chromium checks included)
before this release was prepared. `0.1.0b2` was prepared but never
published; b3 supersedes it and is prepared for TestPyPI
(`0.1.0b1` is the version on TestPyPI until the b3 upload; nothing
is on real PyPI yet).

### Added

- **Accessible tabs + form focus (M1a):** tab groups now follow the
  ARIA tabs pattern with manual activation — named tablist (new
  optional `page.tab_group(label=...)`, additive; default "Tabs"),
  stable tab/panel DOM ids with `aria-controls`/`aria-labelledby`,
  empty hidden panel shells for inactive tabs, one roving tab stop,
  ArrowLeft/Right (RTL-aware) and Home/End move focus without
  dispatching, Enter/Space/click activate exactly once, and focus
  survives delayed or failed selection replies (keyboard focus is
  tracked separately from server selection). Validation errors are
  now linked to their field via `aria-describedby` (with
  `aria-invalid`) on every field kind, and when a form submit's
  reply lands focus moves to the first invalid field, or back to
  the submit button on success, instead of landing on `<body>`.
  Decision record: `docs/DECISIONS/0011`. Server selection model
  and wire format unchanged.

- **Project Inbox example** (`examples/project_inbox.py`): record
  list/search/detail editor built on the public API only (47 logical
  UI lines, no CSS/JS), with behaviour tests. Eleventh example.
- **M0 baseline evidence** (`docs/next/M0-baseline.md`,
  `benchmarks/cost_fixtures.py`, `benchmarks/log_exposure_check.py`):
  measured patch costs (322 nodes: 140 B patch vs 25,530 B tree;
  3,000 nodes: 141 B vs 241,911 B), measured stream cost (current
  chunk+accumulated-text format: 2,068,000 B of SSE frames for
  1,000×4 B chunks), synthetic-ID log-exposure check confirming
  session ids appear in default uvicorn access logs, and a tabs
  accessibility audit. No framework behaviour changes.

### Fixed

- **M1a fix pass (reviewer CHANGES REQUIRED):** focus after a fast
  keyboard submit could land on the Save button instead of the
  invalid field. Root cause: only click/submit sends were queued
  for reply correlation, so a blur-commit `change` reply arriving
  after the submit retired the submit's busy state before its own
  reply (carrying the validation errors) landed, and form focus
  resolved against the pre-error tree. Every send is now queued
  FIFO (the server answers each event exactly once, in order);
  only click/submit show busy state. Also: the selected tab panel
  is a tab stop only when it has no focusable descendants, and
  re-entering a tablist lands on the selected tab rather than the
  last-focused inactive header (APG). Decision record 0011
  amended. Independently retested in Chromium (fast flow, no
  pause, twice): focus lands on the invalid field.
- **Small-screen overflow:** pages no longer overflow horizontally
  at 320/390px widths. Root cause was the missing
  `box-sizing: border-box` — `width: 100%` controls overflowed by
  their padding and border — compounded by no `overflow-wrap` for
  long unbreakable strings, table wraps and grid/row children that
  could not shrink below content size, and tab-header/dataframe-
  footer rows that could not wrap. Framework CSS only; wide tables
  still scroll locally inside their container. Independently
  verified in Chromium at 320/390px and 200% text (emulated via
  root font-size doubling, not browser zoom): zero page-wide
  overflow across the Inbox, gallery, dashboard and admin
  examples, no desktop regression.
- **Log redaction (M1b):** session ids are bearer credentials sent
  in API/WebSocket/SSE request paths, and uvicorn's default access
  log printed them in full on every ID-bearing route; app error
  lines also included the raw id. `create_app` now installs a
  redaction filter on the uvicorn access/error and app loggers
  (paths log as `/api/sessions/<redacted>/...`, `/ws/<redacted>`,
  method/status preserved) and app lines carry a short correlation
  tag (`sess:xxxxxxxx`) instead of the id. Covers the CLI and
  embedded use; no public API change. Reverse-proxy logs remain
  outside framework control and still see the raw path — see
  `docs/THREAT_MODEL.md`.
- **Docs truthfulness:** README/GUIDE now state plainly that
  `0.1.0b1` is the version on TestPyPI today, `0.1.0b2` was
  prepared but never published, and `0.1.0b3` is prepared for
  TestPyPI with nothing on real PyPI yet; GUIDE no longer claims the
  session id never appears in a URL (it is sent in API/WebSocket/
  SSE request paths and therefore lands in default access logs).

## [0.1.0b2] - 2026-12-12

Release-credibility batch after the 12 December expert panel
re-review (8.5/10): documentation, package metadata and test-suite
warnings. No framework behaviour changes.

### Changed

- **README truth pass:** the README (also the package long
  description) no longer contradicts the beta — the "pre-alpha / not
  on PyPI yet" quickstart warning is replaced by the working
  TestPyPI install command, and the limitations section now
  describes the real beta (single worker and in-memory state,
  bearer session credentials with no built-in auth, Dockerfile and
  browser smoke CI-verified, `docker-compose.yml` itself unrun,
  Python 3.10–3.14 tested, name clearance pending). The same
  alignment was applied to `docs/GUIDE.md`, `docs/DEPLOYMENT.md`,
  `docs/ARCHITECTURE.md` and `docs/ROADMAP.md` (dated historical
  status notes untouched).
- **Classifier:** `Development Status :: 2 - Pre-Alpha` →
  `Development Status :: 4 - Beta`, matching the published beta.
- **Dev extras:** `httpx` → `httpx2` (starlette.testclient
  deprecated httpx in favour of httpx2); the test suite and
  benchmark now import httpx2.
- **Python 3.14 verified:** the full suite passes on CPython 3.14
  (286 passed, 7 skipped; all dependencies install from wheels);
  the 3.14 classifier is added and a CI matrix entry is prepared
  for the maintainer's workflow upload.

### Fixed

- **Test-suite warnings eliminated:** the `zolvane.cli`
  RuntimeWarning in `test_main_guard_runs_module` (the `__main__`
  guard is now proven by a real `python -m zolvane.cli` subprocess
  instead of in-process runpy re-execution) and the
  StarletteDeprecationWarning from `starlette.testclient` using
  httpx (fixed by the httpx2 migration above), and a tarfile
  extraction DeprecationWarning in the packaging tests (explicit
  PEP 706 `filter="data"`). The suite now runs with an empty
  warnings summary.

## [0.1.0b1] - 2026-12-09

### Added

- **Phase 10 quality gates & documentation:**
  - **Coverage gate:** `pytest-cov` joins the dev extras and
    `pyproject.toml` gains `[tool.coverage]` configuration.
    `cli.py` coverage was raised from 68% to 100% with 13 new
    tests (the serve paths with `uvicorn.run` stubbed — plain,
    `--reload`, `--open` wiring, uvicorn `OSError`; the `--reload`
    ASGI factory; the browser-opener poll loop; the `__main__`
    guard; the loader's no-loader branch; main()'s in-process
    port-in-use refusal), taking the measured total from 88% to
    91%. The CI test step is now
    `pytest --cov=zolvane --cov-fail-under=90`.
  - **README:** the Quickstart now warns *before* the install
    command that the package is not on PyPI yet, with
    checkout-based install routes (build the wheel, or
    `pip install -e ".[dev]"`); the development setup lists
    `ruff format --check src tests`, matching what CI enforces.
  - **`.env.example`** at the repo root: `ZOLVANE_HOST` /
    `ZOLVANE_PORT` with defaults and flag precedence, plus a note
    on the internal reload variable.
  - **CI, prepared locally — takes effect when the maintainer
    uploads `.github/workflows/ci.yml`** (workflow files cannot be
    pushed by the automation): all `actions/*` references pinned
    to commit SHAs (`checkout` v4.4.0, `setup-python` v5.6.0,
    `setup-node` v4.4.0; SHAs resolved from the GitHub API); a
    new `browser` job (Playwright/Chromium smoke test against the
    packaged wheel; script `tests/browser/smoke_counter.py`) and
    a new `docker` job (image build + `/health` smoke). **Both
    jobs are prepared, not yet run:** browser E2E remains
    unclaimed and the Dockerfile keeps its UNVERIFIED label until
    their first green CI run.

- **Phase 9 hardening — per-client session cap and HTTP Origin
  checks:**
  - **`App(..., max_sessions_per_client=100)`** (keyword-only,
    positive int, validated like the other caps): session creation
    beyond one client's share of live sessions is refused with
    HTTP 503, so a single client can no longer fill the global
    `max_sessions` cap and deny everyone else. The client is
    identified by its direct peer address as the server sees it —
    behind a reverse proxy that is the proxy unless the server runs
    with `--proxy-headers` (see `docs/THREAT_MODEL.md`).
  - **Origin checks on state-creating HTTP:** `POST /api/sessions`
    and the upload endpoint now apply the WebSocket handshake's
    Origin policy — a present-but-mismatched `Origin` is refused
    with HTTP 403 (a malformed one is refused cleanly, never a
    500); a missing `Origin` (non-browser clients) stays allowed.

- **Phase 7 documentation & example gallery** (docs accuracy
  approach recorded in ADR 0010):
  - **User guide** (`docs/GUIDE.md`): installation, quickstart, and
    every core concept — the re-render execution model and patch
    protocol in plain terms, per-session state, the input
    return-value model and commit semantics, handlers, the
    positional-identity caveat and `key=`, theming, forms &
    validation, uploads, streaming, deployment pointers, and the
    honest limits.
  - **API reference** (`docs/API.md`): every public name — the
    `App` constructor (incl. the Phase 6 caps), every `Page`
    method with signature/parameters/returns, `UploadedFile`, and
    `zolvane.validators`.
  - **Tutorials** (`docs/TUTORIALS.md`): an interactive dashboard
    built step by step (metrics → dataframe → charts → sidebar
    filters) and a streaming chat app (generator streaming → prompt
    input → transcript). Every step is a complete runnable app.
  - **Four new examples**: `examples/dashboard.py` (analytics
    dashboard with sidebar filters, metric deltas, dataframe,
    charts), `examples/ai_chat.py` (chat UI, canned streaming
    replies, per-exchange stream keys), `examples/admin.py` (tabs,
    users dataframe, modal-confirmed delete, validated settings
    form), `examples/education.py` (quiz with progress and
    scoring). `examples/README.md` is now a gallery index.
  - **Documentation tests** (ADR 0010): API completeness is
    introspected from the package and checked against `API.md`;
    every Python block in the guide/tutorials compiles, and blocks
    that build an app are executed; every example is smoke-tested
    (loads + builds its initial tree).
  - **README** rewritten to Phases 2–7 reality, with an honest
    limitations section; `docs/README.md` indexes all the docs.

- **Phase 6 quality, security, accessibility, performance**
  (recorded in ADR 0009; threat model in `docs/THREAT_MODEL.md`):
  - **Resource caps on `App(...)`** (keyword-only, server-enforced):
    `max_sessions=1000` (creation beyond the cap → 503, expired
    sessions reaped before counting), `max_upload_bytes_per_session=
    50_000_000` (an upload crossing the session's total held bytes →
    413; replacing a file frees its old bytes),
    `max_stream_chars=1_000_000` (the crossing chunk is truncated and
    the stream ends with the SSE `error` event),
    `max_concurrent_streams=4` (extra stream starts refused with an
    SSE `error` event).
  - **Security headers on every HTTP response:**
    `X-Content-Type-Options: nosniff`, `Referrer-Policy: no-referrer`,
    and a Content-Security-Policy the app verifiably works under
    (`script-src 'self'` — no inline scripts; `style-src 'self'
    'unsafe-inline'` for React style attributes; `img-src 'self'
    data:`; `frame-ancestors 'self'`; see ADR 0009).
  - **WebSocket origin check:** a handshake whose `Origin` does not
    match `Host` is rejected (1008) before accept; a missing `Origin`
    (non-browser clients) is allowed.
  - **`docs/THREAT_MODEL.md`** — assets, actors, trust boundaries, the
    bearer-session model and its consequences, mitigations, and what
    is explicitly out of scope (authentication, TLS and network rate
    limiting are deployer responsibilities).
  - **Measured performance:** `benchmarks/benchmark.py` (real server:
    session creation, WS round-trips for both protocols, 50
    concurrent sessions, tracemalloc memory per session) with results
    and method in `docs/PERFORMANCE.md` — on the dev sandbox:
    creation ~1.9 ms mean, round-trip ~1 ms, ~600 clicks/s at 50
    concurrent sessions, ~25 KiB traced state per gallery session.
  - **CI:** an explicit WCAG contrast step and a benchmark smoke step
    (tiny parameters, completion only — no timing assertions).

- **Phase 5 CLI, packaging & deployment** (recorded in ADR 0008):
  - **Wheel bundles the built frontend:** a hatchling custom build
    hook (`hatch_build.py`, wheel-target only) runs `npm ci && npm
    run build` at wheel-build time and force-includes the result as
    `zolvane/static` in the wheel (or reuses a pre-staged
    `src/zolvane/static/`, e.g. from the multi-stage Dockerfile).
    The wheel is 124,593 B (frontend JS 243.52 kB / CSS 12.97 kB);
    the sdist is ≈185 kB (89 files). `pip install zolvane` from a locally
    built wheel now runs the counter and greeting examples with no
    Node present — verified live (real frontend served, no
    placeholder, WebSocket click increments the counter).
  - **Loud failure, never a silent frontend-less wheel:** a wheel
    build with no Node/npm (and no pre-staged frontend) fails with a
    clear error; a failed frontend build fails the wheel build. The
    sdist stays buildable without Node (it carries the frontend
    source, the lockfile and `hatch_build.py`), and a wheel built
    from the sdist still bundles the frontend.
  - **Hardened `zolvane run`:** `--reload` (uvicorn reloader via a
    factory that re-loads the app file), `--open` (opens the URL once
    the server answers), `--proxy-headers` (trust `X-Forwarded-*`
    behind a trusted proxy only), `ZOLVANE_HOST` / `ZOLVANE_PORT`
    env defaults, `--version`, and `--workers` refusing anything but
    `1` with a clear error (sessions live in process memory — see
    `docs/DEPLOYMENT.md`). Port-in-use is refused before starting
    (exit 1); import failures keep showing the underlying error.
  - **Health check:** `GET /health` returns `{"status": "ok"}` —
    a liveness check for proxies, systemd and Docker.
  - **Deployment guides:** `docs/DEPLOYMENT.md` (direct run, nginx
    with WebSocket upgrade + unbuffered SSE, systemd unit, health
    check, the single-worker limitation stated plainly, auth/rate
    limiting in front) and a multi-stage `Dockerfile` +
    `docker-compose.yml` (Node stage builds the frontend, Python
    stage stages it for the build hook). The Docker files are
    **unverified** — no Docker is available in the development
    environment — and CI deliberately has no Docker job until they
    are verified.
  - **CI packaging job:** builds the wheel, installs it in a fresh
    venv and runs the packaging tests, which serve the examples with
    Node removed from the server process's PATH (and assert Node is
    genuinely unreachable there). Packaging tests live in
    `tests/packaging/` and are gated behind
    `ZOLVANE_PACKAGING_TESTS=1` (slow — real builds).

### Fixed

- **Wheel build from a staged frontend died on a duplicate path —
  the Docker build was broken** (found by the CI `docker` job's
  first run, 2026-12-09): the multi-stage Dockerfile stages the
  built frontend at `src/zolvane/static/` and runs
  `pip install .`, and the build hook force-includes that directory
  into the wheel. But hatchling's package enumeration follows
  `.gitignore`, and the Dockerfile's COPY set contains neither
  `.git` nor `.gitignore` — so in the Docker tree the staged files
  were *also* enumerated as package files, and the wheel build
  died with `ValueError: A second file is being added to the wheel
  archive at the same path: zolvane/static/index.html`. The wheel
  target in `pyproject.toml` now excludes `src/zolvane/static`
  from enumeration unconditionally (mirroring the sdist target,
  which already did), so the hook's force-include is the single
  source of the staged files in any tree. Regression tests in
  `tests/packaging/test_wheel.py`: a new test builds a wheel from
  a valid hand-staged frontend in a copied tree with no `.git`
  *and no `.gitignore`*, with Node off PATH (the Docker
  condition), and asserts the staged files land in the wheel; the
  incomplete-staging test now pins its failure to the hook's
  validation wording ("assets/ directory is missing") and asserts
  the duplicate-path error is absent, so it cannot pass for the
  wrong reason. The Dockerfile itself is unchanged and **remains
  UNVERIFIED** until a CI `docker` run goes green.
- **CI verification completed (2026-12-09):** the follow-up CI run
  on the fixed head was fully green across all six jobs — the
  `docker` job built the image and passed its `/health` smoke, and
  the `browser` job passed — so the Dockerfile is verified and its
  UNVERIFIED label is retired in the Dockerfile, DEPLOYMENT.md and
  PROJECT_STATUS.md (the compose file itself remains unrun).
- **Phase 9 hardening batch** (the static findings of the external
  expert panel review of 2026-12-07, addressed test-first — each
  problem was demonstrated against the pre-fix code before fixing):
  - **Concurrent dispatches on one session could interleave:** two
    connections sharing a session id (or a dispatch racing a
    streaming generator's completion render) could run handler
    bodies concurrently against the session's registries. Sessions
    now own an `asyncio.Lock`; dispatch and the stream-completion
    render hold it. The lock is never held while a generator runs,
    so a long stream never blocks interaction.
  - **Sync `dispatch_event` hung on a cross-loop contended lock**
    (Phase 9 independent-review finding S1): if the session lock was
    held by an async dispatch on another thread's event loop, the
    synchronous wrapper's fresh loop waited for a wakeup that can
    never cross loops — the call hung forever, even past the
    holder's release. The wrapper now checks the lock first and
    raises `DispatchError` immediately in that case. (Mixing sync
    and async dispatch on one session across threads remains
    unsupported; the server's own HTTP/WebSocket path never uses
    the sync wrapper and was never affected.)
  - **Oversize chunked uploads were consumed in full before being
    rejected:** with no `Content-Length`, the old exact check ran
    only after the whole body arrived. The upload body is now
    counted at the ASGI receive level and reading stops with
    HTTP 413 as soon as the limit is crossed.
  - **Unbounded queues and WebSocket messages:** SSE subscriber
    queues and the stream producer queue are bounded at 1000 items;
    a subscriber that does not consume is dropped (its stream ends
    and the client re-syncs) instead of growing memory without
    bound, and publishers never block on it. WebSocket messages
    over 1 MiB get an error reply and a 1009 close.
  - **Frontend — session restore crossed pages:** a session id
    stored by one page of an app was restored on another page of
    the same app (same tab), rendering the wrong page's tree. The
    stored path is now kept alongside the id and restore only
    happens when it matches the current path.
  - **Frontend — one reply cleared every busy button:** the busy
    state was a single id cleared by any reply; with two sends in
    flight the second button stopped looking busy early. Busy ids
    are now a FIFO-matched set.
  - **Frontend — slider drags flooded the server:** every pointer
    movement sent a change event (a full server round-trip each).
    Slider sends are now coalesced — at most one per 100 ms during
    a drag, with the final value flushed exactly once on release;
    the thumb tracks the drag locally in the meantime.
  - **Frontend — modal stack reshuffled on re-render:** the focus
    trap's effect depended on the node object (a fresh object every
    tree), so every render re-registered open modals and could
    reorder the stack when tree order differed from open order —
    Escape could close the wrong modal. The effect is now keyed on
    the modal's stable element id.
  - **CLI loader left failed modules in `sys.modules`:** a module
    that raised during import stayed registered half-initialised,
    poisoning later imports and `--reload` retries; it is now
    removed before the error propagates. A module defining several
    distinct `App` instances with none named `app` now fails with a
    clear "multiple" error instead of silently serving the first.
  - **`select()` internals:** the stale-value reset (a stored value
    that fell out of the current options) used a duplicated id
    derivation and mutated session state before the element
    existed. It now runs through `_add_input`'s sanitize hook on
    the element's real allocated id. No behaviour change.

- **Phase 8 confirmed-fix batch** (the five bugs confirmed by the
  external expert panel review of 2026-12-07, each independently
  reproduced before fixing):
  - **Hidden handlers were dispatchable (High):** elements built
    into a sink — children of a *closed* modal, content of an
    *inactive* tab — registered handlers even though they never
    reach the rendered tree, and dispatch only checked the registry,
    so a client that guessed a (positional, predictable) element id
    could invoke a handler it could not see. Dispatch now rejects
    any element id not present in the session's current rendered
    tree (`element ... is not in the current tree`). Id consumption
    is unchanged: a closed modal still consumes its positional id,
    so toggling still never shifts ids. `docs/THREAT_MODEL.md`
    updated: the gap moved from "Known limitations" to the
    mitigations table. The same rule was then extended to form
    submits (found by the independent static review, confirmed by
    probe during verification): a submit's `values` payload could
    still write — and validate — a form field built into a sink,
    because fields register with their form even when not rendered.
    `_dispatch_submit` now only stores and validates fields present
    in the rendered tree; payload values for hidden fields are
    silently ignored (consistent with how unknown, disabled and
    file-upload fields were already treated), and a hidden field's
    validator can no longer block a legitimate submit.
  - **IPv6 port check always reported "in use":** the CLI's
    `_port_in_use()` always opened an `AF_INET` socket, so binding
    an IPv6 host (`::`, `::1`) raised `OSError` for the
    address-family mismatch and was misreported as a busy port.
    The socket family is now chosen from the host.
  - **`table()`/`dataframe()` silently dropped data:** the header
    came from the first dict row's keys only, so a key appearing
    first in a later row vanished (value included). The header is
    now the union of all rows' keys in first-seen order; explicit
    `columns` still win, and missing keys still render as the same
    empty cells as before.
  - **Dataframe `None` ordering flipped with direction:** `None`
    sorted last ascending but first descending. Rows whose
    sort-column value is `None` now stay last in both directions,
    in their original relative order.
  - **Hygiene:** the unused `pydantic` dependency is removed (it
    was declared but never imported); Starlette is capped
    (`>=0.37,<2`) so a future major cannot arrive by silent drift;
    the pytest-asyncio fixture loop scope is pinned explicitly
    (`asyncio_default_fixture_loop_scope = "function"`), silencing
    its deprecation warning; API responses (`/api/*`) now carry
    `Cache-Control: no-store` — static frontend assets are
    unaffected and stay cacheable; Dependabot is configured
    (`.github/dependabot.yml`: weekly pip, npm and github-actions
    updates).
- **SSE keep-alive broken on Python 3.10** (found by the first full
  CI run, 2026-12-05): the events endpoint caught the builtin
  `TimeoutError` around `asyncio.wait_for`, but on Python 3.10
  `wait_for` raises `asyncio.TimeoutError` — a distinct class until
  the two were unified in 3.11 — so the keep-alive was never sent and
  the stream died with a timeout error. The handler now catches
  `asyncio.TimeoutError` (an alias of the builtin from 3.11 on, so
  the fix is correct on every supported version). CI on 3.11–3.13,
  the frontend job and the packaging job were green; the 3.10 job is
  the regression guard for this class of bug.
- **SSE integration test hung on Python 3.10** (found while
  verifying the fix above; reproduced locally on CPython 3.10.22):
  with the keep-alive fixed, the stream correctly stays open — and
  Starlette 1.7's test transport (the version pip resolves for
  Python 3.10; newer Starlette requires a newer Python) blocks
  forever when a test enters `TestClient.stream` over an infinite
  SSE response. The application itself was never at fault: the
  real-server e2e tests exercise the same endpoint on 3.10 without
  issue. The one affected test now drives a real uvicorn server
  instead of the test transport. Full suite on 3.10 after the
  change: 230 passed + 6 skipped in ~22 s (previously: hang).
- **Phase 7 independent-review fixes** (docs and examples only; no
  framework code changed):
  - **ai_chat keyword matching is whole-word:** the canned replies
    matched keywords as substrings, so "Which planet…?", "What do
    they think…?" and "…architecture" all wrongly returned the
    greeting. The prompt is now tokenised and keywords match whole
    words in every branch, with a regression test covering the probe
    sentences and real greetings.
  - **Empty chat sends toast instead of streaming:** in
    `examples/ai_chat.py` and Tutorial 2 (Steps 2–3), clicking Send
    with an empty prompt streamed the "Type a message…" warning into
    the reply buffer, where the next real answer appended after it.
    The Send handler is now chosen at render time — an empty prompt
    registers a plain handler that shows the warning as a toast, so
    no stream key is consumed.
  - **Docs guarantee prose matches the tests:** the GUIDE and
    TUTORIALS headers and ADR 0010 no longer overclaim what the
    documentation tests enforce — API completeness is checked by
    name presence, App-building blocks are executed at module level
    only (builders/handlers are not invoked), and the rest is
    compile-only. The checks are described, accurately, as
    deliberately structural, not semantic.
  - **API reference:** the `page.table` entry now states the header
    comes from the first row's keys (keys appearing only in later
    rows are dropped; missing keys render as empty cells).
  - **Guide wording:** the session-state section no longer says
    "treat session URLs like credentials" — session ids live in
    `sessionStorage`, not URLs; the text now gives the accurate
    bearer-capability statement.
  - **README limitations** now include the two gaps the guide
    already disclosed: no stream-buffer reset API, and no
    radio-group component.
  - **PROJECT_STATUS** quotes the sdist size approximately
    (the gzip layer drifts a few bytes between builds).

- **Phase 6 independent-review fixes** (no frozen v1 behaviour changed):
  - **Malformed WebSocket `Origin` no longer crashes the handshake:**
    an Origin that `urlsplit` cannot parse (e.g. `http://[::1`)
    raised `ValueError` out of the WebSocket endpoint; it is now
    treated as an origin mismatch and refused cleanly (close 1008
    before accept). Covered by a new integration test and a
    real-server probe (handshake refused, no server traceback).
  - **Capped-stream event consistency:** when a stream hit
    `max_stream_chars`, the final `stream` event published the full
    untruncated chunk next to the truncated `text`; it now publishes
    only the chunk portion that survived truncation, so
    `{key, chunk, text}` stays consistent.
  - **Failed initial render frees its session-cap slot:** session
    creation discards the just-created session when the first render
    raises, instead of leaving it live (and counted against
    `max_sessions`) until idle expiry.
  - **Contrast check covers metric deltas:** the four metric-delta
    direction pairs (success/danger on surface and raised surface,
    both themes) were added to the computed WCAG check — 25 pairs,
    all ≥ 4.5:1.
  - **`theme-init.js` comment** corrected to reference
    `src/theme.tsx` (was `src/theme.ts`).

- **Phase 6 accessibility & frontend fixes:**
  - **Modal focus trap:** Tab/Shift+Tab now cycle inside the open
    dialog, and Escape closes only the **topmost** modal when several
    are open (previously every open modal's Escape listener fired and
    one press closed them all). Focus restore to the opener is
    unchanged.
  - **Error toasts are assertive:** error-variant toasts render
    `role="alert"` (implicit `aria-live="assertive"`); info/success
    stay polite `role="status"`.
  - **Theme flash:** a tiny external boot script (`theme-init.js`,
    loaded in `<head>`) sets `data-theme` from the stored choice / OS
    preference before first paint; `data-theme="light"` in
    `index.html` is now only the no-JavaScript fallback. The script
    is external so the CSP needs no inline-script exception.
  - **`prefers-reduced-motion`:** spinner animation and the
    progress-bar transition are disabled under the media query.
  - **Metric delta colouring:** positive deltas render in the success
    colour, negative in danger, zero/unparseable in neutral muted —
    previously every delta was success-green.
  - **`styleFor` custom properties:** `--*` style keys are passed
    through verbatim (kebab-to-camel conversion corrupted them), and
    non-string style values are ignored rather than coerced.
  - **DraftInput double-fire:** an Enter commit followed by a blur
    before the server's reply landed sent the same `change` twice
    (running `on_change` twice); the duplicate is now suppressed.
  - **WCAG contrast:** the light theme's `--zv-color-warning` token
    was darkened `#b25e09` → `#9c5206` after the new computed
    contrast check found warning badge text at 4.02:1 (< 4.5:1 AA);
    all 21 checked text pairs in both themes now pass ≥ 4.5:1.
  - **SSE keep-alives no longer postpone session expiry:** the
    events channel's keep-alive comments do not touch the session;
    expiry is driven by real activity only (previously an idle SSE
    connection kept its session alive forever).

- **Phase 5 independent-review fixes** (no frozen v1 behaviour changed):
  - **Staged frontend is validated before inclusion (S1):** the
    hatch build hook now verifies a pre-staged
    `src/zolvane/static/` (and, for symmetry, a freshly built
    `frontend/dist`) before force-including it — `index.html` must
    exist, `assets/` must exist, and every local `src`/`href`
    referenced by `index.html` must resolve to a file inside the
    staged directory. An incomplete staging fails the wheel build
    with a loud error naming the missing piece instead of shipping
    a UI whose JS/CSS 404 (regression-tested with a fake staged
    `index.html` and no `assets/`).
  - **Docker image no longer runs as root (S2):** the Python stage
    creates a dedicated `zolvane` user and `USER`s it before `CMD`
    (port 8000 needs no privilege). Docker remains **unverified** —
    no Docker is available in the development environment.
  - **Documentation accuracy:** the `.gitignore` staging comment
    now states the hook force-includes the staged directory
    (it never copies anything into `src/zolvane/static/`), and the
    sdist file count in PROJECT_STATUS.md is corrected to the
    counted value (89 files).

- **Phase 4 independent-review fixes:**
  - **Differ cross-parent moves (Blocker):** an element that moves to
    a different parent between renders now falls back to a full-tree
    reply instead of being diffed in place, which corrupted the
    client's tree; duplicate element ids anywhere in a tree (not just
    among siblings) also fall back.
  - **Upload size enforcement:** an oversize `Content-Length` is now
    rejected with 413 before the multipart body is parsed (the exact
    post-read check remains as the backstop).
  - **Streaming failures are visible:** a generator that raises
    mid-stream now produces an SSE `error` event with a generic
    message (no traceback) that the frontend shows in its error
    banner, instead of the partial output silently looking final.
  - **Change-validation gating:** a field's validator no longer runs
    on `change` before the field has been validated (an error state
    or a submit attempt on its form) — changing a field in a
    never-submitted form cannot produce a validation error anymore.
  - **Protocol strictness:** session creation rejects a `protocol`
    of `2.0` or `True`; only the ints 1 and 2 are accepted.
  - **Documentation accuracy:** the upload "never touches disk" claim
    was wrong above ~1 MB (the multipart parser spools large parts to
    a temp file); docs now state that upload bytes are held in
    session memory and never persisted or written to a path by the
    framework, with the transport spooling noted. `accept=` is
    documented as a hint-level check (extension + client-asserted
    content type, no sniffing — not a security boundary) and
    `UploadedFile.name` as attacker-controlled metadata.

### Added

- **Phase 4 interactivity & state** (additive extensions to the frozen
  v1 API, recorded in ADR 0007):
  - **Protocol-2 patch replies (opt-in):** session creation accepts
    `"protocol": 2`; event replies become `{"type": "patch", "ops":
    [...]}` whenever the new tree differ's ops (`update_props`,
    `replace`, `insert`, `remove`, matched by element id) encode
    smaller than the full tree — with an automatic full-tree fallback.
    Protocol 1 (default) is byte-identical to before. Measured: a
    one-node change on a 322-node tree patches in 110 B vs 31,364 B
    (0.35%; budget ≤ 10%, test-enforced).
  - **Forms & validation:** `page.form(on_submit=...)` context manager
    and `page.submit_button(...)`; inputs accept `validate=` callables
    and the new `zolvane.validators` module (`required`, `min_length`,
    `max_length`, `email`, `number_range`, exported as
    `ui.validators`). Submit stores the form's values, validates every
    field server-side, and calls `on_submit` only when all pass;
    failures return as `error` props rendered under the fields with
    `aria-invalid`/`role="alert"`, and a later `change` re-validates
    the edited field.
  - **File upload:** `page.file_upload(label, accept=None,
    max_bytes=5_000_000, on_change=None)` returning an in-memory
    `UploadedFile` (`name`/`size`/`content_type`/`read()`/`text()`);
    multipart POST to `/api/sessions/{id}/upload` with per-element
    size (413) and accept (400) enforcement; bytes are held in
    session memory (never persisted by the framework; the multipart
    transport may transiently spool large parts while parsing).
    New runtime dependency: `python-multipart`.
  - **Streaming (SSE):** `GET /api/sessions/{id}/events` event stream;
    generator button handlers (`on_click=gen_fn, stream_into="key"`)
    run in a worker thread and stream chunks into
    `page.stream_output(key)` buffers (server-side, reconnect-safe),
    ending with a `refresh` event; coroutine handlers are awaited;
    async generator handlers get a clear dispatch error.
  - **Deferred Phase 3 components:** `page.tab_group()`/`page.tab()`
    (sink-built inactive tabs, id-stable), `page.sidebar()` (app-shell
    `<aside>` layout), `page.dataframe(...)` (server-side sorting and
    pagination on `table` semantics).
  - **Built-in charts:** `page.chart("bar"|"line", data)` — minimal,
    dependency-free inline SVG charts with `role="img"`, an aria-label
    summary and a visually hidden data table.
  - **Loading state:** while a click/submit reply is outstanding, the
    clicked button is disabled with `aria-busy` and a spinner.
  - New examples: `examples/streaming.py`, `examples/form.py`,
    `examples/upload.py`, all driven live in verification.

- **Phase 3 design system & core components** (additive extensions to the
  frozen v1 API, recorded in ADR 0006):
  - `key=` on every interactive element — key-derived element ids immune
    to conditional-element shifts (the ADR 0005 remedy), with a headline
    key-stability test.
  - Layout containers as context managers — `row`, `column`, `card`,
    `grid(columns=1..6)` — with recursive tree children and a recursive
    frontend renderer; responsive collapse on narrow screens.
  - Typography/display: `heading(level=1..3)`, `badge`, `divider`,
    `metric`, `table` (dict or list rows, real `<table>`), `image` with
    a required `alt` parameter.
  - Inputs: `textarea`, `number_input`, `select`, `checkbox`, `slider`;
    `text_input` gains `placeholder`/`disabled`; `button` gains
    `variant` (`primary`/`secondary`/`danger`) and `disabled`. Wire
    change values stay strings; the server coerces/validates them per
    element (numbers parse, select membership, slider clamping).
  - Feedback: `page.toast(...)` one-shot effects delivered in the reply's
    `effects` list and shown in an `aria-live` toast region; `progress`
    (progressbar ARIA) and `spinner`.
  - Modal dialogs: `page.modal(id, title)` container plus
    `open_modal`/`close_modal` helpers; `role="dialog"` rendering with
    close button, backdrop-click and Escape close events.
  - Theming: complete `--zv-*` token sets for light and dark (parity
    enforced by styling tests), `App(theme="system"|"light"|"dark")`,
    and a built-in theme toggle persisting to `localStorage`.
  - Optional styling hooks `classes=`/`style=` on every element;
    `examples/gallery.py` exercising every component interactively.

### Changed

- **API v1 freeze (ADR 0005):** `Page.title()` renamed to
  `Page.heading()` — it emits an `<h1>`, and `title` already means the
  application title in `App(title=...)`. The wire node type is renamed
  to `heading` as well. No backwards-compatibility alias: the rename
  landed before the freeze, so `heading` is the only name. The counter
  example's handler now reads/writes `page.state` inside the handler
  instead of relying on a render-time closure value, and the
  `text_input` docstring now states that change events fire on
  blur/Enter, not per keystroke.

### Fixed

- **Phase 3 review fixes** (independent review: APPROVE WITH FIXES, one
  blocker; no frozen v1 behaviour changed):
  - **Modal toggling shifted element ids (blocker):** a closed modal
    consumed no positional id, so opening it shifted the ids of its
    children and of every following element, migrating stored input
    values between inputs. The modal node now consumes a positional id
    in both the open and closed states; ids and values are stable
    across open/close (regression-tested in the reviewer's probe shape).
  - **Non-finite numbers poisoned sessions:** `nan` / `inf` / `-inf`
    and overflowing numeric literals (`1e999`, huge integers) sent to
    `number_input` or `slider` are now rejected as dispatch errors,
    leaving the stored value unchanged and the tree strict-JSON
    serialisable.
  - **Disabled inputs are enforced server-side:** `text_input` records
    `disabled` in its input spec, and a crafted `change` event to a
    disabled input is rejected instead of stored.
  - **`table()` mixed rows:** rows mixing dicts and lists now raise
    `ValueError` instead of silently dropping the list rows; ragged
    list rows are padded with empty strings to a uniform width.
  - **Modal focus management:** opening a dialog moves focus into it
    and closing restores focus to the previously focused element (a
    full focus trap remains Phase 6 scope).
  - **Toast flood cap:** at most 20 toasts may be queued per session;
    further `page.toast()` calls are dropped silently until the queue
    drains.
- **Zombie WebSocket:** an open WebSocket connection could keep
  dispatching events after its session had expired, because the session
  was only checked at connect time. The server now re-validates the
  session on every message; an expired session gets an error reply and
  a clean close. Covered by a regression test with a short session TTL.
- **Duplicate page registration:** registering the same path twice with
  `@app.page` silently overwrote the first page. It now raises
  `ValueError` at registration time.

### Added

- Phase 2 core runtime (vertical slice): `zolvane.App` / `zolvane.Page`
  public API with `heading`, `text`, `button` and `text_input` elements;
  per-session state in a `SessionStore` (secure random session ids, idle
  expiry, isolation by construction); Starlette server with
  `POST /api/sessions`, `GET /api/sessions/{id}/tree` and a WebSocket
  event channel with full-tree re-rendering; a real React frontend that
  renders the UI tree, dispatches click/change events, shows server errors
  and reconnects with backoff + tree restore; a working
  `zolvane run app.py` CLI (module loader with clear error messages);
  `examples/counter.py` and `examples/greeting.py`; unit, integration
  (including the session-isolation headline test) and real-server tests.
- Phase 1 engineering foundation: project governance documents (README,
  CONTRIBUTING, CODE_OF_CONDUCT, SECURITY), Python packaging with hatchling
  and `src/` layout, CLI stub, React + TypeScript + Vite frontend scaffold
  with CSS-variable design tokens, pytest/Vitest smoke tests, GitHub Actions
  CI, architecture documentation and ADRs 0001–0004.

## [0.1.0.dev0] - 2026-12-01

### Added

- Initial project skeleton. No runtime features yet.
