# Zolvane API Reference

_Last updated: 2026-12-05 (Phase 7). This reference is checked
against the code by the documentation tests: every public name
exported from `zolvane` and every public `Page` method must appear
here, or the test suite fails._

```python
import zolvane as ui
```

The package exports exactly seven names (`zolvane.__all__`):

| Name | Kind |
| ---- | ---- |
| `App` | The application object: pages, theme, resource limits, auth hook |
| `AuthRequest` | The request view handed to an `App(auth=...)` hook (M3a) |
| `Design` | Typed design tokens for one-change branding (M4) |
| `Page` | The per-render builder object passed to page functions |
| `UploadedFile` | A file uploaded by a session's browser |
| `validators` | The `zolvane.validators` module (form field validators) |
| `__version__` | The package version string (`zolvane.__version__`) |

## Common parameters

Most `Page` methods accept these optional parameters; they are
documented once here and not repeated under every method:

- `key` — pin the element's identity. A keyed element's id is
  `key-<key>` instead of its call-order position, so conditional
  elements elsewhere in the builder can never shift its stored value
  or handler binding. Keys must match `[A-Za-z0-9][A-Za-z0-9_-]*` and
  be unique within a render (duplicates raise `ValueError`). See
  *Element identity* in [GUIDE.md](GUIDE.md).
- `classes` — extra CSS class names appended to the element's
  built-in classes (for your own stylesheet).
- `style` — a dict of CSS properties with **kebab-case** names,
  e.g. `{"margin-top": "1rem"}`. Values must be strings or numbers.

Neither hook is ever required: the default theme is designed to look
complete with neither.

**Handlers** are zero-argument callables everywhere (`on_click`,
`on_change`, `on_submit`). A handler may be a plain function, a
coroutine function (awaited), or — for `button` only, with
`stream_into=` — a generator function (streamed).

**Commit semantics** for inputs: a *change* event stores the new
value, re-renders, runs `on_change`, re-renders again, and replies.
Text-like inputs commit on blur/Enter; `select`, `checkbox`,
`radio_group` and `switch` commit immediately; `slider` commits
during a drag are coalesced
by the frontend (Phase 9: at most one event per 100 ms, with the
final value flushed on release). See the table in
[GUIDE.md](GUIDE.md#inputs-and-the-return-value-model).

---

## `App`

The application object. Create one per app file and register pages
on it:

```python
import zolvane as ui

app = ui.App(title="Counter")
```

### Constructor

```
App(
    title: str = "Zolvane App",
    theme: str = "system",
    *,
    design: Design | None = None,
    max_sessions: int = 1000,
    max_sessions_per_client: int = 100,
    max_upload_bytes_per_session: int = 50_000_000,
    max_stream_chars: int = 1_000_000,
    max_concurrent_streams: int = 4,
    auth: AuthHook | None = None,
    max_sessions_per_principal: int | None = None,
    session_idle_timeout: float | None = 1800.0,
    session_max_lifetime: float | None = 86400.0,
    session_rotation_interval: float | None = 3600.0,
)
```

Parameters:

- `title` — the application title (shown by the frontend shell).
- `theme` — the initial colour theme: `"system"` (follow the
  visitor's `prefers-color-scheme`), `"light"` or `"dark"`. Anything
  else raises `ValueError`. A visitor's own toggle choice (kept in
  the browser's `localStorage`) overrides it after their first visit.
- `design` — optional `Design` of typed tokens for one-change
  branding (M4): `App(design=ui.Design(accent="#0f766e",
  radius="rounded"))` re-skins every component in both themes
  through the existing CSS variables, no custom CSS. `None`
  (default) and `Design()` render exactly as before. See `Design`
  below and ADR 0017.
- `max_sessions` — maximum number of simultaneously live sessions.
  Session creation beyond the cap is refused with HTTP 503; expired
  sessions are reaped before counting.
- `max_sessions_per_client` — maximum number of simultaneously live
  sessions created by one client (Phase 9), identified by its direct
  peer address as the server sees it; creation beyond the cap is
  refused with HTTP 503, so one client cannot fill the global cap
  and deny everyone else. Behind a reverse proxy the peer is the
  proxy unless the server runs with `--proxy-headers`.
- `max_upload_bytes_per_session` — total bytes one session may hold
  across all its uploaded files; an upload that would cross the cap
  is refused with HTTP 413 (replacing a file frees its old bytes).
- `max_stream_chars` — maximum accumulated characters in one stream
  key's buffer; a stream that exceeds it is stopped and an SSE
  `error` event is published.
- `max_concurrent_streams` — maximum generator streams running at
  once in one session; starting another is refused with an SSE
  `error` event.
- `auth` — optional authentication hook (M3a): a callable taking an
  `AuthRequest` and returning the principal identity (non-empty
  string) the request's credentials belong to, or `None`/`False` to
  reject; sync or async. It runs at session creation (rejection →
  HTTP 401) and on every session-scoped request, where the returned
  principal must match the session's bound principal (mismatch →
  403), so a stolen session id alone is not enough. Exceptions and
  invalid returns fail closed (generic 500). `None` (default) keeps
  the bearer-session model exactly. See `AuthRequest` below and
  ADR 0013.
- `max_sessions_per_principal` — maximum live sessions per
  authenticated principal (creation beyond it → HTTP 503); `None`
  (default) means no per-principal cap. Requires `auth`.
- `session_idle_timeout` — seconds without activity before a
  session expires (default `1800.0`); `None` disables idle
  expiry. Activity is a validated WebSocket event, a tree fetch,
  a successful upload, or stream progress — SSE keep-alives and
  open-but-idle tabs do not count.
- `session_max_lifetime` — absolute session lifetime cap in
  seconds from creation, however active (default `86400.0`);
  `None` disables it. On expiry the frontend starts a fresh
  session with a visible notice.
- `session_rotation_interval` — rotate the session id on activity
  once it is this many seconds old (default `3600.0`); `None`
  disables rotation. State and principal binding are preserved;
  replies/responses carry the current `session_id` for adoption,
  and the old id stays valid for a 60-second grace window. See
  ADR 0014.

All five resource limits (and `max_sessions_per_principal` when set)
must be positive ints (bools are rejected); the three session
lifetime options must be positive finite numbers of seconds or
`None`. Invalid values raise `ValueError` at construction. They
are also readable as attributes: `app.title`, `app.theme`,
`app.max_sessions`, `app.max_sessions_per_client`,
`app.max_upload_bytes_per_session`, `app.max_stream_chars`,
`app.max_concurrent_streams`, `app.auth`,
`app.max_sessions_per_principal`, `app.session_idle_timeout`,
`app.session_max_lifetime`, `app.session_rotation_interval`,
`app.design`.

### `AuthRequest`

The value handed to the `auth` hook. Fields: `method`, `path`,
`headers` (mapping with lower-cased keys), `cookies` (parsed
`Cookie` header), `client_host`; helpers `request.header(name)`
(case-insensitive) and `request.cookie(name)`, each returning the
value or `None`. Header/cookie values are credentials — never log
them. The hook must be cheap: it runs on every WebSocket message
and SSE keep-alive re-check as well as at creation (cache inside
the hook if it consults a database).

### `Design`

Typed design tokens, passed as `App(design=...)`. Every field is
optional; unset fields keep the framework defaults.

```
Design(
    accent: str | None = None,
    accent_dark: str | None = None,
    radius: str | None = None,
    density: str | None = None,
)
```

- `accent` — brand colour as hex (`"#0f766e"`, short `"#45c"` also
  accepted). Hover, soft, on-accent and focus-ring tokens are
  derived for the light theme, and a lightened variant is derived
  for the dark theme. The derived families are contrast-checked at
  construction (button label and badge text ≥ 4.5:1, focus ring
  ≥ 3:1, WCAG 2.2 AA); a failing colour raises `ValueError` with
  the measured ratios.
- `accent_dark` — explicit dark-theme accent instead of the derived
  lightening; checked the same way.
- `radius` — `"sharp"` | `"rounded"` | `"pill"` corner scale
  (default 4/8/12 px).
- `density` — `"compact"` (36 px controls) | `"comfortable"`
  (40 px, default) | `"touch"` (44 px).

Invalid values raise `ValueError` at construction. `Design` is a
frozen dataclass; `design.tokens()` returns the per-theme
CSS-variable overrides the server sends on the tree.

### Methods

#### `app.page(path)`

```
app.page(path: str) -> Callable[[PageBuilder], PageBuilder]
```

Decorator registering a page builder for `path` (which must start
with `"/"`). Registering the same path twice raises `ValueError` —
it never silently overwrites. Returns the builder unchanged, so the
decorated function stays usable.

```python
@app.page("/")
def home(page: ui.Page) -> None:
    page.heading("Home")
```

#### `app.builder_for(path)`

```
app.builder_for(path: str) -> PageBuilder | None
```

Return the builder registered for `path`, or `None`. (Used by the
runtime; app code rarely needs it.)

#### `app.render(session)`

```
app.render(session: Session) -> Tree
```

Run the builder for the session's path, store the resulting tree,
handler registry, element map and input specs on the session, and
return the tree. Raises `LookupError` if no page is registered for
the session's path. (The server's render entry point.)

#### `app.run_desktop(*, title=None, width=1100, height=760, path="/", debug=False)`

```
app.run_desktop(*, title: str | None = None, width: int = 1100,
                height: int = 760, path: str = "/",
                debug: bool = False) -> None
```

Additive (ADR 0016). Run the app in a desktop window: serve it on
`127.0.0.1` at an ephemeral port behind a per-launch secret gate
and show it in a pywebview window (WebView2 / WKWebView /
GTK-WebKit or Qt). Blocks until the window closes, then shuts the
server down. `title` defaults to the app title; `path` is the page
opened first; `debug=True` enables webview developer tools.
Requires the optional extra (`pip install 'zolvane[desktop]'`);
without it raises `zolvane.desktop.DesktopError` with that
instruction and starts nothing. Invalid `width`/`height`/`path`
raise `ValueError`. An `auth=` hook still applies inside the
window. The CLI equivalent is `zolvane desktop app.py`.

#### `app.paths`

Property: the sorted list of registered page paths.

---

## `Page`

The builder object. A **new `Page` is created for every render** of a
session — app code must not store it or share it between sessions.
Page functions receive it as their only argument.

### `page.state`

The owning session's state dict (`dict[str, Any]`). Mutations persist
across that session's events and are never visible to other
sessions. See *Per-session state* in [GUIDE.md](GUIDE.md).

### `page.principal`

The authenticated principal this session is bound to (`str`), or
`None` when the app has no `auth` hook (M3a). Fixed for the
session's life. Read it in builders/handlers to render per-user UI
and authorise actions. It is an identity string only — not a user
record, not a login session, and it carries no roles.

### Containers

Containers are context managers: elements built inside the `with`
block become the container's children, nesting to the innermost open
container.

#### `page.row(*, classes=None, style=None)`

Lay out children horizontally (wraps; stacks on narrow screens).
Returns a context manager.

```python
with page.row():
    page.button("One", on_click=one)
    page.button("Two", on_click=two)
```

#### `page.column(*, classes=None, style=None)`

Lay out children vertically in a flex column. Returns a context
manager.

#### `page.card(title=None, *, classes=None, style=None)`

A raised surface grouping related children, with an optional
`title`. Returns a context manager.

#### `page.grid(columns=2, *, classes=None, style=None)`

Lay out children in a grid of `columns` (an int from 1 to 6; other
values raise `ValueError`) equal columns. The grid collapses to a
single column on narrow screens. Returns a context manager.

#### `page.sidebar(*, classes=None, style=None)`

A sidebar region, rendered as an `<aside>`: the app shell lays the
page out as a flex row — a top-level sidebar's content becomes the
aside (fixed width from the `--zv-sidebar-width` token, collapsing
to full width under the mobile breakpoint) and the other top-level
children form the main column. Returns a context manager.

#### `page.tab_group(*, label=None, key=None, classes=None, style=None)`

Group `page.tab(...)` sections under one tab header row. The active
tab index is framework state on the session, keyed by the group's
element id — pin it with `key=` if the group is conditional. Only
the active tab's children reach the tree; inactive tabs' children
are built but not rendered (so ids and values never shift when tabs
switch). `label` names the tablist for assistive technology
(default "Tabs"; give each group its own label when a page has
several). Keyboard: one tab stop per group, ArrowLeft/Right and
Home/End move between headers, Enter/Space activates (manual
activation). Returns a context manager.

#### `page.tab(label, *, classes=None, style=None)`

One tab inside a `page.tab_group(...)` block (calling it outside one
raises `ValueError`). The tab node is the header button's target:
clicking a header activates that tab. Returns a context manager for
the tab's content.

```python
with page.tab_group():
    with page.tab("First"):
        page.text("First panel.")
    with page.tab("Second"):
        page.text("Second panel.")
```

#### `page.modal(modal_id, title, *, classes=None, style=None)`

A modal dialog, rendered only while it is open. `modal_id` must be
a non-empty string. Visibility is framework state (not
`page.state`): open and close it with `page.open_modal(modal_id)` /
`page.close_modal(modal_id)`. The dialog renders with
`role="dialog"` / `aria-modal`, traps keyboard focus while open,
and closes on its built-in close button, a backdrop click, or
Escape (only the topmost open modal answers Escape). Children of a
closed modal are built (so the builder code runs uniformly) but not
rendered — and the modal consumes an element id in both states, so
toggling it never shifts other elements' ids. Returns a context
manager.

#### `page.open_modal(modal_id)`

Open the modal with id `modal_id` on the next render. Safe to call
from an event handler (the common case) or during a builder run.
Returns `None`.

#### `page.close_modal(modal_id)`

Close the modal with id `modal_id` on the next render. Returns
`None`.

### Display

#### `page.heading(text, level=1, *, classes=None, style=None)`

Add a heading, rendered as `<h1>`–`<h3>` per `level` (1, 2 or 3;
other values raise `ValueError`). Returns `None`.

#### `page.text(text, *, classes=None, style=None)`

Add a paragraph of text. Returns `None`.

#### `page.badge(text, variant="info", *, classes=None, style=None)`

Add a small status badge. `variant` is one of `"info"` (default),
`"success"`, `"warning"`, `"danger"`, `"neutral"`; anything else
raises `ValueError`. Returns `None`.

#### `page.divider(*, classes=None, style=None)`

Add a horizontal rule separating sections. Returns `None`.

#### `page.alert(message, variant="info", *, title=None, classes=None, style=None)`

Add an inline status alert (M1c): a tree node that stays where the
builder puts it while it keeps rendering it (a saved confirmation, a
record warning), unlike the one-shot `page.toast`. `variant` is
`"info"` (default), `"success"`, `"warning"` or `"error"` (anything
else raises `ValueError`); `title` adds a bold lead-in line. The
variant is conveyed by colour and a screen-reader-only label
("Error:", "Warning:", ...), never by colour alone. `error` renders
with `role="alert"` (assertive); other variants use `role="status"`
(polite). An alert present in the first tree is not announced on
load — live regions announce appearance/change. Returns `None`.

#### `page.empty_state(title, description=None, *, classes=None, style=None)`

Add an empty-state panel (M1c) for a list/search/table with nothing
to show: a titled, bordered panel instead of a bare paragraph.
`description` explains how to leave the state; put any action
button after the panel as a normal element. Renders with
`role="status"`, so its appearance (e.g. a search matching nothing)
is announced politely. Returns `None`.

#### `page.metric(label, value, delta=None, *, classes=None, style=None)`

Add a big-number metric with a `label` and an optional `delta`
line. `value` should be a JSON scalar (anything else is
stringified). The delta is coloured by its sign: a leading
`+`/positive value renders in the success colour, a leading
`-`/negative in the danger colour, zero or a plain label in a
neutral colour. Returns `None`.

```python
page.metric("Total revenue", "$12,400", delta="+8.1% vs last month")
```

#### `page.table(rows, columns=None, *, classes=None, style=None)`

Add a data table (rendered as a real `<table>`). `rows` is either a
list of dicts (the header is the **union of all rows' keys** in
first-seen order, or `columns` if given; keys missing from a row
render as empty cells) or a list of row lists
(`columns` supplies the header; without it there is no header row).
Mixing dict rows and list rows raises `ValueError`; ragged list
rows are padded with empty strings. Cell values must be JSON
scalars; anything else is stringified. Returns `None`.

#### `page.image(src, alt, *, classes=None, style=None)`

Add an image. `alt` is a **required** parameter (pass `alt=""` only
for purely decorative images) so alternative text is never
forgotten silently. Returns `None`.

#### `page.dataframe(rows, columns=None, page_size=10, *, key=None, classes=None, style=None)`

Add a sortable, paginated data table. Rows follow `page.table`
semantics. Clicking a column header toggles server-side sorting by
that column (ascending, then descending); rows whose sort-column
value is `None` stay last in both directions. When the rows exceed
`page_size` (a positive int), a footer shows Previous / Next
buttons and "Page x of y". Sort and page state are framework state
on the session, keyed by this element's id — use `key=` to pin the
identity if the dataframe is conditional. Two dataframes (or two
sessions) never share sort/page state. Returns `None`.

```python
page.dataframe(rows, page_size=5, key="sales")
```

#### `page.chart(kind, data, title=None, *, classes=None, style=None)`

Add a built-in chart — intentionally minimal, no libraries. `kind`
is `"bar"` or `"line"` (anything else raises `ValueError`); `data`
is a non-empty list of `{"label": str, "value": number}` points
(values must be finite numbers; bools are rejected). The frontend
renders an inline SVG chart with `role="img"`, an aria-label
summarising the data, and a visually hidden data table. Returns
`None`.

```python
page.chart("bar", [{"label": "Jan", "value": 10}, {"label": "Feb", "value": 14}])
```

### Inputs

Every input returns its **current value**: the value most recently
committed by this session's browser (coerced server-side), or the
default before the first change. All inputs accept `on_change=` (a
zero-argument handler run after a committed change) and the common
parameters.

#### `page.text_input(label, value="", on_change=None, placeholder=None, disabled=False, *, key=None, classes=None, style=None, validate=None)`

Add a labelled text input and return its current value as a `str`.
Commits on **blur or Enter**, never per keystroke. `placeholder` is
the input's placeholder text; a `disabled` input renders disabled
and the server rejects change events targeting it. `validate` is an
optional validator callable (see `validators`). Returns `str`.

#### `page.textarea(label, value="", on_change=None, *, key=None, classes=None, style=None, validate=None)`

Add a multi-line text area and return its current value as a `str`.
Like `text_input`, except that change commits on **blur only** —
Enter inserts a newline, so it cannot be a commit key.

#### `page.number_input(label, value=0, on_change=None, *, key=None, classes=None, style=None, validate=None)`

Add a numeric input and return its current value as a number
(`int` or `float`). Commits on blur or Enter. The browser sends the
typed text; the server parses it and rejects non-numeric (and
non-finite) values with an error reply, leaving the stored value
unchanged.

#### `page.select(label, options, value=None, on_change=None, *, key=None, classes=None, style=None, validate=None)`

Add a dropdown and return the selected option as a `str`.
`options` must be a non-empty list of strings (else `ValueError` /
`TypeError`); `value` defaults to the first option and must be one
of them. Changes commit **immediately** when the user picks an
option; the server rejects values not in `options`.

#### `page.checkbox(label, value=False, on_change=None, *, key=None, classes=None, style=None)`

Add a checkbox and return its current checked state as a `bool`.
Changes commit **immediately** when the box is toggled.

#### `page.radio_group(label, options, value=None, on_change=None, disabled=False, *, key=None, classes=None, style=None, validate=None, help=None)`

Add a radio group (M4) and return the selected option's value as a
`str`. The single-choice input for a small, visible set of options
(`select` stays the compact dropdown). `options` mirrors
`select`: plain strings, or mappings `{"value": ..., "label": ...,
"disabled": ...}`; values must be unique. `value` defaults to the
first enabled option and must be one of the option values.
Changes commit **immediately**; the server rejects values outside
the options and values of disabled options, and a stored value
that falls out of the options resets to the default. Keyboard
(APG radio pattern): one tab stop on the checked option, Arrow
keys move and select (wrapping, skipping disabled), Home/End
jump, Space selects the focused option. `help=` text and
validation errors are linked via `aria-describedby` with
`aria-invalid` on the group. Inside a form it is a field like
`select` (collected on submit, `validate=` runs). `disabled=True`
disables the group and the server rejects change events
targeting it.

#### `page.switch(label, value=False, on_change=None, disabled=False, *, key=None, classes=None, style=None, validate=None, help=None)`

Add a switch (M4) and return its current on/off state as a
`bool`. The immediate-effect boolean — use it when toggling takes
effect right away (notifications on/off), `checkbox` when the
value is one field among many in a form being filled in. Renders
`role="switch"` with `aria-checked`; Space/Enter/click toggles
and commits **immediately**, like `checkbox`. Inside a form it is
a field like `checkbox` (collected on submit, `validate=`
supported); `help=`/errors link via `aria-describedby` /
`aria-invalid`. `disabled=True` renders it disabled and the
server rejects change events targeting it.

#### `page.slider(label, min=0, max=100, value=None, on_change=None, *, key=None, classes=None, style=None)`

Add a range slider and return its current value as a number.
`max` must be greater than `min` (else `ValueError`); `value`
defaults to `min` and is clamped into range. Changes commit as the
slider moves — coalesced by the frontend during a drag (Phase 9:
at most one event per 100 ms, the final value flushed on release);
the server clamps committed values into `[min, max]`.

#### `page.file_upload(label, accept=None, max_bytes=5_000_000, on_change=None, *, key=None, classes=None, style=None)`

Add a file picker and return the uploaded file — an
`UploadedFile` — or `None` until a file has been uploaded in this
session. `max_bytes` (a positive int) is the per-file limit: larger
files are refused with HTTP 413 (checked before the body is parsed,
and again after). `accept` is a comma-separated list of extensions
(`".txt"`) and/or MIME types, checked against the filename extension
and the client-asserted content type — a **hint-level check only,
not a security boundary** (no content sniffing); validate untrusted
content yourself. The bytes are held in the session's memory (never
persisted or written to a path by the framework; the multipart
transport may transiently spool large parts to a temp file while
parsing) and dropped when the session expires. The session's total
held upload bytes are additionally capped by the app's
`max_upload_bytes_per_session`. Returns `UploadedFile | None`.

### Actions and feedback

#### `page.button(label, on_click, variant="primary", disabled=False, *, key=None, classes=None, style=None, stream_into=None, selected=False)`

Add a button. `on_click` is required and must be callable (else
`TypeError`): a zero-argument sync or coroutine function, or a
generator function — in that case `stream_into` is required and
names the `page.stream_output` key the yielded chunks stream into
(a generator without `stream_into` raises `ValueError`; async
generator functions are not supported and fail at dispatch time).
`variant` is `"primary"` (default), `"secondary"` or `"danger"`. A
`disabled` button renders disabled and registers no handler. While
a click reply is outstanding, the frontend marks the button busy
(`aria-busy`, disabled, spinner). `selected=True` (M1c) marks the
button as the current item of a list (the record being edited, the
active filter): selection styling plus `aria-current="true"`.
Presentation only — selection state stays in `page.state`; this is
deliberately not a listbox pattern (no arrow-key model, ADR 0015).
Returns `None`.

#### `page.menu(label, items, variant="secondary", disabled=False, *, key=None, classes=None, style=None)`

Add a menu button (M4): a button opening a menu of actions.
`items` is a non-empty list of `(label, handler)` tuples or
mappings `{"label": ..., "on_click": ..., "disabled": ...,
"danger": ...}`. Handlers are zero-argument plain or coroutine
functions (generator streaming is button-only). Keyboard (APG
menu button): click/Enter/Space opens focusing the first enabled
item, ArrowDown/ArrowUp open to first/last enabled; inside the
menu arrows cycle skipping disabled items, Home/End jump,
printable keys typeahead, Escape closes and refocuses the
button, Tab closes and moves focus on, click-outside closes, and
activating an item dispatches its handler, closes, and refocuses
the button. Each item is a real tree node with its own id, so
dispatch's rendered-tree check covers menu items exactly like
buttons; a disabled item (or disabled menu) registers no handler.
Open/closed state is frontend-local, never session state.
`variant` behaves as on `page.button` (default `"secondary"`).
Returns `None`.

```python
page.menu("Actions", [
    ("Rename", rename),
    {"label": "Delete", "on_click": delete, "danger": True},
])
```

#### `page.toast(message, variant="info")`

Queue a one-shot toast notification. `variant` is `"info"`
(default), `"success"` or `"error"` (error toasts render with
`role="alert"`). A toast is an *effect*, not a tree node: it rides
the `effects` list of the reply that ends the current dispatch (or
the session-creation reply) and is delivered **exactly once**. At
most 20 toasts may be queued per session at once; calls beyond the
cap are dropped silently until the queue drains. Returns `None`.

#### `page.announce(message, politeness="polite")`

Queue a screen-reader announcement (M1c): like `page.toast`, an
*effect* delivered exactly once with the reply that ends the
current dispatch — but with no visual presence (a visually hidden
live region). For outcomes sighted users see from the layout change
itself ("3 projects found", "Selection cleared"). If the outcome
deserves a visible message too, prefer `page.toast`/`page.alert`,
which announce as a side effect; do not announce the same thing
twice. `politeness` is `"polite"` (default) or `"assertive"`
(anything else raises `ValueError`). Call from event handlers, not
unconditionally in the builder (which runs on every render). At
most 20 announcements may be queued per session at once; extras are
dropped silently. Returns `None`.

#### `page.progress(value, max=100, *, classes=None, style=None)`

Add a determinate progress bar (`role="progressbar"`). `max` must
be positive (else `ValueError`); `value` is clamped into
`[0, max]`. Returns `None`.

#### `page.spinner(label="Loading…", *, classes=None, style=None)`

Add an indeterminate loading spinner with the accessible `label`.
Returns `None`.

#### `page.stream_output(key, text="", *, classes=None, style=None)`

Add a streaming text region identified by `key` (a non-empty
string; note this `key` is the *stream* key — it names the buffer,
and is not the element-identity `key=` parameter, which this method
does not take). The region displays the session's accumulated
buffer for the key (initialised to `text` the first time the key is
seen). A generator button handler registered with `stream_into=key`
appends chunks to the buffer; because the buffer is server-side
session state, the published text is part of every render (with its
`stream_seq`, used by sequenced delta frames) and survives
reconnects. Returns the current full buffer as a `str` (including
chunks still in the batch window).

### Forms

#### `page.form(on_submit, *, key=None, classes=None, style=None, error_summary=False, dirty_indicator=False)`

Group inputs into a validated form. Every input built inside the
`with` block registers as a field of the form. `on_submit` must be
callable (else `TypeError`); it is a zero-argument handler (sync or
async) that runs **only when every field's validator passes** — it
reads the field values from the input return values captured by the
builder closure (the submit dispatch stores the submitted values
and re-renders before calling it) or from `page.state`. On failure,
each failing field's error is attached to its node and rendered
under the field (`aria-invalid="true"`, `aria-describedby` linking
the field to its error, `role="alert"`), and `on_submit` is not
called. When the submit reply lands, keyboard focus moves to the
first invalid field, or back to the submit button on success.
`error_summary=True` (M1c) prepends an error summary while fields
have errors — "There are 2 errors in this form" with one
focus-moving link per failing field — complementing the per-field
errors and the focus move; it updates as fields are fixed and
disappears when the last error clears. `dirty_indicator=True`
(M1c) shows an "N unsaved change(s)" line while text-like fields
hold drafts differing from their last server-known value, computed
in the browser with no event traffic (select/checkbox/slider commit
immediately and never count; a value the server stored, even on
failed validation, counts as clean). It does not block navigation.
Returns a context manager.

```python
with page.form(on_submit=save):
    name = page.text_input("Name", validate=ui.validators.required())
    page.submit_button("Save")
```

With a `key=` on the form, unkeyed fields and the submit button
derive their keys from the form key plus a slug of their label
(M4) — see `page.key_scope(...)` below. An unkeyed form keeps
positional fields, exactly as before.

#### `page.submit_button(label, variant="primary", disabled=False, *, key=None, classes=None, style=None)`

Add the submit button for the enclosing `page.form(...)`. Must be
called inside a `with page.form(...)` block (else `ValueError`).
Clicking it makes the frontend collect the form subtree's current
input values and fire the form's `submit` event. `variant` and
`disabled` behave as on `page.button`. Returns `None`.

#### `page.key_scope(*parts)`

Context manager prefixing every explicit `key=` built inside it
(M4) — the record-editor pattern without per-field key
boilerplate:

```python
with page.key_scope(selected["id"]):
    with page.form(on_submit=save, key="edit",
                   error_summary=True, dirty_indicator=True):
        name = page.text_input("Project name", value=selected["name"])
        page.submit_button("Save changes")
```

The form's id is `key-<id>--edit`; unkeyed fields and the submit
button inside a keyed form derive keys from the form key plus a
label slug (`key-<id>--edit--project-name`), so each record's
drafts stay separate. Parts (strings or ints) are slugified —
lowercase, non-alphanumerics become `-` — and scopes nest and
compose. A part with no letters or digits raises `ValueError`, as
does calling with no parts. Explicit `key=` always wins over
derivation; renaming a label changes a derived identity (like
renaming a manual key), and duplicate labels in one keyed form
raise the duplicate-key error. Elements without `key=` outside a
keyed form keep positional identity, and manual keys outside any
scope are unchanged.

---

## `UploadedFile`

Returned by `page.file_upload(...)`. The bytes are held in session
memory, owned by the session: the framework never persists them or
writes them to a path, and they are dropped when the session
expires. (Transport caveat: Starlette's multipart parser may
transiently spool a large part — over roughly 1 MB — to a temp file
while the request is being parsed; that spool file is the parser's,
not framework storage.)

Attributes:

- `name` — the client-supplied file name. **Attacker-controlled
  metadata**: treat it as untrusted input, and never use it as a
  filesystem path without sanitising it first.
- `size` — the file size in bytes (`int`).
- `content_type` — the client-asserted content type (`str`).

Methods:

#### `uploaded.read()`

Return the file's raw bytes (`bytes`).

#### `uploaded.text(encoding="utf-8")`

Decode the file's bytes as text and return a `str` (UTF-8 by
default).

---

## `zolvane.validators`

Field validators for forms, also reachable as `ui.validators`. A
validator is a callable `(value) -> str | None`: it returns an error
message when the value is invalid, or `None` when it passes. Pass
one to an input's `validate=` parameter. Validators receive the
input's **coerced** value (a `str` for text-like inputs,
`int`/`float` for number inputs). They run on form submit for every
field of the form, and again on a field's `change` event once that
field has been validated (an error state, or a submit attempt on its
form), so errors clear as the user fixes them. Most validators
treat an empty value (`None` or `""`) as *absent* and pass it —
combine them with `validators.required()` when a field is
mandatory. One `validate=` callable per input is the current model;
chain manually if a field needs several checks.

The type alias is exported as `validators.Validator`
(`Callable[[Any], str | None]`), for annotating your own
validators.

#### `validators.required(msg="This field is required")`

Fail when the value is missing or blank: `None`, an empty or
whitespace-only string, and an empty collection all count as
missing.

#### `validators.min_length(n, msg=None)`

Fail when a string value is shorter than `n` characters. Default
message: `"Must be at least {n} characters"`. Absent values pass.

#### `validators.max_length(n, msg=None)`

Fail when a string value is longer than `n` characters. Default
message: `"Must be at most {n} characters"`. Absent values pass.

#### `validators.email(msg="Enter a valid email address")`

Fail when the value is not a plausible email address. This is a
deliberately simple shape check (`local@domain.tld`), not full
RFC 5322 validation. Absent values pass.

#### `validators.number_range(min=None, max=None, msg=None)`

Fail when a numeric value falls outside `[min, max]`. Either bound
may be `None` (unbounded on that side); `min > max` raises
`ValueError` when the validator is created. Non-numeric values
fail. Default messages: `"Must be between {min} and {max}"`,
`"Must be at least {min}"`, or `"Must be at most {max}"`. Absent
values pass.

```python
age = page.number_input("Age", value=18, validate=ui.validators.number_range(0, 120))
```

---

## `__version__`

`zolvane.__version__` is the package version string (currently
`0.1.0b11`, also printed by `zolvane --version`).
