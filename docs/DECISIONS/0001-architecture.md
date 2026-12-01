# 0001. Overall architecture: ASGI backend + pre-built React frontend

- **Status:** Accepted
- **Date:** 2026-12-01

## Context

Mode A research (see the Mode A report) compared Streamlit, NiceGUI,
Gradio, Shiny for Python, Reflex, Solara, Panel and Dash. The recurring
failure modes were: full-script reruns (Streamlit), build tooling leaking
onto app authors (Reflex requires Node/Bun in the author's environment),
state-at-scale confusion from global state (NiceGUI), and heavy boilerplate
callback graphs (Dash). Three architecture combinations were evaluated:
(a) pure server-driven HTML with minimal JS, (b) ASGI backend + pre-built
SPA frontend shipped in the wheel, (c) WASM/Pyodide client-side Python.

## Decision

Adopt (b): a Starlette ASGI backend in Python (mountable inside FastAPI
apps, but FastAPI is not a dependency), plus a React +
TypeScript frontend that is compiled at framework build time and shipped
inside the Python wheel. Communication: WebSocket for bidirectional events
and UI patches, SSE for one-way streaming, HTTP for the initial page and
static assets. Session state is per-session and in-process (single-worker
default, documented honestly).

## Consequences

- App authors need only Python — no Node, no build step.
- The framework needs a TypeScript maintainer for the frontend; that cost is
  accepted deliberately.
- In-process session state limits default deployment to one worker process;
  multi-worker support needs an external store and is out of MVP scope.
- Fine-grained updates (diff/patch) avoid full reruns and full page reloads.

## Alternatives considered

- (a) Server-driven HTML/minimal JS: simpler, but caps the component
  richness and interactivity the product promises.
- (c) WASM/Pyodide: removes the server round-trip but shifts heavy payloads
  and cold-start cost to the browser and breaks the "Python on the server"
  model (secrets, databases) the target apps need.
- Full-rerun model (Streamlit-style): rejected — the central product
  differentiator is fine-grained reactivity without reruns.
