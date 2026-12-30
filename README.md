# Zolvane

**Python-first web UI framework — build beautiful interactive web apps in pure Python.**

[![CI](https://github.com/mohsinali629/zolvane/actions/workflows/ci.yml/badge.svg)](https://github.com/mohsinali629/zolvane/actions/workflows/ci.yml)

Zolvane lets you build dashboards, AI apps, analytics tools, internal tools,
admin panels and education apps by writing Python only. No JavaScript to
write, no Node.js to install, no build step to run — the modern frontend is
pre-built and ships inside the Python package.

> **Status:** beta, published on
> [PyPI](https://pypi.org/project/zolvane/) — `pip install zolvane`.
> Runtime, components,
> forms, streaming, packaging,
> hardening, documentation, and quality gates are complete — see
> [Roadmap](docs/ROADMAP.md) and [Project status](PROJECT_STATUS.md).

## Features

- **Pure Python API** — describe your UI in Python; Zolvane renders a modern
  React frontend for you. Frozen v1 API (ADR 0005) with additive,
  documented extensions.
- **Simple execution model, efficient wire** — page builders re-run on the
  server per event; protocol-2 sessions receive small tree **patches**
  instead of whole trees (measured: a one-text-change patch is 0.35% of
  the full tree on a 322-node page).
- **A real component library** — layout (row/column/card/grid/sidebar/tabs),
  inputs (text, number, select, radio group, checkbox, switch, slider,
  textarea, file upload), menus,
  data display (table, sortable/paginated dataframe, metrics, built-in
  bar/line charts), forms with server-side validation (error summary
  and unsaved-changes indicator opt-ins), modals, toasts, inline
  alerts, empty states, and screen-reader announcements.
- **Streaming built in** — generator handlers stream token-by-token output
  over SSE into the page; the buffer is server-side session state and
  survives reconnects. Made for AI-style apps.
- **Beautiful by default** — a token-based design system with complete
  light & dark themes and a computed WCAG contrast check (≥ 4.5:1 for
  text tokens in both themes). No Tailwind classes, ever, from Python.
- **No Node, ever, for app authors** — the frontend is compiled at
  framework build time and bundled into the Python wheel.
- **Session isolation by construction** — per-session state is never stored
  in process-global mutable containers; covered by an automated
  isolation test.
- **Hardened defaults** — server-enforced resource caps (sessions,
  upload bytes, stream size/concurrency), security headers with a strict
  Content-Security-Policy, a WebSocket origin check, and a written
  [threat model](docs/THREAT_MODEL.md).
- **Desktop mode (preview, optional extra)** —
  `pip install 'zolvane[desktop]'` then `app.run_desktop()` or
  `zolvane desktop app.py` runs the same app in a native window
  (pywebview), served on loopback behind a per-launch secret gate.
  The core install pulls no GUI toolkit. Preview: real window
  verified on Windows (2026-12-25); macOS/Linux unverified.

## Quickstart

Zolvane is in beta on PyPI. Install it with:

```bash
pip install zolvane
```

(Earlier pre-releases b3–b5 are on TestPyPI; current releases are on PyPI.)

From a source checkout instead — for framework development, or to
build the wheel yourself:

```bash
git clone https://github.com/mohsinali629/zolvane
cd zolvane
pip install build
python -m build              # wheel build needs Node.js >= 20 (build-time only)
pip install dist/*.whl
# …or, for development: pip install -e ".[dev]"
```

Then write an app and run it:

```bash
zolvane run app.py
```

Then open http://127.0.0.1:8000. No Node.js needed to *run* an app —
the frontend is bundled inside the wheel; Node is only needed to
build the wheel itself (see [Roadmap](docs/ROADMAP.md)).

```python
# app.py
import zolvane as ui

app = ui.App(title="Counter")


@app.page("/")
def counter(page: ui.Page):
    count = page.state.get("count", 0)
    page.heading("Counter")
    page.text(f"Count: {count}")

    def increment():
        page.state["count"] = page.state.get("count", 0) + 1

    page.button("Increment", on_click=increment)
```

More: the [user guide](docs/GUIDE.md) walks through every concept,
and the [tutorials](docs/TUTORIALS.md) build a dashboard and a
streaming chat app step by step.

## Examples

Thirteen runnable apps live in [examples/](examples/README.md): a counter
and greeting, a component gallery, an **analytics dashboard**, a
**streaming AI-chat demo**, an **admin panel**, a **quiz app**, a
**project inbox** record editor, a **visual builder spike** (Studio),
plus form, streaming, upload and desktop demos.

## Deploying

One process, one worker — sessions live in process memory. Run
`zolvane run app.py --host 0.0.0.0 --port 8000` behind a reverse proxy
(nginx config, systemd unit and a Docker example included) — see
[Deploying Zolvane](docs/DEPLOYMENT.md) for the full guide, including
the single-worker limitation and the health check (`GET /health`).
Embedding under a subpath inside a larger Starlette/FastAPI app is
supported via `zolvane.server.create_app(app)` — see the
[guide](docs/GUIDE.md#embedding-under-a-subpath-starlette--fastapi).

## Limitations, honestly

- **Single worker only, in-memory state.** Sessions, uploads and
  stream buffers live in process memory: no multi-worker serving,
  and all of it is lost on restart. This is by design for now — a
  pluggable session store is the planned unlock.
- **No built-in login or user store.** An `App(auth=...)` hook binds
  sessions to a principal your code authenticates (cookie/header),
  and sessions expire and rotate by default — but Zolvane ships no
  login pages, password handling, or user database. Without the
  hook, possession of the session id is the credential. Put rate
  limiting in front of public deployments
  ([threat model](docs/THREAT_MODEL.md)).
- **No stream-buffer reset API** — stream buffers accumulate per key
  for the session's life; apps that need a fresh region per exchange
  use a fresh stream key per exchange (the chat example does exactly
  this).
- **Verified in CI, not locally.** The Dockerfile (image build +
  `/health` smoke) and a real-browser smoke (Playwright/Chromium
  against the packaged wheel) run in GitHub Actions; neither Docker
  nor a browser exists in the development environment.
  `docker-compose.yml` itself has not been run — treat it as a
  reviewed example.
- **Python 3.10–3.14** are tested, all in the CI matrix. Newer
  interpreters may work but are not yet tested.
- **Beta.** The API is additive-only within the beta, but expect
  rough edges; pin an exact version for anything you depend on.

## Development setup

Python side:

```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -e ".[dev]"
pytest
ruff check src tests
ruff format --check src tests
mypy src
python -m build
```

Frontend side (only needed if you work on the framework's own frontend —
app authors never need Node):

```bash
cd frontend
npm install
npm run dev        # Vite dev server
npm run build      # production build
npm test           # Vitest
```

## Documentation

- [Documentation index](docs/README.md)
- [User guide](docs/GUIDE.md)
- [Patterns](docs/PATTERNS.md)
- [Support matrix](docs/SUPPORT.md)
- [Tutorials](docs/TUTORIALS.md)
- [API reference](docs/API.md)
- [Example gallery](examples/README.md)
- [Architecture](docs/ARCHITECTURE.md)
- [Deploying](docs/DEPLOYMENT.md)
- [Performance (measured)](docs/PERFORMANCE.md)
- [Threat model](docs/THREAT_MODEL.md)
- [Roadmap](docs/ROADMAP.md)
- [Architecture decisions](docs/DECISIONS/)
- [Project status](PROJECT_STATUS.md)
- [Contributing](CONTRIBUTING.md)

## License

Apache-2.0 — see [LICENSE](LICENSE).
