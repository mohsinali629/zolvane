# 0008. Packaging: hatch build hook bundles the frontend; single-worker deployment

- **Status:** Accepted
- **Date:** 2026-12-02

## Context

ADR 0001 decided the frontend is compiled at framework build time and
shipped inside the Python wheel, but Phases 1–4 never wired that up:
`pyproject.toml` built the wheel from `src/zolvane` only, so the wheel
contained no frontend and the server fell back to the placeholder page
unless the checkout's `frontend/dist` existed. Phase 5 closes that gap
and hardens `zolvane run` and the deployment story. Constraints from
the brief: the wheel build must fail loudly (never silently ship a
frontend-less wheel) when Node is absent; the sdist must stay buildable
without Node; local editable installs must keep working; Docker is a
documented example only.

## Decision

### Wheel layout

- A hatchling **custom build hook** (`hatch_build.py`, scoped to the
  wheel target via `[tool.hatch.build.targets.wheel.hooks.custom]`)
  provides the frontend: if `src/zolvane/static/index.html` is already
  staged (the Docker path) it is reused; otherwise the hook runs
  `npm ci && npm run build` in `frontend/` and force-includes the
  result as `zolvane/static` in the wheel
  (`build_data["force_include"]`). The server already looks for a
  packaged `static/` first (`_discover_frontend_dist`), so no server
  change was needed.
- **Fail loudly:** with no Node/npm and no pre-staged frontend, the
  hook raises a `RuntimeError` with a clear message and the wheel
  build fails. A failed `npm ci` / `npm run build` fails the build
  the same way. Verified: a wheel build with Node removed from PATH
  fails with that error; no wheel file is produced.
- **sdist stays Node-free:** the hook is wheel-target-only, so
  `python -m build --sdist` needs no Node. The sdist carries the
  frontend source, the lockfile and `hatch_build.py`, and a wheel
  built from the sdist still builds and bundles the frontend
  (verified). The staging directory `src/zolvane/static` is excluded
  from the sdist and gitignored.
- Simply copying `frontend/dist` into `src/zolvane/static/` inside the
  hook does **not** work — hatchling has already enumerated the package
  files by then, and the copy is silently left out of the wheel (found
  empirically; the first hook version shipped a 13-file wheel with no
  frontend). `force_include` is the mechanism that actually lands the
  files in the archive.

### CLI

- `zolvane --version` (from `zolvane.__version__`) and
  `zolvane run --help` work.
- `--reload` (uvicorn reloader via the `zolvane.cli:_reload_app`
  factory + `ZOLVANE_RELOAD_APP_FILE` env var, so edits to the app
  file are picked up), `--open` (polls until the server answers, then
  opens the URL in a browser), `--proxy-headers` (uvicorn
  `proxy_headers`, for trusted reverse proxies only),
  `ZOLVANE_HOST` / `ZOLVANE_PORT` env defaults.
- `--workers` accepts only `1` and refuses anything else with a clear
  error: sessions live in process memory, so multi-worker serving
  would silently split sessions across processes. Port-in-use is
  checked before starting (exit 1, clear message); import failures
  keep showing the underlying error (exit 1).

### Deployment

- Single-worker deployment is the only supported model (documented in
  `docs/DEPLOYMENT.md`): one process, no load-balancing across
  replicas, sessions lost on restart, auth/rate-limiting in front
  until Phase 6.
- New `GET /health` endpoint (`{"status": "ok"}`) as a liveness check
  for proxies, systemd and Docker — it answers even without a built
  frontend and says nothing about session health.
- Multi-stage Dockerfile (Node stage builds the frontend, Python
  stage stages it at `src/zolvane/static/` for the hook) + a
  `docker-compose.yml`. **Unverified**: no Docker is available in the
  development environment, so the Dockerfile is marked UNVERIFIED in
  the docs and in PROJECT_STATUS, and CI deliberately has **no**
  Docker job until it is verified.

### Verification

- A CI `packaging` job builds the wheel, installs it in a fresh venv
  and runs the packaging tests with Node removed from the server
  process's PATH. The tests are gated behind
  `ZOLVANE_PACKAGING_TESTS=1` (they run real builds and are slow).
- Measured: wheel 124,593 B (frontend: `index.html` 0.41 kB, JS
  243.52 kB, CSS 12.97 kB); sdist ≈183 kB. Headline proof run live:
  wheel installed in a fresh venv, `zolvane run` on counter +
  greeting with Node absent from PATH — real frontend served (no
  placeholder), WebSocket click increments the counter.

## Consequences

- `pip install zolvane` from a locally built wheel now runs the Phase 2
  examples with no Node present — the Phase 5 acceptance criterion.
- Wheel builds need Node (>= 20) in the building environment (CI,
  release machine, Docker Node stage). App authors still need nothing.
- Editable installs (`pip install -e .`) also run the hook and build
  the frontend — slower installs, but an editable install serves the
  real UI without a separate manual `npm run build`.
- The Docker example is unrun; it must be built and exercised before
  anyone relies on it.

## Alternatives considered

- **Vendoring a pre-built `frontend/dist` into the repo and shipping
  it as package data:** rejected — the built bundle would go stale
  silently and bloat every commit; building at wheel-build time keeps
  one source of truth.
- **Building the frontend at install time (setup.py-style):** rejected
  — that would make *app authors'* installs need Node, violating the
  core product promise.
- **A separate `zolvane-frontend` package on PyPI:** rejected for the
  MVP — one package, one version, no coordination cost.
- **Allowing `--workers N` with a warning:** rejected — a warning is
  easy to miss and the failure mode (sessions silently split) is
  severe; refusal is the honest behaviour.
