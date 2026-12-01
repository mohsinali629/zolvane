# Zolvane

**Python-first web UI framework — build beautiful interactive web apps in pure Python.**

Zolvane lets you build dashboards, AI apps, analytics tools, internal tools,
admin panels and education apps by writing Python only. No JavaScript to
write, no Node.js to install, no build step to run — the modern frontend is
pre-built and ships inside the Python package.

> **Status:** Phase 1 — engineering foundation. The runtime is not built yet;
> the quickstart below becomes real in Phase 2.

## Features (planned)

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

## Quickstart (coming in Phase 2)

```bash
pip install zolvane
zolvane run app.py
```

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
- [Roadmap](docs/ROADMAP.md)
- [Architecture decisions](docs/DECISIONS/)
- [Project status](PROJECT_STATUS.md)
- [Contributing](CONTRIBUTING.md)

## License

Apache-2.0 — see [LICENSE](LICENSE).
