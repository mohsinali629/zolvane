# 0013. M3a auth hook and session/principal separation

- **Status:** Accepted
- **Date:** 2026-12-25

## Context

Sessions are bearer capabilities: `secrets.token_urlsafe(32)` ids in
`sessionStorage`, travelling in WS/SSE/API URL paths, with no binding
to a user. Whoever presents a session id owns the session until it
idle-expires (docs/THREAT_MODEL.md). M1b redacted ids from framework
logs, but a leaked id — proxy logs, a shared URL, a screenshot — is
still a leaked session, and there is no way for an app to know *who*
a session belongs to, render per-user UI, or cap sessions per user.
The only pre-M3a answer was "put an authenticating proxy in front",
which gates reachability but gives the app no identity and does not
stop a leaked id being replayed by another authenticated user.

M3 (safer deployment) starts here. The design constraints: additive
only on the frozen v1 API; no-auth apps byte-for-byte behaviourally
unchanged; the framework must not grow a user database, password
handling, or a login UI in this slice.

## Decision

- **Hook, not built-in login.** `App(auth=callable)` (additive,
  keyword-only). The hook receives an `AuthRequest` — a small
  framework-owned value (`method`, `path`, lower-cased `headers`,
  parsed `cookies`, `client_host`, with `header()`/`cookie()`
  lookups), deliberately not the Starlette request, so the contract
  survives transport changes and the hook cannot mutate routing or
  session state. It returns the **principal**: a non-empty identity
  string (user id, subject claim), or `None`/`False` to reject.
  Sync or async. The framework **sets no auth cookies** and stores
  no credentials: credentials arrive however the deployment
  provides them (a login service or proxy setting a cookie,
  proxy-injected identity headers, a bearer token the hook
  validates). Cookie flags (HttpOnly/SameSite/Secure) are therefore
  the issuer's job; docs/DEPLOYMENT.md gives the guidance. This is
  the smaller, safer fork: cookie *issuance* would mean owning
  login/logout/CSRF-token lifecycles, which is a later, separate
  decision if ever.
- **Binding.** The principal is stored on the session at creation
  and fixed for its life. Session creation runs the hook before
  path/cap checks (rejection → generic 401, no slot consumed).
  Every session-scoped request re-runs the hook and requires the
  same principal, compared with `hmac.compare_digest`: tree fetch,
  upload (before the body is read), SSE connect **and** each
  keep-alive tick (revoked credentials end the stream within one
  ~15 s interval), WebSocket handshake **and every message**
  (revocation takes effect on the next event, not the next
  reconnect; hooks must therefore be cheap — cache inside the hook
  if it consults a database). Authentication runs before the
  session lookup on scoped endpoints, so an unauthenticated caller
  gets the same generic 403 for known and unknown ids; wrong
  principal is the identical 403 body. Nothing in any refusal
  reveals which principal a session belongs to. One deliberate
  trade-off: an *authenticated* caller can distinguish a known
  session bound to another principal (403) from an unknown session
  (404, which drives the frontend's recreate flow) — a session
  existence oracle, not exploitable against 256-bit random ids,
  and the identical-403 guarantee above holds for unauthenticated
  callers. Found and accepted in independent review (2026-12-25).
- **Fail closed.** Hook exceptions and invalid returns (`True`,
  non-strings, empty or >1,024-char strings — a principal is an
  identity, not a token/profile blob) refuse the request: 500 with
  a generic body on HTTP, close 1011 on WebSocket. Only the
  exception type is logged; exception text, headers and cookies
  may carry credentials and are never logged by the framework.
- **`page.principal`** (additive) exposes the bound principal to
  builders/handlers for per-user rendering and action
  authorisation; `None` with no hook. It is an identity string
  only — not a user record, not a login session, no roles.
  Mapping it to accounts/permissions is the app's job, and
  authorisation *inside* handlers remains the author's
  responsibility: the hook authenticates, it does not authorise
  individual actions.
- **Per-principal cap.** `App(max_sessions_per_principal=N)`
  (additive, default `None` = no cap; requires `auth`) caps live
  sessions per principal (503 beyond), beside the global and
  per-client caps — one account cannot fill the pool, and users
  behind a shared NAT/proxy address are no longer only counted as
  one client.
- **No frontend change.** Same-origin `fetch`/EventSource/
  WebSocket already send cookies; header-based credentials work
  for non-browser clients and proxy injection. A 401 at session
  creation surfaces as the frontend's existing creation-failed
  error; redirecting to a login page is the deployment's job
  (proxy or a page the hook's issuer serves).
- **Public surface:** `App(auth=, max_sessions_per_principal=)`,
  `page.principal`, and one new export, `AuthRequest` (for hook
  typing). All additive; no-auth behaviour is unchanged, including
  error bodies and status codes.

## Consequences

- A stolen session id alone no longer suffices when `auth` is
  configured: replay also needs the principal's live credentials.
  Session ids still travel in URLs and still appear in
  reverse-proxy logs — protect those logs as before; M3a reduces
  the value of a leaked id, it does not stop the leak.
- What remains, honestly: no built-in login/logout, user store,
  password or token issuance/rotation; no per-action authorisation
  framework; static frontend shell and `/health` stay public (they
  carry no session data — hide them at the proxy if existence must
  be hidden); a principal's *own* credentials being stolen is
  still total compromise of their sessions; SSE revocation latency
  is up to one keep-alive interval.
- The hook runs often (every WS message, every SSE keep-alive).
  A slow hook adds latency to every event; the docs say so and
  tell authors to cache.
- Proven by integration tests (creation accept/reject/exception/
  invalid return, binding on tree/upload/SSE/WS, mid-connection
  revocation, per-principal cap, no-auth back-compat). No browser
  check was run in the build environment; independent Chromium
  review remains the browser proof (cookie transport through the
  real frontend is the part only a browser proves).
