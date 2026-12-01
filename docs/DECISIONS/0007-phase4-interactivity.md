# 0007. Phase 4: patch protocol, forms, uploads, streaming

- **Status:** Accepted
- **Date:** 2026-12-01

## Context

Phase 2's frozen v1 model (ADR 0005) re-renders the whole page and
replies with the complete UI tree after every event. That is simple
and correct, but the payload grows with the page. Phase 4 adds
interactivity & state — fine-grained updates, forms & validation,
file upload, streaming — without changing any frozen v1 signature or
semantic. Three design questions needed decisions:

1. How do event replies get smaller without breaking protocol-1
   clients (including every Phase 2/3 test)?
2. How do generator/async handlers fit a dispatch path that was
   synchronous, and how does streamed output reach the browser?
3. What is the form model: when do values move, when does validation
   run, and when may `on_submit` fire?

## Decision

**Patch protocol (opt-in, negotiated per session).** Session creation
accepts an optional `"protocol": 2` field. Protocol-1 sessions (the
default; no field) behave exactly as frozen — full-tree replies,
always. For protocol-2 sessions, the server diffs the previous and new
trees with a recursive id-matched differ (`zolvane.differ`) and
replies `{"type": "patch", "ops": [...], "effects": [...]}` **only
when the patch's JSON encoding is smaller than the tree reply's**;
otherwise (including structural cases the differ does not handle —
sibling reorders, root theme changes, duplicate ids anywhere in a
tree, and elements moving to a different parent) it falls back to
the full tree. The last two are global pre-checks (Phase 4 review
fix): ids must be unique across the whole tree, not just among
siblings, and an id present in both trees must have the same parent
in both — a cross-parent move cannot be expressed with id-matched
ops, and diffing it in place would corrupt the client's tree. Ops are `update_props` (changed props only; a changed
prop *key set* becomes a `replace`), `replace`, `insert`
(`parent_id` + final index; the root's pseudo-id is `"root"`) and
`remove`, ordered so clients can apply them sequentially. Measured
budget evidence: on a 322-node tree where one text node changes, the
patch reply is 110 bytes vs 31,364 bytes for the tree reply (0.35%;
the Phase 4 budget is ≤ 10%), covered by an automated test.

**Forms model.** `with page.form(on_submit=...)` groups inputs; each
input built inside registers as a field of the form. A
`page.submit_button(...)` inside the form fires a `submit` event
whose payload carries the form subtree's current input values
(collected by the frontend from the DOM, drafts included). The server
(1) stores the pending values, coercing per element spec (coercion
failures become field errors), (2) re-renders, (3) runs each field's
`validate=` callable (`zolvane.validators`: `required`,
`min_length`, `max_length`, `email`, `number_range`) on its coerced
value, (4a) on any failure: attaches each error to the field node's
`error` prop in the reply and does **not** call `on_submit`;
(4b) on success: calls `on_submit` (zero-arg; it reads values via the
usual input return values / `page.state`). After a failed submit, a
field's normal `change` event re-validates that field, clearing or
updating its error. Change-validation is **gated** (Phase 4 review
fix): a field's validator runs on `change` only once the field has
been validated before — it has an error state, or its form has had a
submit attempt (submit attempts record the form's fields in the
session's validated set). Before any submit attempt, changing a
field never produces a validation error. The frontend renders errors under the field with
`aria-invalid="true"` and `role="alert"`.

**Uploads.** `page.file_upload(...)` records a spec (accept list,
`max_bytes`, default 5 MB) at render time. The frontend POSTs the file
as multipart form data to `/api/sessions/{id}/upload`; the server
validates session (404), element spec, size (413) and accept list
(400), holds the bytes **in the session's memory** (never persisted
or written to a path by the framework, and dropped on expiry — note
the multipart transport, Starlette's parser, may transiently spool
large parts, over roughly 1 MB, to a temp file while parsing; that
spooling is transport behaviour, not framework storage), sets the
element's value to the file metadata, and the frontend then sends
the normal `change` event so `on_change` + re-render flow through
the existing dispatch. The builder-side return value is an
`UploadedFile` (`name`, `size`, `content_type`, `read()`, `text()`)
or `None`. Size is enforced in two layers (Phase 4 review fix): a
Content-Length pre-check rejects a body larger than the element's
`max_bytes` plus a 64 KB multipart-overhead allowance *before* the
body is parsed, and the exact post-read length check backstops it
(e.g. for chunked bodies with no Content-Length). The `accept` check
is **hint-level only** (Phase 4 review fix): it matches the filename
extension and the client-asserted content type, with no content
sniffing — a UX hint, **not a security boundary**; app authors must
validate the content of untrusted uploads themselves. Likewise,
`UploadedFile.name` is attacker-controlled metadata and must be
treated as untrusted — never used as a filesystem path without
sanitising it first.

**Streaming & handler kinds.** Dispatch is now async
(`dispatch_event_async`); the synchronous `dispatch_event` remains as
a compatibility wrapper with identical behaviour for sync handlers.
Handlers may be coroutine functions (awaited). A **generator
function** registered as `page.button(..., on_click=gen,
stream_into="key")` runs in a background task: the sync generator
executes in a worker thread (`asyncio.to_thread`, so a sleeping
generator never blocks the event loop), each yielded string is
appended to the session's server-side stream buffer for that key and
published to the session's SSE subscribers. The SSE endpoint
`GET /api/sessions/{id}/events` (unknown session → 404 before
streaming) emits `event: stream` with `{"key", "chunk", "text"}`
(`text` = full accumulated buffer) and, when the generator finishes
and the page has been re-rendered, `event: refresh`, which makes the
frontend re-fetch the tree — the simplest correct completion
mechanism, chosen deliberately over patching over SSE.
`page.stream_output(key)` renders the buffer, so streamed text is
part of every tree and survives reconnects. Async generator handlers
are rejected with a clear dispatch error (documented, tested).
**Failure semantics** (Phase 4 review fix): if a generator raises,
the chunks already yielded stay in the buffer, the server publishes
an SSE `error` event (`{"key", "message"}` — a generic message; the
traceback is logged server-side only, never sent) before the closing
`refresh`, and the frontend shows the message in its error banner —
a partial buffer must never silently look like a finished stream.
The session remains fully usable after a failed stream.

**Deferred Phase 3 components, now built.** `page.tab_group()` /
`page.tab(label)` (active index is session framework state keyed by
the group id; inactive tabs' children are sink-built with the same
id-stability discipline as modals), `page.sidebar()` (a container the
frontend shell splits into an `<aside>` beside the main column),
`page.dataframe(...)` (`table` row semantics + server-side sorting
and pagination; sort/page state is session framework state keyed by
the element id), and `page.chart(kind, data)` — intentionally minimal
built-in bar/line charts rendered as accessible inline SVG
(`role="img"`, aria-label summary, visually hidden data table); no
charting library. While a click/submit reply is outstanding, the
frontend marks the clicked button busy (`aria-busy`, disabled,
spinner) — a frontend-only loading state.

## Consequences

- Protocol 1 remains the compatibility guarantee: all Phase 2/3 tests
  pass unchanged, and any client that never sends `"protocol": 2`
  sees byte-identical behaviour.
- Patch replies make large pages cheap to update, but the differ is
  deliberately conservative: anything it cannot express falls back to
  a full tree, so worst-case behaviour is v1 behaviour.
- Streamed text is session state, not a transient channel: reconnect
  and tree restore show the complete buffer. The cost is one
  server-side buffer per stream key per session.
- Uploads are bounded by the per-element `max_bytes` and live in
  process memory, consistent with the documented single-worker,
  in-process session model.
- The form model keeps values server-coerced and validation
  server-side; the frontend's DOM collection is a transport detail,
  and a crafted client cannot bypass validators by skipping the UI.

## Alternatives considered

- **Patch by default for all sessions:** rejected — it would change
  the frozen v1 wire behaviour; opt-in negotiation keeps the freeze
  honest.
- **Diff/patch over SSE for stream completion:** rejected for now —
  a `refresh` event + tree re-fetch is simpler and always correct;
  the stream events themselves already give token-by-token updates.
- **Run generators directly on the event loop:** rejected — a sync
  generator that sleeps (the common fake/real AI case) would stall
  every session; the worker-thread + queue bridge costs little.
- **Validate on the frontend only:** rejected — client-side checks
  are a UX nicety, never a boundary; the server is the authority.
- **Write uploads to a temp directory:** rejected — holding uploads
  in session memory matches the session lifecycle exactly and the
  framework itself leaves nothing behind. (The one exception is the
  multipart parser's own transient spooling of large parts during
  parsing — transport behaviour, documented above.)
