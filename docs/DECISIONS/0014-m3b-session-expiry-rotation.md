# 0014. M3b session expiry and id rotation

- **Status:** Accepted
- **Date:** 2026-12-25

## Context

Before M3b a session had exactly one lifetime bound: an internal,
non-configurable 30-minute idle TTL. A client sending one real
event every <30 minutes — including an attacker replaying a leaked
id — kept the session (and the id's validity) alive indefinitely.
There was no absolute lifetime, no way for an app to tune expiry,
and no id rotation, so a passively leaked id (proxy log, shared
URL, screenshot) stayed useful for as long as the legitimate user
stayed active. M3a's principal binding means a leaked id alone is
not enough *when `auth` is configured*; without a hook the bearer
model's window was unbounded for active sessions.

Constraints: additive only on the frozen v1 API; the bundled
frontend must survive rotation transparently; no background thread
(single-worker process, lazy reaping already the pattern); expiry
must answer exactly like an unknown session (no new oracle).

## Decision

- **Three additive `App` options, secure by default, each
  disable-able with `None`:**
  - `session_idle_timeout=1800` (30 min) — the pre-M3b internal
    TTL, now configurable. Default unchanged, so existing apps
    keep their idle behaviour.
  - `session_max_lifetime=86400` (24 h) — **new bound, on by
    default.** This is the deliberate fork: secure-by-default
    over strict back-compat. It caps a leaked id even when its
    holder keeps it active, and bounds state retention. The cost
    is real: a genuinely long-lived session (wall dashboard,
    kiosk) is reset to a fresh session at 24 h — state is lost,
    the frontend restarts transparently with a visible notice.
    Apps that prefer the old behaviour set `None` (or a longer
    cap) explicitly; the choice is then theirs and documented in
    their code, not silently inherited.
  - `session_rotation_interval=3600` (1 h) — **new, on by
    default.** Once an id is an hour old, the next activity whose
    response can carry the new id rotates it. A passively leaked
    id therefore dies within ~1 hour + grace even while the
    session lives on. Rotation does not help against an attacker
    actively using the id (they receive the rotated id like any
    client) — with `auth`, binding is the defence there; rotation
    shrinks the passive-leak window, which is the common case
    (logs, screenshots).
  Invalid values (non-numbers, bools, non-positive, non-finite)
  raise `ValueError` at construction.
- **Activity, precisely.** Counts: a validated WebSocket event
  message from the bound principal (touched before dispatch, so a
  long handler cannot idle-expire mid-flight; idle expiry is also
  deferred while a dispatch holds the session lock), a tree
  fetch, a successful upload, stream chunk progress, and renders.
  Does **not** count: SSE connect, SSE keep-alives (Phase 6 rule
  kept — an open-but-idle tab must still expire), WebSocket
  handshakes, auth re-checks, refused/malformed requests, static
  assets, `/health`. A generator blocked between yields does not
  hold its session; one actively yielding does, subject to the
  absolute cap.
- **Expired = gone, indistinguishably.** State, uploads, stream
  buffers are freed, stream tasks/timers cancelled, SSE
  subscribers dropped. Scoped HTTP answers the same 404
  `unknown session` body as a never-existed id; WebSocket answers
  `session expired` + close 1008 (or is proactively closed by the
  watcher, below). No new existence oracle: with `auth`, the M3a
  ordering (auth before lookup, generic 403 unauthenticated) is
  unchanged.
- **Rotation mechanics.** The session object is untouched — state,
  principal binding, uploads, stream sequence numbers all carry
  over; only the id changes, and `created_at` does not move
  (rotation never extends the absolute lifetime). Delivery: every
  WebSocket reply (tree/patch, and error replies after binding was
  verified for that message), tree-fetch responses, successful
  upload responses, and an SSE `session` event when connecting
  via a grace alias carry the current `session_id`. The bundled
  frontend adopts it (sessionStorage + SSE reopen; the WebSocket
  stays open). Older frontends ignore the extra field and degrade
  to the expiry/recreate flow when the grace window ends.
  Uploads rotate only on success, so a refused upload never
  strands a client with an id it never learned. No rotation
  trigger on principal change: binding forbids principal change
  (403), so there is nothing to rotate on; no on-demand API in
  this slice.
- **Grace alias, bounded and justified.** The rotated-away id
  stays valid for 60 seconds as an alias for the same session
  (one alias per session; a later rotation replaces it). This
  exists for in-flight requests and a second tab still holding
  the old id: they learn the new id from their next response
  instead of losing the session. The cost is stated plainly: a
  leaked old id remains usable for up to 60 s after rotation.
  60 s is a framework constant, not an `App` option — the
  trade-off stays small by construction. Aliases never count
  against session caps.
- **Reaping without a background thread.** Lazy on lookup,
  creation, and before every cap count (expired sessions/aliases
  never count), plus connection watchers: the SSE keep-alive tick
  ends the stream if the session expired, and each WebSocket has
  a watcher task that sleeps to the expiry deadline (polling at
  most every 15 s, since activity moves the idle deadline) and
  closes the socket. Open-but-idle channels therefore terminate
  within ~15 s of expiry — the same bound as M3a SSE revocation.
  Memory stays bounded by the caps plus one alias per session.
- **Frontend expiry UX.** On `session expired` / `unknown
  session` the shell starts a fresh session in place with a
  visible notice (state resets; no manual reload). This is what
  makes the 24 h default livable.
- **Clock injection.** `SessionStore(clock=...)` (internal, not
  public API) drives all expiry/rotation arithmetic, so tests use
  a fake clock with no real sleeps. `SessionStore(ttl_seconds=)`
  remains as an alias for the idle timeout.

## Consequences

- Default behaviour changes in two ways, both flagged here and in
  the changelog: sessions now die at 24 h however active, and ids
  rotate hourly on activity. Both are one keyword away from off.
  Non-browser clients that ignore `session_id` in replies must
  start adopting it or disable rotation — after the grace window
  their id is dead.
- What remains, honestly: ids still travel in URLs and appear in
  reverse-proxy logs (rotation bounds a leaked id's life; it does
  not stop the leak); an actively-replaying attacker without
  `auth` still owns the session until absolute expiry; expiry of
  an open channel is enforced within ~15 s, not instantly; a
  session with no open channel and no requests is reaped lazily,
  so its memory is freed on the next lookup/creation/cap check,
  not at the deadline instant.
- Proven by fake-clock integration tests (idle, absolute despite
  activity, activity resets, keep-alive is not activity, freeing
  + task cancellation, rotation state/binding/grace, caps,
  proactive WS/SSE termination) and frontend adoption/restart
  tests. No browser check was run in the build environment;
  independent Chromium review remains the browser proof.
