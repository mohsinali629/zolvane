# Zolvane Architecture

> Status: Phase 1 (foundation). This document records the architecture
> decided in Mode A research. It describes the target design; modules marked
> *(planned)* do not exist yet.

## Overview

Zolvane is a Python-first web UI framework. An app author writes Python only;
Zolvane serves a pre-built React/TypeScript single-page frontend and keeps it
in sync with Python-side component state over a persistent connection.

```
┌────────────────────────────┐        WebSocket (events, patches)
│  Python app (user code)    │ ◄──────────────────────────────► ┌──────────────────────┐
│  components + state        │        SSE (one-way streaming)   │  Browser             │
│          │                 │ ───────────────────────────────► │  React frontend      │
│  Zolvane runtime (ASGI)    │        HTTP (initial page,       │  (pre-built, bundled │
│  Starlette (ASGI)          │ ◄─────── static assets) ──────── │   in the wheel)      │
└────────────────────────────┘                                  └──────────────────────┘
```

## Backend (Python)

- **ASGI server:** Starlette, served by Uvicorn. FastAPI is not a dependency;
  the app object is a standard ASGI callable, so Zolvane apps can be mounted
  inside larger Starlette or FastAPI applications.
- **Modules (planned):**
  - `zolvane.app` — application object, page registration, ASGI entry point.
  - `zolvane.components` — the component library (server-side definitions
    that serialise to a UI tree).
  - `zolvane.state` — per-session reactive state and dependency tracking.
  - `zolvane.runtime` — session manager, event dispatch, diff/patch engine.
  - `zolvane.transport` — WebSocket and SSE endpoints.
  - `zolvane.cli` — `zolvane run`, project scaffolding, diagnostics.
- **Validation:** pydantic models for event payloads and component props at
  the trust boundary.

## Frontend (TypeScript/React)

- React 19 + TypeScript (strict) + Vite.
- The frontend is **built once, at framework build time**, and the compiled
  assets ship inside the Python wheel (`src/zolvane/static/`). End users
  never install Node or run a build.
- The frontend is a generic renderer: it receives a UI tree + patches from
  the server and renders the built-in component library. It contains no
  app-specific code.
- Styling is driven by CSS-variable design tokens (`--zv-*`), with light and
  dark themes via `[data-theme]`. Tailwind is used only as a build-time
  internal tool (ADR 0004); app authors never write Tailwind classes.

## Communication

- **Initial load:** HTTP GET serves `index.html` + static assets; the client
  opens a WebSocket and requests the initial UI tree for its session.
- **Client → server events:** WebSocket messages (clicks, input changes),
  validated against pydantic schemas.
- **Server → client updates:** the runtime computes a minimal diff of the UI
  tree and sends a patch over the same WebSocket.
- **Streaming:** Server-Sent Events for one-way server→client streams (e.g.
  token streaming from an LLM, progress updates) where no client events are
  needed on that channel.
- **Reconnection:** on WebSocket drop the client reconnects with its session
  id; the server re-sends the full current tree for that session (patch
  stream is not replayed).

## Session handling

- Every browser connection gets an opaque session id (secure random token,
  stored in a cookie for reconnects).
- **Isolation by construction:** all user state lives in a per-session state
  object owned by the session manager. Framework code must never store user
  state in module-level or process-global mutable containers — this is a
  reviewed invariant, not a convention.
- Sessions expire after a configurable idle timeout and are cleaned up by a
  background task.
- **Known limitation (documented honestly):** session state is held in
  process memory, so the default deployment is a **single worker process**.
  Multi-worker deployments require a shared external state store, which is
  out of scope for the MVP.

## Rendering lifecycle

1. User code defines components and state (Python).
2. On session start the runtime executes the page function and builds a UI
   tree (serialisable component nodes).
3. The tree is sent to the client, which renders it with React.
4. A user interaction fires an event → the bound Python handler runs →
   state changes are tracked.
5. The runtime re-renders only the affected subtree, diffs it against the
   previous tree, and sends a patch.
6. The client applies the patch and React re-renders the changed components.

## Security posture

- Secure defaults: dev server binds to localhost; production guidance in the
  docs will cover TLS termination and proxy headers.
- All event payloads are validated server-side; component props are typed.
- Assets are self-hosted (bundled), never loaded from production CDNs.
- No secrets in client-visible state: only explicitly exposed state is
  serialised to the browser.
