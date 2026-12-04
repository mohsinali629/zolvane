# Tests

- `test_smoke.py` — package import, public API exports, CLI error behaviour.
- `unit/` — UI tree building/serialisation and stable element ids
  (`test_tree.py`), `SessionStore` isolation/expiry basics
  (`test_session_store.py`), WebSocket message validation
  (`test_messages.py`), CLI app loader (`test_cli_load.py`).
- `integration/` — Starlette `TestClient` end-to-end tests: session
  creation, click and text-input round trips, **session isolation** (the
  headline test), unknown/malformed sessions and messages, handler
  exceptions, SPA fallback.
- `e2e/` — a real-server test: boots `zolvane run examples/counter.py`
  under real uvicorn in a subprocess and drives it over real HTTP +
  WebSocket. This is not a browser test; no browser/Playwright is
  available in the development environment yet (see PROJECT_STATUS.md).
- `packaging/` — wheel/sdist tests (Phase 5): the wheel bundles the
  frontend, a wheel build without Node fails loudly, the sdist builds
  without Node, and the headline test installs the wheel in a fresh
  venv and serves the counter + greeting examples with Node removed
  from the server process's PATH. Slow (real builds) — skipped unless
  `ZOLVANE_PACKAGING_TESTS=1` is set; the CI packaging job sets it.

Run everything with `pytest` from the repository root (after
`pip install -e ".[dev]"`).

Note: `/tmp` in the development sandbox is a small (512 MB) tmpfs.
The packaging tests create venvs and isolated build environments, so
run them with `TMPDIR` pointed at a roomier disk, e.g.
`TMPDIR=$HOME/workspace/.tmp-packaging pytest tests/packaging`.
