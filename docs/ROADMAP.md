# Zolvane Roadmap

Phases from the Mode A project plan. A phase is complete only when its
acceptance criteria are met and verified — never before.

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

## Phase 2 — Core runtime vertical slice

One page, a handful of components (text, heading, button, input), per-session
state, WebSocket event round-trip, `zolvane run app.py` CLI, one example app
running end to end in a real browser.

**Acceptance criteria:** a counter app and a form app work end to end;
two concurrent sessions provably isolated (automated test); API prototype
frozen after DX review + contract tests; reconnection restores the tree.

## Phase 3 — Design system & core components

Token-based design system completed; layout components (row, column, tabs,
sidebar), inputs, data display (table, dataframe), feedback (toast, spinner,
progress), light/dark themes.

**Acceptance criteria:** component gallery example renders all components in
both themes; visual/accessibility checks pass; no Tailwind classes required
from Python.

## Phase 4 — Interactivity & state

Fine-grained reactivity, callbacks, forms & validation, file upload,
streaming (SSE), charts integration.

**Acceptance criteria:** streaming example (token-by-token) works; form
validation errors round-trip; large state updates stay within the measured
performance budget.

## Phase 5 — CLI, packaging, deployment

`zolvane run` hardened (reload, host/port flags), wheel bundles the built
frontend automatically, deployment guides (single-worker ASGI behind a
reverse proxy, Docker example).

**Acceptance criteria:** `pip install zolvane` from a locally built wheel
runs the Phase 2 examples with no Node present; packaging test in CI.

## Phase 6 — Quality, security, accessibility, performance

Full test matrix (unit, integration, API contract, session isolation,
browser E2E, reconnection, packaging, performance, security), threat review,
a11y audit, measured performance benchmarks published honestly.

**Acceptance criteria:** all mandatory test categories exist and pass in CI;
benchmarks measured on stated hardware, not estimated; security review
findings resolved or documented.

## Phase 7 — Documentation & examples

User guide, API reference, tutorials, example gallery (dashboard, AI chat,
analytics, admin, education).

**Acceptance criteria:** every public API documented with a runnable
example; docs build cleanly; a new user can go from install to a deployed
app using only the docs.

## Phase 8 — Beta release

0.1.0 beta on TestPyPI → PyPI (only with explicit maintainer authorisation),
release notes, feedback channel.

**Acceptance criteria:** beta published only after explicit authorisation;
known limitations documented, including the single-worker limitation.
