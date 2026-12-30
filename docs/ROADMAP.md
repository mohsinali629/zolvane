# Zolvane Roadmap

Phases from the Mode A project plan. A phase is complete only when its
acceptance criteria are met and verified — never before.

**Current state (2026-12-31):** 0.1.0b11 is prepared for release
(Studio phase 2); 0.1.0b10 is published on PyPI
(`pip install zolvane`; b3–b5 were on TestPyPI, b6–b10 on PyPI), CI is
fully green, and the master-plan milestones M0–M4, M1c, the desktop
spike and the M6 Studio spike are closed with independent review. The
phase notes below are dated history; where a note says a release or a
component is pending, this header and PROJECT_STATUS.md supersede it.
Studio phase 2 (nested containers, undo/redo; ADR 0021) ships
in 0.1.0b11. Next candidates: stream
cancel/reset and client resync, deployment profiles, and external
developer trials.

## Phase 0 — Research, planning, naming ✅

Competitor analysis (Streamlit, NiceGUI, Gradio, Shiny for Python, Reflex,
Solara, Panel, Dash), architecture evaluation, product naming with
collision checks.

**Acceptance criteria:** Mode A report delivered with all 15 required
sections; exactly five names proposed with checks; one name selected by the
maintainer (Zolvane, 2026-12-01); no code written before name selection.

## Phase 1 — Engineering foundation ✅ (this phase)

Governance files, packaging, frontend scaffold, test infrastructure, CI,
architecture docs and ADRs. No runtime features.

**Acceptance criteria:** `python -m build` produces wheel + sdist; pytest
passes; ruff clean; CI workflow defined for Python 3.10–3.13 and the
frontend; ADRs 0001–0004 recorded; PROJECT_STATUS.md reflects real test
results.

## Phase 2 — Core runtime vertical slice (implemented 2026-12-01)

One page, a handful of components (text, heading, button, input), per-session
state, WebSocket event round-trip, `zolvane run app.py` CLI, one example app
running end to end in a real browser.

**Acceptance criteria:** a counter app and a form app work end to end;
two concurrent sessions provably isolated (automated test); API prototype
frozen after DX review + contract tests; reconnection restores the tree.

**Status note (2026-12-01):** the runtime slice is implemented and verified
(counter + greeting apps end to end over real HTTP/WebSocket, automated
session-isolation test, reconnection restores the tree via
`GET /api/sessions/{id}/tree`). The API freeze is **done**: the DX review
returned *freeze with changes*, the fixes were applied (including the
`Page.title()` → `Page.heading()` rename and the zombie-WebSocket fix),
and the v1 API is frozen in ADR 0005. One criterion is still open: a
real-browser run — no browser is available in the development environment
yet, so the end-to-end evidence is a real uvicorn server test plus jsdom
renderer tests, not a browser test.

## Phase 3 — Design system & core components ✅ (implemented 2026-12-01)

Token-based design system completed; layout components (row, column, card,
grid — **tabs/sidebar deferred**, see the status note), inputs, data display
(table — **dataframe deferred**, see the status note), feedback (toast,
spinner, progress), modal dialogs, light/dark themes.

**Acceptance criteria:** component gallery example renders all components in
both themes; visual/accessibility checks pass; no Tailwind classes required
from Python.

**Status note (2026-12-01):** implemented and verified — design tokens
completed for both themes (parity enforced by styling tests), layout
primitives (row/column/card/grid), the full input set, data display
(table/metric/badge/image), feedback (toast effects, progress, spinner),
modal dialogs, `key=` element identity (the ADR 0005 remedy), styling
hooks, and the built-in theme toggle; additions recorded in ADR 0006.
The gallery example renders every component and was driven live over
HTTP/WebSocket. Two scope notes: tabs/sidebar from the original list are
deferred (the layout primitives cover the MVP layouts; tabs are a Phase 4
candidate alongside forms), and "both themes" is verified by token-parity
styling tests plus jsdom rendering — a real-browser visual pass remains
open with the Phase 2 browser-E2E item.

## Phase 4 — Interactivity & state ✅ (implemented 2026-12-01)

Fine-grained reactivity, callbacks, forms & validation, file upload,
streaming (SSE), charts integration.

**Acceptance criteria:** streaming example (token-by-token) works; form
validation errors round-trip; large state updates stay within the measured
performance budget.

**Status note (2026-12-01):** implemented and verified — opt-in
protocol-2 patch replies (tree differ with full-tree fallback; measured
budget: a one-text-change patch on a 322-node tree is 110 B vs a
31,364 B tree reply = 0.35%, budget ≤ 10%, covered by an automated
test), forms & validation (`page.form`/`submit_button`, `validate=`,
`zolvane.validators`), file upload (multipart endpoint, in-memory
`UploadedFile`), SSE streaming with generator handlers (worker-thread
execution) plus async handlers, and the deferred Phase 3 components
(tabs, sidebar, dataframe) and built-in bar/line charts (ADR 0007).
The streaming, form and upload examples were driven live against real
uvicorn servers (SSE chunk order, validation round-trip, upload
round-trip, protocol-2 patch vs protocol-1 tree). A real-browser E2E
run remains open with the Phase 2/3/6 item — no browser is available
in the development environment.

## Phase 5 — CLI, packaging, deployment ✅ (implemented 2026-12-02)

`zolvane run` hardened (reload, host/port flags), wheel bundles the built
frontend automatically, deployment guides (single-worker ASGI behind a
reverse proxy, Docker example).

**Acceptance criteria:** `pip install zolvane` from a locally built wheel
runs the Phase 2 examples with no Node present; packaging test in CI.

**Status note (2026-12-02):** implemented and verified — a hatchling
custom build hook (`hatch_build.py`) builds the React frontend at
wheel-build time and force-includes it as `zolvane/static` in the
wheel (wheel 124,593 B; frontend JS 243.52 kB / CSS 12.97 kB); a wheel
build without Node fails loudly with a clear error, the sdist builds
without Node and carries the frontend source, and a wheel built from
the sdist still bundles the frontend (ADR 0008). The headline proof
ran live: the wheel installed in a fresh venv serves the counter and
greeting examples with Node absent from the server process's PATH —
real frontend, no placeholder, WebSocket click increments the counter.
`zolvane run` gained `--reload`, `--open`, `--proxy-headers`,
`ZOLVANE_HOST`/`ZOLVANE_PORT` env defaults, `--workers` refusing
anything but 1, port-in-use and import-failure errors, and
`--version`; `GET /health` added as a liveness check.
`docs/DEPLOYMENT.md` covers direct runs, nginx (WebSocket + unbuffered
SSE), systemd and Docker; the CI `packaging` job runs the packaging
tests. One honest gap: the Dockerfile + compose file are **unverified**
(no Docker in the development environment) — marked as such in the
docs and in PROJECT_STATUS, with no CI Docker job until they are
verified. Browser E2E remains open with the Phase 2/3/6 item.

## Phase 6 — Quality, security, accessibility, performance ✅ (implemented 2026-12-04)

Full test matrix (unit, integration, API contract, session isolation,
browser E2E, reconnection, packaging, performance, security), threat review,
a11y audit, measured performance benchmarks published honestly.

**Acceptance criteria:** all mandatory test categories exist and pass in CI;
benchmarks measured on stated hardware, not estimated; security review
findings resolved or documented.

**Status note (2026-12-04):** implemented and verified — the
accumulated hardening list is closed (ADR 0009): four `App(...)`
resource caps (live sessions → 503, per-session upload quota → 413,
stream buffer cap and per-session stream concurrency cap, both
ending/refusing with the SSE `error` event), security headers with a
Content-Security-Policy the app verifiably works under, a WebSocket
Origin/Host check, SSE keep-alives no longer counting as session
activity, and `docs/THREAT_MODEL.md` (bearer-session model,
mitigations, deployer responsibilities). Accessibility: full modal
focus trap with topmost-only Escape, assertive error toasts, the
theme-flash boot script, `prefers-reduced-motion`, sign-aware metric
delta colours, `styleFor` custom-property passthrough, the
DraftInput Enter+blur double-fire fix, and a **computed** WCAG
contrast check (21 text token pairs × 2 themes, all ≥ 4.5:1; the
light warning token was darkened to fix the one failure).
Performance: `benchmarks/benchmark.py` measured a real server
(gallery): creation ~1.9 ms mean, WS round-trip ~1 ms (both
protocols), ~600 clicks/s across 50 concurrent sessions, ~25 KiB
traced state per session — full method and figures in
docs/PERFORMANCE.md. One criterion remains honestly open: **browser
E2E** — no browser/Playwright exists in the development environment,
so the matrix is complete except that row, exactly as in Phases 2–5.
The Docker example likewise remains unverified (no Docker).

## Phase 7 — Documentation & examples ✅ (implemented 2026-12-05)

User guide, API reference, tutorials, example gallery (dashboard, AI chat,
analytics, admin, education).

**Acceptance criteria:** every public API documented with a runnable
example; docs build cleanly; a new user can go from install to a deployed
app using only the docs.

**Status note (2026-12-05):** implemented and verified —
`docs/GUIDE.md` (concepts with runnable code), `docs/API.md` (every
public name: `App` incl. the Phase 6 caps, all `Page` methods,
`UploadedFile`, `zolvane.validators`), `docs/TUTORIALS.md` (a
dashboard and a streaming chat app, built step by step — every step
a complete runnable app), `docs/README.md` (index), and four new
examples (`dashboard.py`, `ai_chat.py`, `admin.py`, `education.py`)
alongside the six existing ones. "Docs build cleanly" is enforced
mechanically (ADR 0010): the API reference's completeness is
introspected from the package, every Python block in the guide and
tutorials compiles (and executes when it builds an app), and every
example is smoke-tested. The install → app → deploy path is covered
by GUIDE.md + DEPLOYMENT.md using only the docs. No framework code
changed; the frozen v1 API is untouched. Two gaps the examples had
to work around are recorded in PROJECT_STATUS (no stream-buffer
reset API; no radio-group component — the radio group has since
shipped, in 0.1.0b8).

## Phase 8 — Beta release

0.1.0 beta on TestPyPI → PyPI (only with explicit maintainer authorisation),
release notes, feedback channel.

**Acceptance criteria:** beta published only after explicit authorisation;
known limitations documented, including the single-worker limitation.

**Status note (2026-12-12):** the road was replanned after the
7 December expert panel review — Phase 8 became the confirmed-fix
batch, Phase 9 the hardening batch, Phase 10 quality gates, and
Phase 11 the release track. The beta (`0.1.0b1`) was published to
TestPyPI on 2026-12-09 with the maintainer's explicit authorisation
and install-verified from TestPyPI; the PyPI release is still
pending a second, separate go-ahead. Current state lives in
PROJECT_STATUS.md. **Superseded (2026-12-28):** that go-ahead came —
b6–b10 are published on real PyPI, with 0.1.0b10 current.
