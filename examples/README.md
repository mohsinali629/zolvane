# Zolvane examples

Two runnable Phase 2 examples, the Phase 3 component gallery, and the
Phase 4 interactivity examples:

| File | What it shows |
| ---- | ------------- |
| `counter.py` | Per-session state + button events: every browser session gets its own counter. |
| `greeting.py` | Text input + button: type a name, commit it (Enter or click elsewhere), click "Say hello". |
| `gallery.py` | Every Phase 3 component on one page: containers (row/column/card/grid), all inputs, table/metric/badges/image, progress driven by the slider, toast buttons, a modal, and the light/dark theme toggle. |
| `streaming.py` | A generator button handler streaming a fake "AI" answer word by word into a `stream_output` region over SSE. |
| `form.py` | A validated form (`page.form` + `validate=` + `ui.validators`): errors round-trip under the fields; the submit handler runs only when everything passes. |
| `upload.py` | File upload: pick a small .txt file and see its name, size and first characters (stored in session memory only). |

## Run an example

From the repository root, in a Python environment with Zolvane installed
in editable/development mode:

```bash
pip install -e ".[dev]"
```

Build the browser frontend once (Node is needed only for this
framework-development step — never to run a packaged app):

```bash
cd frontend
npm install
npm run build
cd ..
```

Then serve an example:

```bash
zolvane run examples/counter.py            # or examples/greeting.py
```

Open <http://127.0.0.1:8000> in your browser. Useful flags:
`zolvane run examples/counter.py --host 127.0.0.1 --port 8000`.

If the frontend has not been built, the server still runs and answers the
JSON/WebSocket API, but `/` serves a placeholder page explaining how to
build the frontend instead of the styled UI.

Open the same URL in a second browser (or a private window) to see session
isolation: each session's counter and greeting are independent.
