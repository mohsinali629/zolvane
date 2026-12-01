# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Added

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
