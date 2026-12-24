# Zolvane Threat Model

_Last updated: 2026-12-25 (M3b session expiry/rotation, ADR 0014;
M3a auth hook, ADR 0013). Companion to ADR 0009 and the
"Security posture" section of docs/ARCHITECTURE.md. This document is
deliberately plain about what Zolvane does **not** protect against —
a threat model that claims everything is handled helps no one._

## System summary

A Zolvane deployment is a single Python process serving: a pre-built
React frontend (static files bundled in the wheel), a JSON/WebSocket
API (`POST /api/sessions`, `GET /api/sessions/{id}/tree`,
`POST /api/sessions/{id}/upload`, `GET /api/sessions/{id}/events`,
`WebSocket /ws/{id}`), and the app author's Python page builders and
event handlers, executed server-side per session event. All session
state lives in process memory. The supported deployment is one
worker behind a TLS-terminating reverse proxy (docs/DEPLOYMENT.md).

## Assets

- **Session state** — the user's `page.state`, input values, uploaded
  files, stream buffers: the data a session has accumulated.
- **Session ids** — the bearer credentials that guard that state.
- **The handler registry** — the ability to invoke the app's event
  handlers (i.e. to make the app *do* things) for a session.
- **Server availability** — CPU, memory and event-loop time of the
  single process; every session shares it.
- **App integrity** — the app author's Python code and the data it
  touches through handlers (databases, files, downstream APIs) are
  the author's assets; the framework's job is not to expand who can
  reach them.

## Actors

- **The app author** — writes the Python app. Fully trusted: their
  code runs with the server's privileges by design.
- **The visitor's browser** — runs the bundled frontend; semi-trusted
  (it can be replaced by a hand-crafted client at any time, so the
  server validates everything it sends).
- **A malicious visitor** — connects directly, crafts protocol
  messages, creates sessions, uploads files, starts streams.
- **A malicious web page** in a visitor's browser — tries to use the
  browser's ambient authority against a Zolvane server (cross-site
  WebSocket hijacking, cross-origin framing).
- **A network attacker** — between browser and server (mitigated by
  TLS at the proxy, a deployer responsibility).

## Trust boundaries

1. **Browser ↔ server.** Everything arriving over HTTP/WebSocket is
   untrusted input: event messages are parsed as JSON and validated
   field by field; change values are coerced/validated against the
   element's render-time spec; uploads are size/accept-checked.
   Nothing client-supplied is `eval`'d or `exec`'d.
2. **Framework ↔ app code.** There is **no** boundary here, and
   pretending otherwise would be security theatre: page builders and
   handlers are the author's own Python, running in-process.
   Zolvane is not a sandbox for untrusted code — never run a builder
   you would not run as a script.
3. **Session ↔ session.** State lives in per-session objects owned by
   the store; framework code keeps no user state in process-global
   containers (a reviewed invariant, covered by an automated
   isolation test). One session's events can never read or mutate
   another session's state through the protocol.

## The bearer-session model — and its consequences

A session id is `secrets.token_urlsafe(32)` (256 bits of entropy).
**Without an auth hook, whoever presents a session id owns that
session**: its state, its inputs, its uploads, and the right to
fire its handlers. There is no second factor and no binding to a
user account, IP or browser.

With `App(auth=...)` configured (M3a, ADR 0013), the session is
additionally **bound to a principal**: the identity the hook
returned at creation. Every session-scoped request (tree, upload,
SSE connect + keep-alive re-check, WebSocket handshake + every
message) re-runs the hook and requires the same principal
(constant-time comparison; generic 403 otherwise). A leaked
session id alone is then not enough — replay also needs the
principal's live credentials, and revocation takes effect on the
next event (SSE: within one keep-alive interval). The hook is
only as strong as the credentials it validates; the framework
issues none.

Consequences, stated plainly:

- A leaked session id is a leaked session — with `auth`
  configured, only for someone who also holds that principal's
  credentials. Its useful life is bounded (M3b, ADR 0014): ids
  rotate hourly on activity (old id dead after a 60-second grace
  window), sessions idle-expire after 30 minutes without
  activity, and die absolutely 24 hours after creation however
  active they are. All three bounds are `App` options
  (`session_rotation_interval`, `session_idle_timeout`,
  `session_max_lifetime`; `None` disables each). Treat ids like
  credentials either way.
- Ids travel in API/WebSocket/SSE **URLs**. The framework redacts
  them from the logs it controls (M1b): uvicorn access/error logs
  show `/api/sessions/<redacted>/...` and `/ws/<redacted>`, and app
  log lines carry a short hash tag (`sess:xxxxxxxx`) instead of
  the id. Logs outside the framework's control — reverse-proxy
  access logs, hosting-platform request logs — still see the raw
  path; protect those accordingly, and never share a URL
  containing a session id.
- The bundled frontend keeps the id in `sessionStorage` (dies with
  the tab), not `localStorage`, and never puts it in the page URL.
- Guessing is not a viable attack (256-bit random ids, and lookups
  are exact matches in a dict).
- Session *fixation* is not applicable in the usual sense: ids are
  minted server-side only, and a client cannot choose its own id.

## Threats and mitigations

| Threat | Mitigation (as built) | Residual risk |
| --- | --- | --- |
| Session hijacking via leaked id | Bearer model is documented (above); ids are high-entropy; expiry bounds the window. With `App(auth=...)` (M3a) sessions bind to a principal and every scoped request re-checks credentials, so a leaked id alone is refused (generic 403) | Without `auth`, a leaked id works until expiry. With `auth`, stealing the principal's own credentials is still total compromise; no revocation UI (revoke at the credential issuer — the next event/keep-alive enforces it). |
| Cross-site WebSocket hijacking (malicious page + visitor's browser) | Origin/Host match enforced on the WS handshake (Phase 6) and, since Phase 9, on the state-creating HTTP endpoints too (`POST /api/sessions`, uploads — a mismatched `Origin` gets 403; a missing one, i.e. a non-browser client, stays allowed); CSP `frame-ancestors 'self'` limits framing | Non-browser clients are out of scope for this attack by construction. |
| XSS through rendered content | React escapes all text/props it renders; the CSP (`script-src 'self'`, no inline scripts) is defence-in-depth; assets are self-hosted, never CDN | App authors can still build unsafe UI by rendering attacker text as *their own* content choices — escaping is React's, and it holds, but authors must not bypass the renderer. |
| Resource exhaustion by unauthenticated clients | Session-creation cap (503) **plus a per-client session cap** (Phase 9: `max_sessions_per_client`, default 100, also 503 — one client can no longer fill the global cap); with `auth`, creation requires accepted credentials and an optional per-principal cap (`max_sessions_per_principal`, M3a) bounds one account; per-element upload size + per-session upload quota (413); stream buffer cap + per-session stream concurrency cap; toast queue cap (Phase 6/4/3); **bounded event queues** (Phase 9: SSE subscriber and stream queues capped at 1000 items — a non-consuming subscriber is dropped, never blocking publishers); **WebSocket message cap** (Phase 9: 1 MiB, error reply + 1009 close) | No request *rate* limiting: a client can churn create/expire cycles or fire cheap events rapidly. Deployer rate limiting is required for hostile environments (below). The per-client identity is the direct peer address — behind a reverse proxy without `--proxy-headers`, all clients share the proxy's identity and the per-client cap applies to that aggregate. |
| Memory growth via long-lived idle sessions | 30-minute idle expiry (configurable, M3b); SSE keep-alives do not count as activity (Phase 6); absolute lifetime cap (24 h default, M3b) however active; expired state/uploads/streams freed and stream tasks cancelled on reaping | A client sending one real event every <30 min keeps a session until the absolute cap — bounded by the session cap and the cap itself. Reaping is lazy (lookup/creation/cap counts, connection watchers), so a dead session with no channel/requests frees its memory at the next reap, not at the deadline instant. |
| Malformed/hostile protocol messages | Field-by-field validation; unknown elements/events rejected; invalid change values rejected without touching stored state; handler exceptions answered with a generic error, traceback logged server-side only | Builder/handler bugs can still make a session unusable (its own session only). |
| Invoking handlers for elements the client cannot see | Elements inside a closed modal or an inactive tab are sink-built — their handlers are registered (so positional ids stay stable) but the elements are not rendered. Dispatch rejects any element id that is not present in the session's current rendered tree (Phase 8), so a crafted client cannot invoke a hidden handler even if it guesses the (positional, predictable) id | The session's *own* rendered handlers remain invocable by whoever holds the session id — that is the bearer model above, not a separate gap. |
| Concurrent mutation of one session (two connections, or a dispatch racing a stream completion) | Each session owns an `asyncio.Lock` (Phase 9): event dispatch and a stream's completion render are serialised per session, so handler bodies for one session never run concurrently against its registries. The lock is not held while a generator runs | Two connections sharing one session id still share the session itself (the bearer model) — serialisation prevents corruption/interleaving, not shared control. |
| Malicious uploads | Per-element size cap enforced pre-parse (Content-Length), **at the ASGI receive level while the body arrives** (Phase 9: reading stops with 413 as soon as the counted bytes cross the limit, so a chunked body without Content-Length is aborted mid-stream instead of consumed in full), and post-read; per-session quota; bytes held in memory only, never written to a path by the framework (the multipart parser may transiently spool large parts to a temp file); `accept=` is documented as a *hint-level* check | **Content is not inspected.** A file that passes the size/accept checks can contain anything. Authors must validate content before trusting it (see below). `UploadedFile.name` is attacker-controlled — never use it as a filesystem path unsanitised. |
| Error/message information disclosure | Client-visible errors are generic; stream failures publish a generic message; no version/stack data in responses; `/health` returns only `{"status": "ok"}` | Error *text* for validation problems (unknown element, bad value) is descriptive by design — it reveals protocol details, not data. |
| Clickjacking | CSP `frame-ancestors 'self'` | Same-origin embedding is deliberately allowed. |
| MIME sniffing / content-type confusion | `X-Content-Type-Options: nosniff` on every HTTP response; uploads are never served back by the framework | If an author serves uploaded bytes themselves, they own the content-type decision. |

## Explicitly out of scope — deployer / author responsibilities

- **Login, user store, and per-action authorisation.** M3a adds an
  auth *hook* (principal binding, above), not accounts: credential
  issuance/rotation, passwords, MFA, and login/logout UX belong to
  your login service/proxy. The hook authenticates; authorising
  individual actions inside handlers (via `page.principal`) is the
  author's job. The static shell and `/health` stay public.
- **TLS.** Terminate HTTPS at the proxy; the dev server's plain HTTP
  is for local development. Session ids are credentials — never
  serve them over plaintext HTTP in production.
- **Network rate limiting / DDoS protection.** The in-framework caps
  bound per-session and total-session resources; request-rate
  limiting, connection limits and volumetric protection belong to
  the proxy/CDN layer.
- **Upload content validation.** Malware scanning, image decoding
  safety, archive handling — the author's job (see the uploads row
  above).
- **Multi-worker / multi-replica scaling.** Sessions are in-process;
  scaling out requires an external session store, which is future
  work, not a configuration option. Do not run `--workers > 1` (the
  CLI refuses) or multiple replicas behind a load balancer and
  expect sessions to survive.
- **Persistence.** Sessions (and uploads/streams in them) vanish on
  restart and expiry. Durable data belongs in the author's database.
- **App-code vulnerabilities.** SQL injection, unsafe queries,
  secrets in app code, overly broad handlers — the framework cannot
  see or stop these.
- **Supply chain.** The wheel bundles a compiled React frontend built
  from `frontend/package-lock.json`-pinned dependencies at build
  time; verifying that pipeline is a release-process concern.

## Known limitations (security-relevant)

Kept in sync with PROJECT_STATUS.md "Known limitations":

- Sessions are bearer capabilities (above) unless `App(auth=...)`
  binds them to a principal (M3a). Even then: session ids still
  travel in URLs (proxy logs see them — M1b redaction covers only
  framework logs), there is no built-in login, and SSE revocation
  latency is up to one keep-alive interval (~15 s).
- Generator streams cannot be force-cancelled: the buffer cap stops
  *accumulation*, and a cooperative generator stops at its next
  yield, but a generator stuck in one long computation runs that
  step to completion in its worker thread.
- ~~The session cap counts live sessions process-wide (per app),
  not per client~~ — closed in Phase 9: `max_sessions_per_client`
  (default 100) caps the live sessions one client may hold, so a
  single client can no longer fill the global cap. What remains:
  client identity is the direct peer address as the server sees it,
  so behind a reverse proxy without `--proxy-headers` every client
  shares the proxy's identity and the cap applies to that aggregate;
  and there is still no request *rate* limiting (churn is bounded by
  the caps, not by request frequency) — deployer-side rate limiting
  remains recommended for hostile environments.
