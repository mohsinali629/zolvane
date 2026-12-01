# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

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
