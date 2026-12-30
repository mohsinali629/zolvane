# Zolvane User Guide

_Last updated: 2026-12-05 (Phase 7). Every Python code block in this
guide is real code against the current API — the documentation tests
compile all of them and execute, at module level, the blocks that
construct an app. The checks are deliberately structural, not
semantic (ADR 0010): they prove the snippets compile, run at module
level, and that the API reference covers the public surface by name —
not that builders or handlers behave as the prose describes. The
examples' render tests cover the bundled apps end to end._

Zolvane is a Python-first web UI framework. You describe your app's
interface in Python; Zolvane serves a pre-built React frontend and
keeps it in sync with your Python code over a WebSocket. You never
write JavaScript, and you never need Node.js to run an app — the
frontend is compiled once, at framework build time, and ships inside
the Python wheel.

This guide covers installation, a quickstart, and the core concepts.
For the exhaustive reference see [API.md](API.md); for step-by-step
builds see [TUTORIALS.md](TUTORIALS.md); for production see
[DEPLOYMENT.md](DEPLOYMENT.md).

## Installation

Zolvane requires **Python 3.10 or newer** (3.10–3.14 are tested).
It is in beta on PyPI — install it with:

```bash
pip install zolvane
```

Earlier pre-releases (b3–b5) are on
[TestPyPI](https://test.pypi.org/project/zolvane/); current
releases are on PyPI. The TestPyPI install form is:
`pip install --index-url https://test.pypi.org/simple/ --extra-index-url https://pypi.org/simple/ zolvane`
(the `--extra-index-url` is needed because Zolvane's dependencies
live on PyPI, not TestPyPI).

Alternatively, from a wheel built from this repository:

```bash
python -m build                 # produces dist/*.whl and dist/*.tar.gz
pip install dist/zolvane-*.whl
```

(The wheel build itself needs Node.js ≥ 20 on the *build* machine —
it compiles the frontend and bundles it into the wheel. The machine
that *runs* the app never needs Node.)

From a source checkout (for framework development, or to run the
bundled examples with the styled UI):

```bash
pip install -e ".[dev]"
cd frontend && npm install && npm run build && cd ..
```

With an editable install and no frontend build, the server still runs
and answers the API, but `/` serves a placeholder page explaining how
to build the frontend. An installed wheel always serves the real UI.

## Quickstart

Save this as `app.py`:

```python
import zolvane as ui

app = ui.App(title="Counter")


@app.page("/")
def counter(page: ui.Page) -> None:
    count = page.state.get("count", 0)
    page.heading("Counter")
    page.text(f"Count: {count}")

    def increment() -> None:
        page.state["count"] = page.state.get("count", 0) + 1

    page.button("Increment", on_click=increment)
```

Run it:

```bash
zolvane run app.py
```

Open <http://127.0.0.1:8000>. Click the button: the count goes up.
Open the same URL in a second browser (or a private window): that
visitor gets a *separate* counter, starting at 0. State is per
session, by construction.

That is the whole shape of a Zolvane app: an `App`, page builder
functions registered with `@app.page(path)`, and elements added by
calling methods on the `page` object.

## Core concepts

### Apps and pages

An `App` is a title, an initial theme, resource limits, and a set of
pages. A page is a Python function — the *builder* — that receives a
fresh `Page` object for each render and describes the UI by calling
methods on it:

```python
import zolvane as ui

app = ui.App(title="Two pages")


@app.page("/")
def home(page: ui.Page) -> None:
    page.heading("Home")
    page.text("Welcome.")


@app.page("/about")
def about(page: ui.Page) -> None:
    page.heading("About")
    page.text("A second route, served by the same app.")
```

Registering the same path twice raises `ValueError` — a wiring
mistake should surface at import time, not silently overwrite a page.

### The execution model: builders, handlers, re-rendering

Zolvane's model is deliberately simple:

1. When a browser session starts, the server runs the page's builder
   once. The builder produces a JSON **UI tree** (the elements you
   added, in order) plus a registry of the event handlers you
   attached to them.
2. When the user interacts — clicks a button, commits an input — the
   browser sends an **event** over the WebSocket.
3. The server runs the registered **handler** for that element. The
   handler typically mutates `page.state`.
4. The server **re-runs the builder** and sends the result back. The
   browser displays the new tree.

So you never manipulate the UI directly: you change state (or input
values), and the next render reflects it. The builder always produces
a complete tree. On the wire, sessions that opt in to *protocol 2*
(see below) may receive a small **patch** instead of the whole tree
(protocol 3 adds sequenced stream deltas, below);
the builder model is identical either way — patching is a transport
optimisation, not a different way of writing apps.

Two consequences worth internalising:

- **Builders must be cheap and side-effect-light.** They run on every
  event. Load data in handlers or cache it; don't re-read a database
  on every render unless you mean to.
- **Handlers are looked up in the registry built by the most recent
  render.** A handler closure sees the values the builder computed on
  that render. The safe idiom is to read and write `page.state`
  *inside* the handler body (as the quickstart does), so the handler
  always works on the session's current values.

### Per-session state

`page.state` is a plain `dict` owned by the browser session:

```python
def profile(page: ui.Page) -> None:
    visits = page.state.get("visits", 0) + 1
    page.state["visits"] = visits
    page.text(f"This session has rendered {visits} times.")
```

- State is **never shared** between sessions: there is no API path by
  which one session's dict is visible to another.
- State lives **in the server process's memory**. Sessions expire
  after **30 minutes idle** and **24 hours absolutely** by default
  (both configurable — see *Session lifetime* below), and are gone
  when the process restarts. Persist anything that must survive
  in your own database or files.
- A session id is a **bearer capability**: whoever holds it owns the
  session. The frontend keeps it in the browser's `sessionStorage`,
  so it does not appear in the page URL — but it is sent in API,
  WebSocket and SSE request paths. The framework redacts it from
  the logs it controls (uvicorn access/error logs show
  `/api/sessions/<redacted>/...` and `/ws/<redacted>`; app log
  lines carry a short correlation tag instead of the id). Logs
  outside the framework's control — a reverse proxy's access log,
  for example — still see the raw path, so protect those, and
  treat the id itself like a credential: anyone who obtains it
  can take over the session. See
  [THREAT_MODEL.md](THREAT_MODEL.md).

### Inputs and the return-value model

Every input method **returns the input's current value** — the value
most recently committed by this session's browser, or the default you
passed before the first change:

```python
def greeting(page: ui.Page) -> None:
    name = page.text_input("Your name", value="")
    page.text(f"Hello, {name or 'stranger'}!")
```

There is no separate "read the widget" step: the return value *is*
the model. Inputs differ in **when they commit** — when a change
event fires:

| Input | Commits |
| ----- | ------- |
| `text_input`, `number_input` | On blur or Enter — never per keystroke |
| `textarea` | On blur (Enter inserts a newline) |
| `select`, `checkbox`, `radio_group`, `switch` | Immediately when the value changes |
| `slider` | As it moves, coalesced (Phase 9: at most one event per 100 ms during a drag; the final value is sent on release) |

Wire values are strings; the server coerces and validates them
against the element's recorded spec before storing (numbers parse to
`int`/`float`, select values must be among the options, slider values
clamp into range). An invalid value is rejected and the stored value
is left unchanged.

An input may also take an `on_change` handler. On a change event the
order is: store the new value → re-render → run `on_change` (its
closure reads the *fresh* value from the input's return value) →
re-render → reply.

### Handlers

Handlers are **zero-argument callables** attached to elements:
`on_click=` for buttons, `on_change=` for inputs, `on_submit=` for
forms. Three kinds are supported:

- **Sync functions** — the common case; they run in the event loop,
  so keep them fast.
- **Coroutine functions** (`async def`) — awaited by the dispatcher;
  use them for `await`-based I/O.
- **Generator functions** — only for buttons, and only together with
  `stream_into=`; they produce streamed output (see *Streaming*).

A handler that raises produces a clean error reply to that client;
the traceback is logged server-side only, and the session stays
usable.

### Element identity: positional ids and `key=`

Elements are identified by ids. By default an id is the element's
position in builder call order (`el-0`, `el-1`, …). That is stable
across re-renders *of the same builder path* — but a **conditional
element can shift it**: if your builder sometimes emits an extra
element before an input, the input's id moves, and with it the stored
value and handler binding for that id.

The remedy is `key=`, accepted by every interactive element:

```python
def inbox(page: ui.Page) -> None:
    if page.state.get("show_banner"):
        page.text("You have unread messages.")
    page.button("Mark all read", on_click=mark_read, key="mark-read")
```

A keyed element's id is `key-<key>` — derived from the key, not its
position — so conditional elements elsewhere can never shift its
identity, value or handler. Keys must match
`[A-Za-z0-9][A-Za-z0-9_-]*` and be unique within a render. Rule of
thumb: key any interactive element that sits after conditional
content. Framework widgets (`dataframe`, `tab_group`) accept `key=`
for the same reason: their internal state is keyed by element id.

For record editors, `page.key_scope(...)` removes the per-field
key boilerplate: explicit keys inside the block are prefixed with
the scope, and unkeyed fields inside a **keyed form** derive their
keys from the form key plus a slug of their label:

```python
with page.key_scope(selected["id"]):
    with page.form(on_submit=save, key="edit",
                   error_summary=True, dirty_indicator=True):
        name = page.text_input("Project name", value=selected["name"])
        page.submit_button("Save changes")
```

Each record's drafts stay separate (`key-<id>--edit--project-name`)
with no `key=f"name-{id}"` on every field. Scope parts are
slugified, scopes nest, and explicit `key=` always wins. Renaming
a label changes a derived identity — like renaming a manual key —
so key fields whose labels are unstable or duplicated. See the
master/detail recipe in [PATTERNS.md](PATTERNS.md).

### Layout and components

Containers are context managers; elements built inside the `with`
block become the container's children:

```python
def layout(page: ui.Page) -> None:
    with page.grid(columns=2):
        with page.card(title="Left"):
            page.text("First column.")
        with page.card(title="Right"):
            page.text("Second column.")
```

The library (full details in [API.md](API.md)):

- **Layout:** `row`, `column`, `card`, `grid`, `sidebar`, `tab_group`
  / `tab`, `modal`
- **Display:** `heading`, `text`, `badge`, `divider`, `metric`,
  `table`, `dataframe`, `chart`, `image`
- **Inputs:** `text_input`, `textarea`, `number_input`, `select`,
  `checkbox`, `radio_group`, `switch`, `slider`, `file_upload`
- **Actions & feedback:** `button`, `menu`, `submit_button`,
  `toast`, `progress`, `spinner`, `stream_output`

### Choice controls and menus

Three components cover the shapes `select`/`checkbox`/`button`
don't (M4, ADR 0018):

- **`page.radio_group(label, options)`** — single choice from a
  small, visible set. Options are strings or
  `{"value": ..., "label": ..., "disabled": ...}` mappings.
  Arrow keys move *and* select (the APG radio pattern), skipping
  disabled options; it is a form field like `select`, with
  `help=` text and `validate=` support.
- **`page.switch(label)`** — the immediate-effect boolean:
  notifications on/off, a feature toggle. Use `checkbox` instead
  when the value is one field among many in a form being filled
  in. Space/Enter toggles; it is a form field like `checkbox`.
- **`page.menu(label, items)`** — a button opening a menu of
  actions: `(label, handler)` tuples, or mappings with
  `disabled`/`danger`. Full APG menu keyboard model (arrows,
  Home/End, typeahead, Escape refocuses the button). Items
  dispatch through the same rendered-tree check as buttons, and
  a disabled item registers no handler at all.

```python
plan = page.radio_group("Plan", ["Free", "Pro"], key="plan")
notify = page.switch("Notifications", value=True, key="notify")
page.menu("Actions", [
    ("Rename", rename),
    {"label": "Delete", "on_click": delete, "danger": True},
])
```

All three are live in the
[gallery](../examples/gallery.py) ("Choice controls & menu").

### Styling hooks and theming

Components are designed to look good with **no styling code at all**.
Every element additionally accepts two optional hooks: `classes=`
(extra CSS class names, for your own stylesheet) and `style=` (a
dict of CSS properties with kebab-case names, e.g.
`{"margin-top": "1rem"}`). You never need Tailwind classes — the
design system is a set of CSS-variable tokens (`--zv-*`) with
complete light and dark themes.

The app picks the initial theme:

```python
import zolvane as ui

app = ui.App(title="Reports", theme="dark")
```

`theme` is `"system"` (default — follow the visitor's OS setting),
`"light"` or `"dark"`. The built-in sun/moon toggle in the app shell
lets a visitor override it; their choice is stored in the browser and
wins on later visits.

One-change branding is typed, not CSS: `ui.Design` derives the
accent family (hover/soft/on-accent/focus) for both themes and
contrast-checks it at startup, so an unreadable brand colour fails
loudly with the measured ratios instead of shipping:

```python
import zolvane as ui

app = ui.App(
    title="Reports",
    design=ui.Design(accent="#0f766e", radius="rounded", density="touch"),
)
```

`radius` is `"sharp"`/`"rounded"`/`"pill"`; `density` is
`"compact"`/`"comfortable"`/`"touch"` (36/40/44 px controls);
`accent_dark=` overrides the derived dark-theme accent.

The tokens include the iris accent pair, semantic aliases
(`--zv-color-canvas`, `--zv-color-layer`, `--zv-color-action`,
`--zv-color-selection`), a 4 px spacing scale, 4/8/12 px radii, a
40 px standard control height, and motion tokens (90 ms feedback,
150 ms state change, 200 ms entrance). Transitions use the motion
tokens and are removed entirely under `prefers-reduced-motion`.
Text token pairs meet WCAG AA contrast (≥ 4.5:1) in both themes,
and essential non-text boundaries (focus ring, control borders)
meet ≥ 3:1 — both are computed from the CSS by the test suite, not
asserted by eye.

### Forms and validation

`page.form(...)` groups inputs into a validated form. Inputs inside
the block register as fields; a `submit_button` inside it submits:

```python
import zolvane as ui

app = ui.App(title="Sign up")


@app.page("/")
def signup(page: ui.Page) -> None:
    page.heading("Sign up")

    def submit() -> None:
        page.state["summary"] = f"Welcome, {name}! ({email})"
        page.toast("Signed up successfully.", variant="success")

    with page.form(on_submit=submit):
        name = page.text_input("Name", validate=ui.validators.required())
        email = page.text_input("Email", validate=ui.validators.email())
        page.submit_button("Sign up")

    if page.state.get("summary"):
        page.text(str(page.state["summary"]))
```

On submit, the server stores the collected values, runs each field's
`validate=` callable, and calls `on_submit` **only if every field
passes**. A failing field's error is rendered under the field and
linked to it for assistive technology; keyboard focus moves to the
first invalid field (back to the submit button on success). After
a failed submit, editing a field re-validates that field so errors
clear as the user fixes them. Before any submit attempt, editing a
field never produces an error.

For longer forms, `page.form(..., error_summary=True)` adds an
error summary above the fields while any field has an error — a
count plus one link per failing field that moves focus to it — and
`dirty_indicator=True` shows an "N unsaved change(s)" line while
text fields hold unsubmitted drafts. Both are opt-in; the Inbox
example (`examples/project_inbox.py`) uses both.

`ui.validators` provides `required()`, `min_length(n)`,
`max_length(n)`, `email()` and `number_range(min, max)`; a validator
is any callable `(value) -> str | None` (error message or `None`), so
your own functions work too. Most built-ins treat an empty value as
*absent* and pass it — combine with `required()` for mandatory
fields. One `validate=` per field is the current model; chain checks
inside your own callable if a field needs several.

### File uploads

```python
import zolvane as ui

app = ui.App(title="Upload")


@app.page("/")
def main(page: ui.Page) -> None:
    page.heading("Upload a text file")
    uploaded = page.file_upload("Choose a .txt file", accept=".txt", max_bytes=10_000)
    if uploaded is None:
        page.text("No file uploaded yet.")
    else:
        page.text(f"{uploaded.name} — {uploaded.size} bytes ({uploaded.content_type})")
        page.text(f"First characters: {uploaded.text()[:40]!r}")
```

`file_upload` returns an `UploadedFile` (`name`, `size`,
`content_type`, `read()`, `text()`) or `None`. The bytes are held in
the session's memory and dropped when the session expires; the
framework never persists them. Two honest warnings, also in the API
reference: the `accept=` check is a **hint** (filename extension +
client-asserted content type, no content sniffing — not a security
boundary), and `UploadedFile.name` is attacker-controlled metadata —
never use it as a filesystem path unsanitised. The total bytes a
session holds across all uploads are capped by the app's
`max_upload_bytes_per_session` limit (below).

### Streaming

A button whose handler is a **generator function** streams its
yielded chunks into a `stream_output` region, token by token:

```python
import time
from collections.abc import Iterator

import zolvane as ui

app = ui.App(title="Streaming")


def generate() -> Iterator[str]:
    for word in "Streaming yields chunks one at a time.".split():
        yield word + " "
        time.sleep(0.05)


@app.page("/")
def main(page: ui.Page) -> None:
    page.heading("Streaming")
    page.stream_output("answer")
    page.button("Generate", on_click=generate, stream_into="answer")
```

The generator runs in a worker thread (a sleeping generator never
blocks the event loop); each chunk is appended to a **server-side
buffer** for the stream key and published over SSE in coalesced
batches (one frame per 50 ms or 1,024 pending characters, whichever
first; the final text always flushes immediately when the generator
finishes or fails). Frames are sequenced deltas (protocol 3): the
browser appends them in order, and if one is ever missed — a dropped
connection, a late join — it resyncs from the server-side buffer
instead of guessing, so the full text survives reconnects. When the
generator finishes, the page re-renders. If it raises, an error
event is published and shown in the page's error banner — a partial
buffer never silently looks like a finished stream. One exception: a
subscriber dropped for falling behind (its SSE queue filled up)
also misses a stream's terminal error event, and on reconnect it
re-syncs to the partial buffer without the error banner. Note the current
limits: buffers accumulate per key for the session's life (there is
no clear/reset API yet — examples that need a fresh region per
exchange use a fresh key per exchange), and a second click appends
to the same buffer. Buffers are capped per key by
`max_stream_chars`, and concurrent streams per session by
`max_concurrent_streams`.

### Feedback: toasts, alerts, announcements, modals, progress

`page.toast(message, variant=...)` queues a one-shot notification
(`info` / `success` / `error`) delivered with the current reply,
exactly once. `page.alert(message, variant=..., title=...)` is the
persistent counterpart: an inline status panel (`info` / `success`
/ `warning` / `error`) that stays until the builder stops rendering
it — a saved confirmation or a record warning. When a list or
search has nothing to show, `page.empty_state(title,
description=...)` renders a designed "nothing here" panel instead
of a bare paragraph, and its appearance is announced to screen
readers. For an outcome sighted users see from the layout change
itself but screen-reader users would miss ("3 projects found"),
`page.announce(message)` queues a visually hidden live-region
announcement from a handler; if the outcome deserves a visible
message too, the toast/alert already announces, so do not do both.
A list item that is currently selected can say so:
`page.button(..., selected=True)` renders the selection styling
with `aria-current="true"`. `page.modal(modal_id, title)` is a container whose
visibility is framework state, flipped with `page.open_modal(id)` /
`page.close_modal(id)` — typically from button handlers; the built-in
close button, a backdrop click and Escape also close it, and focus
is trapped inside while it is open. `page.progress(value, max=...)`
renders a determinate bar; `page.spinner(label)` an indeterminate
loading indicator.

### Authentication (optional)

By default a session id is a bearer credential: whoever presents
it owns the session. If your deployment already knows who the
visitor is — a login service or reverse proxy that sets a cookie,
or proxy-injected identity headers — pass an `auth` hook and
Zolvane binds each session to that identity (the *principal*):

```python
import zolvane as ui


def auth(request: ui.AuthRequest) -> str | None:
    # The cookie was set by your login service / proxy; Zolvane
    # never sets auth cookies itself. Return the principal
    # identity, or None to reject.
    return request.cookie("session_user")


app = ui.App(title="Team dashboard", auth=auth,
             max_sessions_per_principal=5)


@app.page("/")
def home(page: ui.Page) -> None:
    page.heading(f"Hello, {page.principal}")
```

The hook runs at session creation (rejection → HTTP 401, no
session created) and again on every session-scoped request —
WebSocket handshake and each message, SSE connect and keep-alive
re-check, upload, tree fetch — where the returned principal must
match the session's. A stolen session id without the principal's
credentials gets a generic 403; revoked credentials stop working
on the next event. Hook exceptions fail closed. Keep the hook
cheap (it runs per event; cache inside it if it hits a database),
and never log header/cookie values — they are credentials.

`page.principal` is the bound identity string (`None` without a
hook): render per-user UI from it and authorise actions in your
handlers. It is not a user record and carries no roles — mapping
it to accounts and permissions is your app's job. There is still
no built-in login, user store, or cookie issuance; see
[DEPLOYMENT.md](DEPLOYMENT.md) for cookie-flag guidance and
[THREAT_MODEL.md](THREAT_MODEL.md) for what this does and does not
close.

### Session lifetime

By default (M3b) a session expires after 30 minutes without
activity (`session_idle_timeout=1800`) and 24 hours after creation
however active it is (`session_max_lifetime=86400`), and its id
rotates hourly on activity (`session_rotation_interval=3600`) —
the frontend adopts the new id transparently, state and principal
binding preserved, with a 60-second grace window for the old id.
Activity means a validated event, a tree fetch, a successful
upload, or stream progress; an open-but-idle tab does not keep its
session alive. On expiry the frontend starts a fresh session with
a visible notice (state resets). Each bound can be tuned or
disabled with `None` — e.g. a wall dashboard might set
`session_max_lifetime=None`, accepting that a leaked id then lives
as long as the session does. See ADR 0014 for the trade-offs.

### Running and deploying

```bash
zolvane run app.py                        # 127.0.0.1:8000
zolvane run app.py --port 8080 --reload   # development reload
zolvane run app.py --host 0.0.0.0         # behind a reverse proxy
zolvane --version
```

`--reload` restarts on edits to the app file (development only).
`--open` opens the URL in a browser once the server answers.
`--proxy-headers` trusts `X-Forwarded-*` — only behind a trusted
proxy. `ZOLVANE_HOST` / `ZOLVANE_PORT` set the flag defaults.
`GET /health` returns `{"status": "ok"}` as a liveness check.

Production deployment — nginx (WebSocket upgrade + unbuffered SSE),
systemd, and a Docker example — is covered in
[DEPLOYMENT.md](DEPLOYMENT.md).

#### Embedding under a subpath (Starlette / FastAPI)

A Zolvane app can live under a path prefix inside a larger ASGI
application. `zolvane.server.create_app(app)` returns the ASGI
callable to mount:

```python
import zolvane as ui
from starlette.applications import Starlette
from starlette.routing import Mount
from zolvane.server import create_app

app = ui.App(title="Embedded")

@app.page("/")
def home(page: ui.Page) -> None:
    page.heading("Hello from under /ui")

host = Starlette(routes=[Mount("/ui", app=create_app(app))])
```

With FastAPI the same callable goes to `host.mount("/ui",
create_app(app))` — FastAPI is not a Zolvane dependency; mounting
uses the standard ASGI `root_path` mechanism either way. The shell,
static assets, session API, WebSocket, SSE stream and uploads all
resolve under the prefix, and page paths stay unprefixed in your
code (`@app.page("/")` above serves at `/ui/`). The single-worker,
in-memory-state limitation applies unchanged: the host process owns
the sessions. `create_app` is the embedding entry point; it is not
part of the frozen v1 component API, so its signature may evolve in
minor releases.

### Desktop apps

The same app can run in a native desktop window instead of a
browser tab. Desktop mode is a **preview**: the server, launch
gate and shutdown lifecycle are tested, and a real window is
verified on Windows (2026-12-25); macOS and Linux are unverified.
It is an
optional extra — the core install never pulls a GUI toolkit:

```bash
pip install 'zolvane[desktop]'
zolvane desktop app.py            # any existing app file
zolvane desktop app.py --width 900 --height 640 --title "My Tool"
```

or from code, which is how you ship a desktop program:

```python
import zolvane as ui

app = ui.App(title="Counter")


@app.page("/")
def counter(page: ui.Page) -> None:
    page.heading("Counter")
    page.text(f"Count: {page.state.get('count', 0)}")


if __name__ == "__main__":
    app.run_desktop(width=520, height=420)
```

`run_desktop()` blocks until the window closes, then shuts the
server down. Under the hood the app is served on `127.0.0.1` at an
ephemeral port and shown in a pywebview window — WebView2 on
Windows, WKWebView on macOS, GTK/WebKit or Qt on Linux. On Linux,
pip alone is not enough: the system GTK 3 + WebKit2GTK libraries
(with PyGObject) or Qt WebEngine must be installed through your
distribution. Without the extra, `run_desktop()` raises a clear
error naming the install command and starts nothing.

Because handlers run with your OS authority, the loopback server
is gated by a per-launch secret: only the window that redeemed the
one-time launch token can talk to it, so other local processes,
other users on a shared machine and DNS-rebinding web pages get a
generic 403. An `auth=` hook, if your app sets one, still applies
inside the window exactly as in web mode. The window uses
pywebview's private mode, so browser storage (theme choice,
session restore) does not persist across launches. See
`examples/desktop_counter.py` and ADR 0016 for the design and its
honest limits — desktop mode is a local shell, not a sandbox, and
packaging into an installer is out of scope.

### Studio (visual builder)

Zolvane Studio is a visual builder that is itself a Zolvane app —
dogfooding as a design constraint. It ships as an example, not a
separate product:

```bash
zolvane run examples/studio.py        # http://127.0.0.1:8000
zolvane desktop examples/studio.py    # same app, native window
```

Click a component in the palette (heading, text, button, text input,
select, checkbox, switch, radio group, metric, alert, divider, and
the containers card, row, column, grid) to add it to the canvas. A
palette click adds into the selected container, or beside a selected
component inside its container, or at the top level — the palette
states the current target, and a switch forces top-level adds.
Select a component to move it within its parent, indent it into the
container above, outdent it back out, duplicate or delete its whole
subtree, and edit its properties (label/text, key, variant, options,
placeholder, card title, grid columns). **Undo** and **Redo** step
through canvas changes (50 steps; buttons only — the public API has
no keyboard-shortcut hook). The live preview renders the design as
real components, nesting included, and the export pane generates a
complete, runnable Python app — nested `with page.card():` blocks,
input values assigned to variables named after their keys, button
handlers as TODO stubs to replace with real logic. Designs save and
load as copy-paste JSON (version 2; flat version-1 designs from the
spike still load). The export is deterministic (same design,
byte-identical code), ruff-clean, and round-trips: the exported app
builds the same tree the preview shows, node-for-node.

Component coverage:

| Component | Palette | Editable properties | Export |
| --------- | ------- | ------------------- | ------ |
| Heading | ✓ | text, level | ✓ |
| Text | ✓ | text | ✓ |
| Button | ✓ | label, variant, key | ✓ (TODO handler stub) |
| Text input | ✓ | label, placeholder, key | ✓ |
| Select | ✓ | label, options, key | ✓ |
| Checkbox | ✓ | label, checked-by-default, key | ✓ |
| Switch | ✓ | label, checked-by-default, key | ✓ |
| Radio group | ✓ | label, options, key | ✓ |
| Metric | ✓ | label, value, delta | ✓ |
| Alert | ✓ | message, variant | ✓ |
| Divider | ✓ | — | ✓ |
| Card | ✓ | title | ✓ (`with page.card():`) |
| Row / Column | ✓ | — | ✓ (`with page.row():`) |
| Grid | ✓ | columns (1–6) | ✓ (`with page.grid(columns=N):`) |
| Table, chart, form, modal, tabs, menu, upload, streaming | — | — | — (not in Studio) |

Out-of-scope components fail visibly, never silently: loading design
JSON that names an unknown component type is rejected with an error
toast naming the type, and the palette simply does not offer what
Studio cannot export faithfully.

Studio began as a spike (ADR 0019); phase 2 (ADR 0021) added nested
containers and undo/redo. Honest limits remain: click-to-add (no
drag-and-drop), fifteen component types, nesting capped at 8 levels,
no file persistence, and no handler editing beyond the placeholder.
Its purpose is to prove the builder needs no privileged APIs —
everything Studio does, your app can do.

### Limits, honestly

- **Single worker.** Sessions live in process memory, so a Zolvane
  app runs as **one process with one worker** (`--workers` refuses
  anything else). Sessions are lost on restart. Multi-worker serving
  would need an external session store, which is out of scope for
  now.
- **Resource caps.** Session creation is unauthenticated unless
  you configure the `auth` hook (above), so `App` carries
  server-enforced limits with generous defaults:
  `max_sessions=1000` (creation beyond the cap → HTTP 503),
  `max_sessions_per_client=100` (one client's share of live
  sessions, also → HTTP 503; the client is the direct peer address,
  so behind a reverse proxy use `--proxy-headers` for per-visitor
  counting), `max_upload_bytes_per_session=50_000_000`,
  `max_stream_chars=1_000_000`, `max_concurrent_streams=4`. Tune
  them in the `App(...)` constructor. They bound resource use; they
  are **not** a substitute for authentication and rate limiting in
  front of a public deployment — see
  [THREAT_MODEL.md](THREAT_MODEL.md).
- **Performance.** Measured, not estimated: see
  [PERFORMANCE.md](PERFORMANCE.md) (on the development sandbox:
  session creation ~1.9 ms, WebSocket round-trip ~1 ms, ~600
  clicks/second across 50 concurrent sessions on the gallery page).
- **Charts are intentionally minimal** (bar/line, no axis labels,
  legends or tooltips).
- **Menus are action lists only** — no submenus,
  menuitemcheckbox/radio items or separators, and the popup opens
  below its button with no viewport flip logic. Radio options
  render as a vertical list.

## Where next

- [TUTORIALS.md](TUTORIALS.md) — build a dashboard and a streaming
  chat app step by step.
- [API.md](API.md) — the complete API reference.
- [../examples/README.md](../examples/README.md) — the example
  gallery: dashboard, AI chat, admin panel, quiz, and more.
- [ARCHITECTURE.md](ARCHITECTURE.md) — how the runtime works inside.
