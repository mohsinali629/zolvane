# Project Status — Zolvane

_Last updated: 2026-12-01 (Phase 1)_

## Current phase

**Phase 1 — Engineering foundation.** No framework runtime features exist
yet; this phase delivers governance, packaging, scaffolding, tests, CI and
documentation only.

## Completed milestones

- **Mode A research & planning** — competitor matrix (Streamlit, NiceGUI,
  Gradio, Shiny for Python, Reflex, Solara, Panel, Dash), architecture
  evaluation, five-name shortlist with collision checks.
- **Naming** — **Zolvane** selected by the maintainer on 2026-12-01.
  (Selection is not legal clearance: registrar, USPTO/EUIPO/WIPO register
  checks and attorney review remain outstanding before any public
  announcement.)
- **Repository inspection (Mode B §B.1)** — target repo
  `mohsinali629/zolvane` contains only a `README.md` ("# zolvane") and one
  initial commit on `main`; the Phase 1 files are prepared locally and will
  extend/replace that README when pushed (push is a separate, later step).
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

## Test status

Verified locally on 2026-12-01 (Python 3.12.3, Node v24.22.1, npm 10.9.4):

| Check | Command | Result |
| ----- | ------- | ------ |
| Build | `python -m build` | ✅ wheel + sdist built (`zolvane-0.1.0.dev0-py3-none-any.whl`, `.tar.gz`) |
| Wheel install + CLI | `pip install dist/*.whl` then `zolvane run app.py` | ✅ imports, `__version__ = 0.1.0.dev0`, CLI stub prints the Phase 2 message, exit 0 |
| Python tests | `pytest` | ✅ 2 passed |
| Lint | `ruff check src tests` | ✅ all checks passed |
| Format | `ruff format --check src tests` | ✅ 5 files already formatted |
| Type check | `mypy src` (strict) | ✅ no issues in 2 source files |
| CI config | YAML parse of `.github/workflows/ci.yml` | ✅ valid YAML (not yet run on GitHub — nothing pushed) |
| Frontend install | `npm install` (in `frontend/`) | ✅ completed |
| Frontend types | `npx tsc --noEmit` (strict) | ✅ OK |
| Frontend tests | `npx vitest run` | ✅ 1 passed |
| Frontend build | `npx vite build` | ✅ built (`dist/index.html` + assets) |
| Frontend lint | `npx eslint .` | ✅ exit 0 |

Note: pytest emits a harmless `pytest-asyncio` deprecation warning about the
default fixture loop scope; to be addressed when async tests land in Phase 2.

## Known limitations

- No runtime: `zolvane run` is a stub that prints a "Phase 2" message.
- The frontend build is not yet wired into the Python wheel (planned in
  Phase 5); for now the frontend builds to `frontend/dist/`.
- Session state design is in-process only → single-worker deployment
  (documented in docs/ARCHITECTURE.md).
- The name has not had legal/trademark clearance yet.

## Next actions — Phase 2 (vertical slice)

1. Prototype the public API in real example apps; freeze after DX review.
2. Implement the ASGI app, session manager and WebSocket transport.
3. Ship text/heading/button/input components with one end-to-end example.
4. Add session-isolation and reconnection tests; wire the CLI for real.
