# Zolvane Architecture

> Status: Phase 3 (design system & core components built). The backend
> modules, wire protocol, session handling and rendering lifecycle below
> describe the system **as built**; where the original Mode A target
> design differs (notably diff/patch updates), the difference is called
> out explicitly.

## Overview

Zolvane is a Python-first web UI framework. An app author writes Python only;
Zolvane serves a pre-built React/TypeScript single-page frontend and keeps it
in sync with Python-side component state over a persistent connection.

```
┌────────────────────────────┐   WebSocket (events, full-tree replies)
│  Python app (user code)    │ ◄──────────────────────────────► ┌──────────────────────┐
│  components + state        │   SSE (one-way streaming, Phase 4) │  Browser             │
│          │                 │ ───────────────────────────────► │  React frontend      │
│  Zolvane runtime (ASGI)    │        HTTP (initial page,       │  (pre-built, bundled │
│  Starlette (ASGI)          │ ◄─────── static assets) ──────── │   in the wheel)      │
└────────────────────────────┘                                  └──────────────────────┘
```

## Backend (Python)

- **ASGI server:** Starlette, served by Uvicorn. FastAPI is not a dependency;
  the app object is a standard ASGI callable, so Zolvane apps can be mounted
  inside larger Starlette or FastAPI applications.
- **Modules (as built):**
  - `zolvane.app` — `App` (page registration, rendering, app theme) and
    `Page` (the per-render builder: the full Phase 3 component library —
    containers, typography/display, inputs, buttons, feedback, modals).
  - `zolvane.session` — `Session` and `SessionStore`: per-session state,
    input values and specs, modal visibility, the one-shot effects queue,
    UI tree and handler registry; secure random ids and idle expiry.
  - `zolvane.server` — Starlette app factory `create_app(...)`: HTTP
    session endpoints, the WebSocket event endpoint, event-message
    validation, typed change-value coercion and dispatch, static frontend
    serving.
  - `zolvane.cli` — `zolvane run app.py` (module loader + uvicorn).
  - Planned for later phases: a diff/patch engine (Phase 4), SSE
    streaming (Phase 4).
- **Validation:** incoming WebSocket messages are parsed as JSON and
  validated field by field in `zolvane.server.validate_event_message`
  (plain checks in Phase 2; no client data is ever `eval`/`exec`'d).

## Frontend (TypeScript/React)

- React 19 + TypeScript (strict) + Vite.
- The frontend is **built once, at framework build time**, and the compiled
  assets ship inside the Python wheel (`src/zolvane/static/`). End users
  never install Node or run a build.
- The frontend is a generic renderer: it receives complete UI trees from
  the server and renders the built-in component library. It contains no
  app-specific code.
- Styling is driven by CSS-variable design tokens (`--zv-*`), with light and
  dark themes via `[data-theme]`. Tailwind is used only as a build-time
  internal tool (ADR 0004); app authors never write Tailwind classes.

## Communication (as built in Phase 2)

- **Initial load:** HTTP GET serves the built frontend (`frontend/dist`,
  or a placeholder page explaining how to build it if the build is
  missing). The client then creates a session:
  `POST /api/sessions` with body `{"path": "/"}` →
  `{"session_id": "...", "tree": {...}}`, and opens
  `WebSocket /ws/{session_id}`.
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
  new tree** (full replacement). Fine-grained diffing/patching is a
  Phase 4 goal — it does not exist yet.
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
- **Streaming:** Server-Sent Events are planned for Phase 4 (one-way
  server→client streams); not built in Phase 2.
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
- **Theming:** `ui.App(theme="system" | "light" | "dark")` sets the
  initial theme, carried on the tree root. The frontend resolves it as:
  the visitor's stored choice (`localStorage`, set by the built-in
  sun/moon toggle in the app shell) wins; otherwise the app theme
  applies, with `"system"` following `prefers-color-scheme`. The active
  theme is the `data-theme` attribute on the document root; every
  component is styled purely from `--zv-*` tokens, and both themes
  define the complete colour/shadow token set (enforced by a styling
  test). Layout is responsive: rows stack and grids collapse to one
  column under a 640px breakpoint.
- **Styling hooks:** any element accepts `classes=` (extra class names)
  and `style=` (a dict of kebab-case CSS properties), serialised into
  props and applied by the renderer. They are optional — the default
  theme is designed to look complete without them, and no Tailwind
  classes are ever required from Python.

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
- Sessions expire after a configurable idle timeout (default 30 minutes),
  checked on lookup and pruned on session creation. The WebSocket
  endpoint re-validates the session on **every** message: if the session
  has expired while a connection sat open, the server replies with a
  `session expired` error and closes the connection instead of
  dispatching the event (an open connection can never outlive its
  session).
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
   the client replaces its rendered tree. (The Mode A target design —
   re-render only the affected subtree, diff, and patch — is Phase 4
   work, not Phase 2 behaviour.)

## Security posture

- **Sessions are bearer capabilities.** A session id is an unguessable
  random token (`secrets.token_urlsafe(32)`), and whoever presents it —
  over HTTP or WebSocket — owns that session: its state, its inputs and
  its event handlers. There is no additional authentication in v1, so a
  leaked session id is a leaked session; ids must be treated like
  credentials (never logged, never put in URLs that get shared).
- **Session creation is unauthenticated and uncapped in v1.** Anyone who
  can reach the server can create sessions (each is cheap and expires
  after 30 idle minutes, but there is no creation cap or rate limit yet).
  A creation cap / rate limiting is on the Phase 6 hardening list, and
  production deployments should put their own authentication and rate
  limiting in front of Zolvane until then.
- Secure defaults: dev server binds to localhost; production guidance in the
  docs will cover TLS termination and proxy headers.
- All event payloads are validated server-side; component props are typed.
- Assets are self-hosted (bundled), never loaded from production CDNs.
- No secrets in client-visible state: only explicitly exposed state is
  serialised to the browser.
