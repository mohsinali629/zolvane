# Zolvane

**Python-first web UI framework — build beautiful interactive web apps in pure Python.**

Zolvane lets you build dashboards, AI apps, analytics tools, internal tools,
admin panels and education apps by writing Python only. No JavaScript to
write, no Node.js to install, no build step to run — the modern frontend is
pre-built and ships inside the Python package.

> **Status:** Phase 5 — CLI, packaging & deployment complete. The runtime,
> components, forms, streaming and packaging are built and verified;
> see [Project status](PROJECT_STATUS.md).

## Features

- **Pure Python API** — describe your UI in Python; Zolvane renders a modern
  React frontend for you.
- **Fine-grained reactivity** — state changes update only what changed; no
  full-script reruns.
- **Beautiful by default** — a token-based design system (light & dark) so a
  standard app looks polished with zero styling code.
- **No Node, ever, for app authors** — the frontend is compiled at framework
  build time and bundled into the Python wheel.
- **Real-time by design** — WebSocket events and SSE streaming for live data
  and AI apps.
- **Session isolation by construction** — per-session state is never stored
  in process-global mutable containers.

## Quickstart

```bash
pip install zolvane
zolvane run app.py
```

Then open http://127.0.0.1:8000. No Node.js needed — the frontend is
bundled inside the wheel. (`pip install zolvane` here means installing
a locally built wheel for now; the package is not on PyPI yet — see
[Roadmap](docs/ROADMAP.md).)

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

## Deploying

One process, one worker — sessions live in process memory. Run
`zolvane run app.py --host 0.0.0.0 --port 8000` behind a reverse proxy
(nginx config, systemd unit and a Docker example included) — see
[Deploying Zolvane](docs/DEPLOYMENT.md) for the full guide, including
the single-worker limitation and the health check (`GET /health`).

## Development setup

Python side:

```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -e ".[dev]"
pytest
ruff check src tests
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

- [Architecture](docs/ARCHITECTURE.md)
- [Deploying](docs/DEPLOYMENT.md)
- [Roadmap](docs/ROADMAP.md)
- [Architecture decisions](docs/DECISIONS/)
- [Project status](PROJECT_STATUS.md)
- [Contributing](CONTRIBUTING.md)

## License

Apache-2.0 — see [LICENSE](LICENSE).
