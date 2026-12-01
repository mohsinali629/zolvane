# 0005. Freeze the v1 public API

- **Status:** Accepted
- **Date:** 2026-12-01

## Context

Phase 2 built the core runtime as an API *prototype*: `App`, `Page` with
`title` / `text` / `button` / `text_input`, per-session state, a WebSocket
event round-trip and the `zolvane run` CLI. Before Phase 3 builds a
component library on top of it, the API went through an independent DX
review (in the example apps, not just in the abstract). The review verdict
was *freeze with changes*:

- `Page.title()` was misnamed — it emits a top-level heading (`<h1>`),
  while `App(title=...)` already uses "title" for the application title.
- Registering two pages for the same path silently overwrote the first.
- A WebSocket connection stayed able to dispatch events after its session
  had expired (a "zombie" connection), because the session was only
  looked up once, at connect time.
- The counter example taught a fragile idiom: its handler wrote a value
  captured from the render-time closure instead of reading `page.state`
  inside the handler.
- Element identity, the `text_input` value model and the session model
  were implemented but not written down as contract.

All review fixes have been applied. This ADR freezes the resulting API as
**v1**. Zolvane is pre-alpha (`0.1.0.dev0`); the rename below was made
*before* the freeze precisely so that no backwards-compatibility alias is
needed.

## Decision

The v1 public API is frozen as implemented:

```python
import zolvane as ui

app = ui.App(title="Counter")            # application title

@app.page("/")                           # register a page builder
def counter(page: ui.Page) -> None:
    page.heading("Counter")              # <h1> (renamed from title())
    page.text("Count: 0")                # paragraph
    page.button("Increment", on_click=increment)
    name = page.text_input("Your name", value="", on_change=None)  # -> str
    page.state                           # plain dict, per session
```

- `App(title=...)` — the application title (unchanged meaning).
- `@app.page(path)` — registers a page builder. **Registering the same
  path twice raises `ValueError`**; it never silently overwrites.
- `Page.heading(text)` — a top-level heading, rendered as `<h1>`. This is
  the renamed `Page.title()`; there is **no alias** for the old name.
- `Page.text(text)` — a paragraph.
- `Page.button(label, on_click)` — `on_click` is a zero-argument callable.
- `Page.text_input(label, value="", on_change=None) -> str` — returns the
  input's current value (see the dual model below).
- `page.state` — a plain `dict`, owned by the session.
- All event handlers are **zero-argument callables**.

The frozen contract also includes the following semantics:

**(a) Execution model.** A page builder runs when a session is created
and produces a JSON UI tree plus a per-session handler registry. On an
event, the server runs the registered handler (which mutates
`page.state`), then **re-runs the builder and replies with the whole new
tree** (full replacement — no diffing/patching in v1; that is Phase 4).

**(b) `text_input` dual model.** The *return value is the primary model*:
during a render, `text_input(...)` returns the value most recently sent
by that session's browser, or `value` before the first change. The
optional `on_change` is secondary and has a precisely defined order on a
`change` event: (1) the new value is stored, (2) the page is re-rendered
once, rebuilding the handler registry, (3) the *fresh* registry's
`on_change` runs — so a handler closure defined in the builder reads the
new value from the return value — and (4) the page is re-rendered again
for the reply. Change events fire when the browser **commits** the input
(on blur or Enter), never per keystroke.

**(c) Positional element identity (known constraint).** Element ids are
call-order indices within a render (`el-0`, `el-1`, ...). They are stable
across re-renders of the same builder path, but **conditional elements
can shift ids**: if a builder emits an extra element before an
interactive one on some renders, the interactive element's id — and the
input value / handler binding stored under it — moves with its position.
This is an accepted v1 constraint, recorded here so nobody discovers it
by accident. The scheduled remedy is an optional `key=` parameter for
interactive elements, planned for **Phase 3**.

**(d) Session model.** Session ids are **bearer capabilities**: whoever
holds a session id owns that session. Sessions live in an in-process
store (single-worker deployment), keyed by `secrets.token_urlsafe(32)`
ids, and expire after **30 minutes idle** (configurable). The WebSocket
endpoint **re-validates expiry on every message**; an expired session
gets an error reply and a clean close instead of dispatch. Session
creation is unauthenticated and uncapped in v1 (a creation cap / rate
limit is Phase 6 hardening work — see ARCHITECTURE.md, "Security
posture").

## Consequences

- Phase 3 builds the component library against a stable contract; new
  elements may be *added*, but v1 signatures and semantics above do not
  change without a new ADR.
- Example and test code use `page.heading(...)`; the wire node type is
  `heading` as well, so Python API, protocol and docs use one word.
- Handlers that read/write `page.state` inside the handler body (the
  counter example's idiom) are the documented pattern; closure-captured
  render values are a snapshot, not live state.
- The positional-identity constraint is public knowledge from day one,
  with `key=` on the Phase 3 roadmap as its remedy.
- The zombie-WebSocket fix is covered by a regression test
  (`test_websocket_cannot_dispatch_after_session_expiry`) that drives a
  real expiry against an open connection.

## Alternatives considered

- **Keep `title()` and add `heading()` as an alias:** rejected — two
  names for one element, and a permanent ambiguity with `App(title=...)`,
  bought only to avoid a rename that is still free pre-alpha.
- **Keep the old name and document the confusion:** rejected — every new
  user would trip over it; the review flagged it as the top DX issue.
- **Silent overwrite for duplicate page paths (last registration wins):**
  rejected — it hides wiring mistakes that a `ValueError` surfaces
  immediately at import time.
- **Diff/patch updates now instead of full-tree replies:** rejected for
  v1 — the full re-render model is simple, correct and fast enough at
  this scale; fine-grained patching is Phase 4 and does not change the
  public API frozen here.
- **Stable user-supplied ids as the *only* identity model:** rejected
  for v1 — mandatory ids would tax every beginner example; positional
  ids keep the first app trivial, and optional `key=` (Phase 3) covers
  the conditional-element case.
