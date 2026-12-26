# Zolvane Architecture

> Status: Phase 6 (quality, security, accessibility, performance
> hardening built). The backend modules, wire protocol, session
> handling and rendering lifecycle below describe the system
> **as built**.

## Overview

Zolvane is a Python-first web UI framework. An app author writes Python only;
Zolvane serves a pre-built React/TypeScript single-page frontend and keeps it
in sync with Python-side component state over a persistent connection.

```
┌────────────────────────────┐   WebSocket (events, tree/patch replies)
│  Python app (user code)    │ ◄──────────────────────────────► ┌──────────────────────┐
│  components + state        │   SSE (streaming, Phase 4)       │  Browser             │
│          │                 │ ───────────────────────────────► │  React frontend      │
│  Zolvane runtime (ASGI)    │        HTTP (initial page,       │  (pre-built, bundled │
│  Starlette (ASGI)          │ ◄─────── static assets, uploads) ──────── │   in the wheel)      │
└────────────────────────────┘                                  └──────────────────────┘
```

## Backend (Python)

- **ASGI server:** Starlette, served by Uvicorn. FastAPI is not a dependency.
  `zolvane.server.create_app(app)` returns a standard ASGI callable, so a
  Zolvane app can be mounted under a subpath inside a larger Starlette or
  FastAPI application (`Mount("/ui", app=create_app(app))` /
  `app.mount("/ui", create_app(zolvane_app))`). Mounting is
  `root_path`-aware end to end (ADR 0020): the served shell's asset URLs
  are prefixed, a `zv-base` meta tag carries the prefix to the frontend
  (its API/WebSocket/SSE/upload URLs and session page path are built
  relative to it), and API responses keep `Cache-Control: no-store`.
  Covered by `tests/unit/test_subpath_mount.py` via Starlette `Mount`
  (the ASGI mechanism FastAPI's `mount` uses; FastAPI itself is not a
  dependency and is not directly tested). `create_app` is the embedding
  entry point; it is not part of the frozen v1 component API.
- **Modules (as built):**
  - `zolvane.app` — `App` (page registration, rendering, app theme) and
    `Page` (the per-render builder: the full component library —
    containers, typography/display, inputs, buttons, feedback, modals,
    plus Phase 4 forms, file upload, stream output, tabs, sidebar,
    dataframe and charts).
  - `zolvane.session` — `Session` and `SessionStore`: per-session state,
    input values and specs, modal visibility, the one-shot effects queue,
    UI tree and handler registry; secure random ids and idle expiry.
    Phase 4 adds the negotiated wire protocol, stream buffers, in-memory
    uploads, form-error state, widget state (tabs/dataframe) and the
    form/stream registries.
  - `zolvane.server` — Starlette app factory `create_app(...)`: HTTP
    session endpoints, the WebSocket event endpoint, event-message
    validation, typed change-value coercion and (async) dispatch, the
    file-upload endpoint, the SSE events endpoint, static frontend
    serving.
  - `zolvane.differ` — the protocol-2 tree differ (Phase 4): recursive,
    id-matched diff producing `update_props` / `replace` / `insert` /
    `remove` ops, with a full-tree fallback for anything it cannot
    express.
  - `zolvane.validators` — form field validators (Phase 4): callables
    `(value) -> str | None` (`required`, `min_length`, `max_length`,
    `email`, `number_range`), exposed as `zolvane.validators`.
  - `zolvane.cli` — `zolvane run app.py` (module loader + uvicorn),
    hardened in Phase 5: `--reload`, `--open`, `--proxy-headers`,
    `ZOLVANE_HOST`/`ZOLVANE_PORT` env defaults, `--workers` refusing
    anything but `1`, port-in-use and import-failure errors
    (exit 1), `--version`.
- **Validation:** incoming WebSocket messages are parsed as JSON and
  validated field by field in `zolvane.server.validate_event_message`
  (plain checks in Phase 2; no client data is ever `eval`/`exec`'d).

## Frontend (TypeScript/React)

- React 19 + TypeScript (strict) + Vite.
- The frontend is **built once, at framework build time**, and the compiled
  assets ship inside the Python wheel (`zolvane/static/` in the installed
  package). End users never install Node or run a build. See
  "Packaging" below for how the wheel build works.
- The frontend is a generic renderer: it receives complete UI trees from
  the server and renders the built-in component library. It contains no
  app-specific code. (Phase 4: it also applies patch replies to its
  local tree copy — `frontend/src/patch.ts` — and consumes the SSE
  stream channel.)
- Styling is driven by CSS-variable design tokens (`--zv-*`), with light and
  dark themes via `[data-theme]`. Tailwind is used only as a build-time
  internal tool (ADR 0004); app authors never write Tailwind classes.

## Communication (as built; Phase 4 additions marked)

- **Initial load:** HTTP GET serves the built frontend (the packaged
  `zolvane/static/` in an installed wheel, or the repo's
  `frontend/dist` for editable installs — or a placeholder page
  explaining how to build it if no build exists anywhere). The client
  then creates a session:
  `POST /api/sessions` with body `{"path": "/"}` →
  `{"session_id": "...", "tree": {...}}`, and opens
  `WebSocket /ws/{session_id}`. **(Phase 4)** The creation body may
  carry `"protocol": 2` to negotiate patch replies (below), or
  `"protocol": 3` for patch replies plus sequenced stream delta
  frames (ADR 0012); creation itself always returns the full tree.
  `GET /api/sessions/{id}/tree` re-renders, so it is an authoritative
  resync snapshot (including published stream text/seq).
- **Client → server events:** WebSocket messages of the form
  `{"type": "event", "element_id": "el-2", "event": "click"}` or
  `{"type": "event", "element_id": "el-3", "event": "change",
  "value": "Ada"}`. Event handlers are stored server-side per session in
  a registry rebuilt on each render; callables are never serialised into
  the tree.
- **Element identity:** by default ids are index-based in builder call
  order (`el-0`, `el-1`, ...), stable across re-renders of the same
  builder path — but conditional elements can shift them (ADR 0005 (c)).
  Since Phase 3 any interactive element accepts `key=`: its id is then
  `key-<key>`, immune to shifts, and its stored input value and handler
  binding travel with the key. Keyed elements do not consume positional
  indices.
- **Server → client updates:** after an event runs, the server re-runs the
  page builder for that session and replies
  `{"type": "tree", "tree": ..., "effects": [...]}` with the **complete
  new tree** (full replacement). **(Phase 4)** Protocol-2 sessions may
  instead receive `{"type": "patch", "ops": [...], "effects": [...]}`
  when the tree differ's ops encode smaller than the tree reply; the
  differ matches nodes by id recursively (`update_props` with only the
  changed props, `replace`, `insert`, `remove`) and falls back to a
  tree reply for structural cases it does not handle (sibling
  reorders, root changes, duplicate ids anywhere in a tree, and
  elements moving to a different parent) — see ADR 0007 for the measured budget
  (110 B patch vs 31,364 B tree on a 322-node page). Protocol 1 is
  unchanged and remains the default.
- **Effects channel (Phase 3):** one-shot side effects ride along with a
  tree reply in its `effects` list. The only effect type today is
  `{"type": "toast", "message": ..., "variant": ...}`, queued by
  `page.toast(...)` during a builder run or a handler. Effects are
  drained into exactly one reply — the one ending the current dispatch
  (or the session-creation reply) — and never repeated. The frontend
  renders toasts in a dismissible `aria-live` region.
- **Input semantics:** a `change` event first stores the new value in
  the session, then the page is re-rendered (so handler closures see the
  fresh value), then the element's `on_change` handler (if any) runs, and
  the page is re-rendered again before the reply is sent. Text-like
  inputs commit on blur or Enter, not per keystroke; `select`,
  `checkbox` and `slider` commit immediately on change. Change values
  are **strings on the wire**; the server coerces and validates them
  against the element's spec recorded at render time (numbers parse to
  `int`/`float`, checkbox takes `"true"`/`"false"`, select values must
  be among the options, slider values clamp into range). An invalid
  value is a dispatch error and leaves the stored value unchanged.
- **Modal close events:** a rendered modal registers a `close` handler;
  the frontend sends `{"event": "close"}` for its close button, a
  backdrop click, or the Escape key.
- **Errors:** unknown sessions/elements, malformed messages and handler
  exceptions are answered with `{"type": "error", "message": ...}`; the
  WebSocket and the server stay alive. Handler tracebacks are logged
  server-side only and never sent to the client.
- **Forms & validation (Phase 4):** inputs built inside
  `with page.form(on_submit=...)` register as fields of the form.
  Clicking the form's `submit_button` makes the frontend collect the
  form subtree's current input values from the DOM and send one
  `{"event": "submit", "values": {element_id: string}}` message. The
  server stores the values (coerced per spec; coercion failures become
  field errors), re-renders, runs each field's `validate=` callable,
  and — only if all pass — calls `on_submit`. Failures are attached to
  the failing nodes' `error` props in the reply (patch or tree); the
  frontend renders them under the field with `aria-invalid="true"`
  and `role="alert"`. After a failed submit, a field's `change` event
  re-validates that field, clearing or updating its error.
- **File upload (Phase 4):** the frontend's file input POSTs the chosen
  file as multipart form data to `/api/sessions/{session_id}/upload`
  with the `element_id` as a form field (and as a query parameter, so
  the size pre-check below can target the element's limit). The server
  checks the element's render-time spec (`max_bytes` → 413, `accept`
  list → 400, unknown session → 404), holds the bytes in the session's
  memory (never persisted or written to a path by the framework, and
  dropped on expiry; the multipart transport — Starlette's parser —
  may transiently spool large parts, over roughly 1 MB, to a temp
  file while parsing), sets the element's value to the file metadata,
  and the frontend then sends the normal `change` event so
  `on_change` and re-rendering flow through the existing dispatch.
  `page.file_upload(...)` returns an `UploadedFile`
  (`name`/`size`/`content_type`/`read()`/`text()`) or `None`. Upload
  errors return JSON and the frontend shows them in the error banner.
  Size is enforced in two layers: a Content-Length pre-check rejects
  an oversize body before it is parsed (limit + 64 KB of multipart
  overhead allowance), and an exact post-read check backstops it for
  chunked bodies without a Content-Length. **(Phase 6)** A third check
  enforces the per-session upload quota: the total bytes held across
  all of a session's uploads may not exceed the app's
  `max_upload_bytes_per_session` (default 50 MB) — an upload that
  would cross it gets a 413, and replacing a file on the same element
  frees its old bytes first. The `accept` check is
  **hint-level only**: it matches the filename extension and the
  client-asserted content type, with no content sniffing — a UX hint,
  not a security boundary; app authors must validate the content of
  untrusted uploads themselves. Likewise `UploadedFile.name` is
  attacker-controlled metadata and must never be used as a filesystem
  path without sanitising it first.
- **Streaming (Phase 4):** `GET /api/sessions/{session_id}/events` is
  an SSE channel (`text/event-stream`; unknown session → 404 before
  streaming starts; keep-alive comments every ~15 s). **(Phase 6)**
  Keep-alives do not count as session activity — an idle SSE
  connection no longer postpones session expiry; real activity
  (events, tree fetches, uploads, stream progress) does. Stream
  buffers are capped per key (`max_stream_chars`, default 1M chars:
  the crossing chunk is truncated to the cap and the stream ends
  with the SSE `error` event) and at most `max_concurrent_streams`
  (default 4) generator streams run per session — starting another
  publishes an `error` event instead. A capped stream's producer
  thread is told to stop and honours the flag at its next chunk
  boundary; a thread cannot be killed mid-computation. A button handler
  may be a **generator function** registered with
  `stream_into="key"`: dispatch starts it in a background task — the
  sync generator runs in a worker thread (`asyncio.to_thread`) so it
  never blocks the event loop — and each yielded string is appended
  to the session's stream buffer as it arrives. Publishing is
  coalesced (M2b step 1) and sequenced (step 2, ADR 0012):
  protocol-3 `event: stream` frames carry data
  `{"key", "seq", "chunk"}` (`seq` numbers frames per key from 1 for
  the session's life, `chunk` the coalesced delta); protocol-1/2
  sessions keep legacy `{"key", "seq", "chunk", "text"}` full-text
  frames. Frames go out at most once per 50 ms window or 1,024
  pending characters, with terminal events flushing immediately.
  `stream_output` snapshots render the published buffer prefix with
  its `stream_seq`; the frontend appends deltas only in exact
  sequence and resyncs from the tree on any gap, unknown key or SSE
  reconnect — text is never guessed. When the generator finishes,
  the server re-renders and publishes `event: refresh` with
  `{"key", "seq", "length"}` (terminal published watermark, not the
  full text); the frontend re-fetches the tree over HTTP (the
  simplest correct completion — ADR 0007). If the generator
  **raises**, the server first publishes `event: error` with data
  `{"key", "message", "seq", "length"}` (a generic message — the
  traceback is logged server-side only) and the frontend shows it
  in the error banner, so a partial buffer is never silently mistaken
  for a finished stream; the session stays usable. Handlers may also be **coroutine functions**, awaited by
  the async dispatch; **async generator functions are rejected** with
  a clear dispatch error. `page.stream_output(key)` renders the
  published server-side buffer prefix, so streamed text survives
  reconnects.
- **Loading state (Phase 4, frontend-only):** while a click/submit
  reply is outstanding, the clicked button is rendered disabled with
  `aria-busy` and a spinner, until any reply (tree, patch or error)
  arrives.
- **Reconnection:** the client keeps its session id in `sessionStorage`;
  on WebSocket close it retries with backoff (3 attempts) and, failing
  that, restores the session's current tree via
  `GET /api/sessions/{session_id}/tree`.

## UI trees, containers and theming (Phase 3)

- **Tree shape:** a node is `{"type", "id", "props"}`; container nodes
  additionally carry `"children": [node, ...]`. The tree root is
  `{"type": "page", "theme": <app theme>, "children": [...]}`. The
  frontend renderer is recursive and generic over node types.
- **Containers:** `page.row()` / `column()` / `card()` / `grid()` /
  `modal()` are context managers. The `Page` keeps a stack of children
  lists; entering a container pushes its `children`, so nested builders
  attach to the innermost open container. (A container's node is created
  when the method is *called*, so the inner container must be called
  after the outer one is entered — plain nested `with` blocks.)
  A closed modal builds its children into a sink list: the builder code
  runs uniformly on every render, but nothing reaches the tree. The
  modal node itself consumes a positional element id in both the open
  and the closed state, so toggling a modal never shifts the ids — or
  the stored input values and handler bindings — of its children or of
  any element after it (positional ids stay stable across modal
  toggles; covered by a regression test).
- **Modal state:** visibility lives in `session.modals` (framework
  state, deliberately not in the user's `page.state` dict), flipped by
  `page.open_modal(id)` / `page.close_modal(id)` — typically from button
  handlers — or by the built-in `close` event.
- **Tabs, sidebar, dataframe, charts (Phase 4):** `page.tab_group()` /
  `page.tab(label)` — the tab nodes are the header buttons' event
  targets; the active index is framework state (`session.ui_state`,
  keyed by the group id), only the active tab's children reach the
  tree, and inactive tabs' children are sink-built with the same
  id-stability discipline as modals. `page.sidebar()` is an ordinary
  container node; the frontend's `TreeView` splits top-level sidebar
  nodes out of the root flow into an `<aside>` (fixed
  `--zv-sidebar-width`, collapsing under the mobile breakpoint) and
  renders the remaining top-level children as the main column.
  `page.dataframe(...)` is a composite node: `table` row semantics
  plus server-side sorting/pagination whose state lives in
  `session.ui_state` keyed by the element id; its children are one
  header button per column followed (when paginated) by a page-label
  text and Previous/Next buttons, which the frontend renders into the
  table header and footer respectively. `page.chart(kind, data)` is
  an intentionally minimal built-in chart: the frontend renders an
  inline SVG bar/line chart with `role="img"`, an aria-label summary
  and a visually hidden data table — no charting library.
- **Theming:** `ui.App(theme="system" | "light" | "dark")` sets the
  initial theme, carried on the tree root. The frontend resolves it as:
  the visitor's stored choice (`localStorage`, set by the built-in
  sun/moon toggle in the app shell) wins; otherwise the app theme
  applies, with `"system"` following `prefers-color-scheme`. The active
  theme is the `data-theme` attribute on the document root; every
  component is styled purely from `--zv-*` tokens, and both themes
  define the complete colour/shadow token set (enforced by a styling
  test). Layout is responsive: rows stack and grids collapse to one
  column under a 640px breakpoint. **(Phase 6)** A tiny external boot
  script (`frontend/public/theme-init.js`, served as
  `/theme-init.js`) applies the stored/system resolution to
  `data-theme` during HTML parsing, before first paint, so the page
  no longer flashes the wrong theme while the bundle loads; token
  text contrast is verified by a computed WCAG check
  (`tests/unit/test_contrast.py`, ≥ 4.5:1 for 21 text pairs in both
  themes — ratios in ADR 0009), and modal dialogs trap keyboard
  focus (topmost-only Escape) with assertive `role="alert"` error
  toasts.
- **Styling hooks:** any element accepts `classes=` (extra class names)
  and `style=` (a dict of kebab-case CSS properties), serialised into
  props and applied by the renderer. They are optional — the default
  theme is designed to look complete without them, and no Tailwind
  classes are ever required from Python. **(Phase 6)** The renderer
  passes CSS custom properties (`--*` keys) through verbatim (React
  applies them as-is) and ignores non-string style values rather than
  coercing them — the Python side serialises every value to a string,
  so a non-string value can only come from a hand-crafted tree.

## Packaging (Phase 5)

- **Wheel layout.** The wheel contains the Python package plus the
  built frontend as `zolvane/static/` (`index.html` + `assets/*.js` /
  `*.css`). Measured: wheel 124,593 B (frontend JS 243.52 kB, CSS
  12.97 kB, `index.html` 0.41 kB); sdist ≈183 kB.
- **Build hook.** `hatch_build.py` is a hatchling custom build hook,
  scoped to the wheel target (`[tool.hatch.build.targets.wheel.hooks.custom]`
  in `pyproject.toml`). It either reuses a pre-staged
  `src/zolvane/static/` (the multi-stage Dockerfile stages the
  frontend there) or runs `npm ci && npm run build` in `frontend/`
  and force-includes the result as `zolvane/static` in the wheel.
  The hook **fails loudly** — a missing Node/npm (with no pre-staged
  frontend) or a failed frontend build fails the wheel build with a
  clear error; a wheel never silently ships without a frontend.
  (Implementation note, found empirically: copying the built files
  into `src/zolvane/static/` during the hook does *not* work —
  hatchling has already enumerated the package files by then — so the
  hook uses `build_data["force_include"]`, the documented mechanism.)
- **sdist.** Building an sdist needs no Node (the hook is
  wheel-target-only). The sdist carries the frontend source, the
  lockfile and `hatch_build.py`; a wheel built from the sdist still
  builds and bundles the frontend. The staging directory
  `src/zolvane/static` is excluded from the sdist and gitignored.
- **Serving.** `_discover_frontend_dist()` checks the packaged
  `zolvane/static/` first, then the repo's `frontend/dist` (editable /
  development installs). An installed wheel therefore serves the real
  UI with no Node on PATH and no checkout present — verified by the
  packaging tests. Without any built frontend, `/` serves the
  explanatory placeholder page (the API still works).
- **CLI.** `zolvane run app.py [--host] [--port] [--reload]
  [--workers 1] [--open] [--proxy-headers]`; `zolvane --version`.
  `--reload` runs uvicorn's reloader against the
  `zolvane.cli:_reload_app` factory, which re-loads the app file from
  the `ZOLVANE_RELOAD_APP_FILE` env var on every reload. `--workers`
  accepts only `1` (sessions live in process memory — see "Session
  handling"). `--open` polls until the server answers, then opens the
  URL in a browser. The server binds to localhost by default.
- **Health check.** `GET /health` returns `{"status": "ok"}` — a
  liveness check for proxies, systemd and Docker; it answers even
  without a built frontend and says nothing about session health.
- **Deployment.** Single-worker only (see `docs/DEPLOYMENT.md`):
  one process, no replica load-balancing, sessions lost on restart.
  Resource caps are server-enforced (Phase 6/9); authentication is
  an optional app hook with principal binding (M3a, ADR 0013) —
  credential issuance and network rate limiting stay in front of
  the server, by design. A
  multi-stage Dockerfile is verified by the CI `docker` job (image
  build + `/health` smoke); `docker-compose.yml` itself has not
  been run (no Docker in the development environment).
- **Packaging tests.** `tests/packaging/test_wheel.py` (gated behind
  `ZOLVANE_PACKAGING_TESTS=1`; slow — real builds): the wheel
  contains the frontend; a wheel build without Node fails loudly; the
  sdist builds without Node and carries the frontend source; a wheel
  built from the sdist contains the frontend; and the headline test —
  install the wheel in a fresh venv and serve the counter + greeting
  examples with Node removed from the server process's PATH (the
  test asserts Node is genuinely unreachable there).

## Session handling (as built in Phase 2)

- Every browser client gets an opaque session id
  (`secrets.token_urlsafe(32)`), kept by the frontend in `sessionStorage`
  for reconnects.
- **Isolation by construction:** all user state lives in a per-session
  `Session` object owned by the `SessionStore`. Framework code never
  stores user state in module-level or process-global mutable containers —
  this is a reviewed invariant, not a convention, and it is covered by an
  automated isolation test (events in one session provably never change
  another session's tree).
- Sessions expire after a configurable idle timeout (default 30
  minutes, `App(session_idle_timeout=...)`) and an absolute lifetime
  cap (default 24 hours, `session_max_lifetime`), and their ids
  rotate on activity once an hour old by default
  (`session_rotation_interval`, 60-second grace alias for the old
  id) — M3b, ADR 0014. Reaping is lazy (lookup, creation, cap
  counts) plus WS/SSE connection watchers that terminate channels
  to an expired session within ~15 s; there is no background
  thread. The WebSocket endpoint also re-validates the session on
  **every** message: an expired session never dispatches another
  event (an open connection can never outlive its session).
- **(Phase 6)** At most the app's `max_sessions` sessions (default
  1000) may be live at once; `SessionStore.live_count()` reaps expired
  sessions before the server compares against the cap. Idle SSE
  keep-alives do not reset the idle clock — only real activity does
  (see "Streaming").
- **Known limitation (documented honestly):** session state is held in
  process memory, so the default deployment is a **single worker process**.
  Multi-worker deployments require a shared external state store, which is
  out of scope for the MVP. Sessions are not persisted across restarts.

## Rendering lifecycle (as built in Phase 2)

1. User code defines pages and handlers (Python).
2. On session start the runtime executes the page builder and builds a UI
   tree (serialisable component nodes) plus that session's handler
   registry.
3. The tree is sent to the client, which renders it with React.
4. A user interaction fires an event → the server runs the bound Python
   handler from the session's current registry → the handler mutates
   session state.
5. The runtime re-runs the page builder and sends the **whole new tree**;
   the client replaces its rendered tree. **(Phase 4)** For
   protocol-2/3 sessions the server first diffs the old and new trees
   and sends a patch instead whenever it is smaller (see
   "Communication"); the lifecycle is otherwise unchanged — builders
   still produce complete trees, and patching is purely a transport
   optimisation with a full-tree fallback.

## Security posture

The full threat model is docs/THREAT_MODEL.md; the Phase 6 hardening
decisions are ADR 0009. Summary:

- **Sessions are bearer capabilities.** A session id is an unguessable
  random token (`secrets.token_urlsafe(32)`), and whoever presents it —
  over HTTP or WebSocket — owns that session: its state, its inputs and
  its event handlers. There is no additional authentication in v1, so a
  leaked session id is a leaked session; ids must be treated like
  credentials. Ids travel in API/WebSocket/SSE URLs, so they appear in
  server/proxy logs — protect those logs, and never share such a URL.
  The frontend keeps the id in `sessionStorage` (dies with the tab).
- **Session creation is unauthenticated but capped (Phase 6).** Anyone
  who can reach the server can create sessions, but at most the app's
  `max_sessions` (default 1000) may be live at once; creation beyond
  the cap returns HTTP 503, and expired sessions are reaped before
  counting. There is still no request *rate* limiting in the
  framework — production deployments should put their own
  authentication and rate limiting in front of Zolvane.
- **Resource caps (Phase 6, ADR 0009):** four `App(...)` limits bound
  what unauthenticated clients can make the single process hold —
  live sessions, total upload bytes per session, stream buffer
  characters per key, and concurrent streams per session (defaults in
  ADR 0009's table).
- **Security headers (Phase 6):** `create_app` wraps the Starlette app
  in an ASGI middleware that sets `X-Content-Type-Options: nosniff`,
  `Referrer-Policy: no-referrer` and a Content-Security-Policy
  (`default-src 'self'`, `script-src 'self'` with no inline scripts,
  `style-src 'self' 'unsafe-inline'` for React style attributes,
  `img-src 'self' data:`, `connect-src 'self'`, `object-src 'none'`,
  `base-uri 'self'`, `frame-ancestors 'self'`, `form-action 'self'`)
  on every HTTP response. The theme boot script is an external
  same-origin file (`theme-init.js`) precisely so `script-src` needs
  no `'unsafe-inline'`.
- **WebSocket origin check (Phase 6):** a handshake whose `Origin`
  header is present and does not match `Host` is rejected (1008)
  before accept — cross-site WebSocket hijacking defence-in-depth.
  A missing `Origin` (non-browser clients) is allowed.
- Secure defaults: dev server binds to localhost; production guidance
  (TLS termination at the proxy, `--proxy-headers` only behind a
  trusted proxy, auth/rate-limiting in front) is in
  `docs/DEPLOYMENT.md`.
- All event payloads are validated server-side; component props are typed.
- Assets are self-hosted (bundled), never loaded from production CDNs.
- No secrets in client-visible state: only explicitly exposed state is
  serialised to the browser.
