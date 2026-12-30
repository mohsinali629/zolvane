# Zolvane examples

Every example is a complete, runnable app. They are also
smoke-tested: the suite loads each file and builds its initial tree,
so an example that breaks fails CI (see ADR 0010).

| File | What it shows | Concepts |
| ---- | ------------- | -------- |
| `counter.py` | The starter app: every browser session gets its own counter. | `page.state`, button events, per-session isolation |
| `greeting.py` | Type a name, commit it, click for a greeting. | `text_input` return-value model, commit on blur/Enter |
| `gallery.py` | Every component on one interactive page. | Containers, all inputs, table/metric/badges/image, progress, toasts, modal, themes |
| `dashboard.py` | An analytics dashboard whose sidebar filters drive every widget. | `sidebar`, `select`/`slider` filters, `metric` with computed delta, `dataframe`, bar/line `chart`s |
| `ai_chat.py` | A chat UI with a streaming reply from a fake local "assistant". | Generator handlers, `stream_into`, `stream_output`, per-exchange stream keys, transcript in `page.state` |
| `admin.py` | An admin panel: users table, status editing, delete-behind-a-modal, settings form. | `tab_group`/`tab`, `dataframe`, `form` + validators, `modal` confirm, `toast` |
| `education.py` | A quiz with progress and scoring. | `select` as single-choice, `checkbox`, `progress`, `badge`, feedback rendering |
| `form.py` | A validated signup form. | `page.form`, `submit_button`, `validate=`, `ui.validators` |
| `streaming.py` | A generator handler streaming a fake answer word by word. | Generator handlers, SSE, `stream_output` buffer surviving reconnects |
| `upload.py` | Pick a small .txt file; see its name, size and first characters. | `file_upload`, `UploadedFile`, session-memory-only storage |
| `project_inbox.py` | Search, select and edit seeded project records with validation and save feedback (M0-lite baseline fixture). | `page.state` records, keyed list buttons, `form` + `validators.required()`, session-local edits |
| `desktop_counter.py` | The counter in a native desktop window (needs `pip install 'zolvane[desktop]'`). | `app.run_desktop()`, `zolvane desktop`, loopback secret gate |
| `studio.py` | Zolvane Studio: a visual builder that is itself a Zolvane app — palette, nested-container canvas, property editor, undo/redo, live preview, Python export, JSON save/load. | Dogfooding the public API, `page.state` design tree, code generation, `ui.Design` branding |

New to Zolvane? Work through [the tutorials](../docs/TUTORIALS.md)
first — they build a dashboard and a chat app step by step — and
keep [the API reference](../docs/API.md) open.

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
zolvane run examples/counter.py            # or any other file above
```

Open <http://127.0.0.1:8000> in your browser. Useful flags:
`zolvane run examples/counter.py --host 127.0.0.1 --port 8000`.

If the frontend has not been built, the server still runs and answers the
JSON/WebSocket API, but `/` serves a placeholder page explaining how to
build the frontend instead of the styled UI.

Open the same URL in a second browser (or a private window) to see session
isolation: each session's counter, dashboard filters and quiz answers are
independent.
