# Tests

- `test_smoke.py` — package import, public API exports, CLI error behaviour.
- `unit/` — UI tree building/serialisation and stable element ids
  (`test_tree.py`), `SessionStore` isolation/expiry basics
  (`test_session_store.py`), WebSocket message validation
  (`test_messages.py`), CLI app loader (`test_cli_load.py`), the
  computed WCAG contrast check over the design tokens
  (`test_contrast.py`, Phase 6), and the documentation accuracy
  tests (`test_docs.py`, Phase 7 / ADR 0010: every public API name
  must appear in `docs/API.md`, and every Python block in the guide
  and tutorials must compile — and execute, when it builds an app).
- `integration/` — Starlette `TestClient` end-to-end tests: session
  creation, click and text-input round trips, **session isolation** (the
  headline test), unknown/malformed sessions and messages, handler
  exceptions, SPA fallback, the Phase 6 security tests
  (`test_phase6_security.py`: session cap, security headers, WebSocket
  origin check, upload quota, expiry with an open modal), and the
  example smoke tests (`test_examples.py`, Phase 7: every
  `examples/*.py` loads and builds its initial tree).
- `e2e/` — real-server tests: boot `zolvane run` under real uvicorn in
  a subprocess and drive it over real HTTP + WebSocket + SSE (counter,
  the Phase 4 examples, and Phase 6: reconnection with state intact,
  session cap/headers/origin check live, stream buffer and concurrency
  caps). This is not a browser test; no browser/Playwright is
  available in the development environment yet (see PROJECT_STATUS.md).
- `../benchmarks/benchmark.py` — the Phase 6 performance benchmark
  (real server, measured numbers; CI runs it as a smoke test with
  tiny parameters and no timing assertions). See docs/PERFORMANCE.md.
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
