# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Fixed

- **Phase 4 independent-review fixes:**
  - **Differ cross-parent moves (Blocker):** an element that moves to
    a different parent between renders now falls back to a full-tree
    reply instead of being diffed in place, which corrupted the
    client's tree; duplicate element ids anywhere in a tree (not just
    among siblings) also fall back.
  - **Upload size enforcement:** an oversize `Content-Length` is now
    rejected with 413 before the multipart body is parsed (the exact
    post-read check remains as the backstop).
  - **Streaming failures are visible:** a generator that raises
    mid-stream now produces an SSE `error` event with a generic
    message (no traceback) that the frontend shows in its error
    banner, instead of the partial output silently looking final.
  - **Change-validation gating:** a field's validator no longer runs
    on `change` before the field has been validated (an error state
    or a submit attempt on its form) — changing a field in a
    never-submitted form cannot produce a validation error anymore.
  - **Protocol strictness:** session creation rejects a `protocol`
    of `2.0` or `True`; only the ints 1 and 2 are accepted.
  - **Documentation accuracy:** the upload "never touches disk" claim
    was wrong above ~1 MB (the multipart parser spools large parts to
    a temp file); docs now state that upload bytes are held in
    session memory and never persisted or written to a path by the
    framework, with the transport spooling noted. `accept=` is
    documented as a hint-level check (extension + client-asserted
    content type, no sniffing — not a security boundary) and
    `UploadedFile.name` as attacker-controlled metadata.

### Added

- **Phase 4 interactivity & state** (additive extensions to the frozen
  v1 API, recorded in ADR 0007):
  - **Protocol-2 patch replies (opt-in):** session creation accepts
    `"protocol": 2`; event replies become `{"type": "patch", "ops":
    [...]}` whenever the new tree differ's ops (`update_props`,
    `replace`, `insert`, `remove`, matched by element id) encode
    smaller than the full tree — with an automatic full-tree fallback.
    Protocol 1 (default) is byte-identical to before. Measured: a
    one-node change on a 322-node tree patches in 110 B vs 31,364 B
    (0.35%; budget ≤ 10%, test-enforced).
  - **Forms & validation:** `page.form(on_submit=...)` context manager
    and `page.submit_button(...)`; inputs accept `validate=` callables
    and the new `zolvane.validators` module (`required`, `min_length`,
    `max_length`, `email`, `number_range`, exported as
    `ui.validators`). Submit stores the form's values, validates every
    field server-side, and calls `on_submit` only when all pass;
    failures return as `error` props rendered under the fields with
    `aria-invalid`/`role="alert"`, and a later `change` re-validates
    the edited field.
  - **File upload:** `page.file_upload(label, accept=None,
    max_bytes=5_000_000, on_change=None)` returning an in-memory
    `UploadedFile` (`name`/`size`/`content_type`/`read()`/`text()`);
    multipart POST to `/api/sessions/{id}/upload` with per-element
    size (413) and accept (400) enforcement; bytes are held in
    session memory (never persisted by the framework; the multipart
    transport may transiently spool large parts while parsing).
    New runtime dependency: `python-multipart`.
  - **Streaming (SSE):** `GET /api/sessions/{id}/events` event stream;
    generator button handlers (`on_click=gen_fn, stream_into="key"`)
    run in a worker thread and stream chunks into
    `page.stream_output(key)` buffers (server-side, reconnect-safe),
    ending with a `refresh` event; coroutine handlers are awaited;
    async generator handlers get a clear dispatch error.
  - **Deferred Phase 3 components:** `page.tab_group()`/`page.tab()`
    (sink-built inactive tabs, id-stable), `page.sidebar()` (app-shell
    `<aside>` layout), `page.dataframe(...)` (server-side sorting and
    pagination on `table` semantics).
  - **Built-in charts:** `page.chart("bar"|"line", data)` — minimal,
    dependency-free inline SVG charts with `role="img"`, an aria-label
    summary and a visually hidden data table.
  - **Loading state:** while a click/submit reply is outstanding, the
    clicked button is disabled with `aria-busy` and a spinner.
  - New examples: `examples/streaming.py`, `examples/form.py`,
    `examples/upload.py`, all driven live in verification.

- **Phase 3 design system & core components** (additive extensions to the
  frozen v1 API, recorded in ADR 0006):
  - `key=` on every interactive element — key-derived element ids immune
    to conditional-element shifts (the ADR 0005 remedy), with a headline
    key-stability test.
  - Layout containers as context managers — `row`, `column`, `card`,
    `grid(columns=1..6)` — with recursive tree children and a recursive
    frontend renderer; responsive collapse on narrow screens.
  - Typography/display: `heading(level=1..3)`, `badge`, `divider`,
    `metric`, `table` (dict or list rows, real `<table>`), `image` with
    a required `alt` parameter.
  - Inputs: `textarea`, `number_input`, `select`, `checkbox`, `slider`;
    `text_input` gains `placeholder`/`disabled`; `button` gains
    `variant` (`primary`/`secondary`/`danger`) and `disabled`. Wire
    change values stay strings; the server coerces/validates them per
    element (numbers parse, select membership, slider clamping).
  - Feedback: `page.toast(...)` one-shot effects delivered in the reply's
    `effects` list and shown in an `aria-live` toast region; `progress`
    (progressbar ARIA) and `spinner`.
  - Modal dialogs: `page.modal(id, title)` container plus
    `open_modal`/`close_modal` helpers; `role="dialog"` rendering with
    close button, backdrop-click and Escape close events.
  - Theming: complete `--zv-*` token sets for light and dark (parity
    enforced by styling tests), `App(theme="system"|"light"|"dark")`,
    and a built-in theme toggle persisting to `localStorage`.
  - Optional styling hooks `classes=`/`style=` on every element;
    `examples/gallery.py` exercising every component interactively.

### Changed

- **API v1 freeze (ADR 0005):** `Page.title()` renamed to
  `Page.heading()` — it emits an `<h1>`, and `title` already means the
  application title in `App(title=...)`. The wire node type is renamed
  to `heading` as well. No backwards-compatibility alias: the rename
  landed before the freeze, so `heading` is the only name. The counter
  example's handler now reads/writes `page.state` inside the handler
  instead of relying on a render-time closure value, and the
  `text_input` docstring now states that change events fire on
  blur/Enter, not per keystroke.

### Fixed

- **Phase 3 review fixes** (independent review: APPROVE WITH FIXES, one
  blocker; no frozen v1 behaviour changed):
  - **Modal toggling shifted element ids (blocker):** a closed modal
    consumed no positional id, so opening it shifted the ids of its
    children and of every following element, migrating stored input
    values between inputs. The modal node now consumes a positional id
    in both the open and closed states; ids and values are stable
    across open/close (regression-tested in the reviewer's probe shape).
  - **Non-finite numbers poisoned sessions:** `nan` / `inf` / `-inf`
    and overflowing numeric literals (`1e999`, huge integers) sent to
    `number_input` or `slider` are now rejected as dispatch errors,
    leaving the stored value unchanged and the tree strict-JSON
    serialisable.
  - **Disabled inputs are enforced server-side:** `text_input` records
    `disabled` in its input spec, and a crafted `change` event to a
    disabled input is rejected instead of stored.
  - **`table()` mixed rows:** rows mixing dicts and lists now raise
    `ValueError` instead of silently dropping the list rows; ragged
    list rows are padded with empty strings to a uniform width.
  - **Modal focus management:** opening a dialog moves focus into it
    and closing restores focus to the previously focused element (a
    full focus trap remains Phase 6 scope).
  - **Toast flood cap:** at most 20 toasts may be queued per session;
    further `page.toast()` calls are dropped silently until the queue
    drains.
- **Zombie WebSocket:** an open WebSocket connection could keep
  dispatching events after its session had expired, because the session
  was only checked at connect time. The server now re-validates the
  session on every message; an expired session gets an error reply and
  a clean close. Covered by a regression test with a short session TTL.
- **Duplicate page registration:** registering the same path twice with
  `@app.page` silently overwrote the first page. It now raises
  `ValueError` at registration time.

### Added

- Phase 2 core runtime (vertical slice): `zolvane.App` / `zolvane.Page`
  public API with `heading`, `text`, `button` and `text_input` elements;
  per-session state in a `SessionStore` (secure random session ids, idle
  expiry, isolation by construction); Starlette server with
  `POST /api/sessions`, `GET /api/sessions/{id}/tree` and a WebSocket
  event channel with full-tree re-rendering; a real React frontend that
  renders the UI tree, dispatches click/change events, shows server errors
  and reconnects with backoff + tree restore; a working
  `zolvane run app.py` CLI (module loader with clear error messages);
  `examples/counter.py` and `examples/greeting.py`; unit, integration
  (including the session-isolation headline test) and real-server tests.
- Phase 1 engineering foundation: project governance documents (README,
  CONTRIBUTING, CODE_OF_CONDUCT, SECURITY), Python packaging with hatchling
  and `src/` layout, CLI stub, React + TypeScript + Vite frontend scaffold
  with CSS-variable design tokens, pytest/Vitest smoke tests, GitHub Actions
  CI, architecture documentation and ADRs 0001–0004.

## [0.1.0.dev0] - 2026-12-01

### Added

- Initial project skeleton. No runtime features yet.
