# 0009. Phase 6 hardening: resource caps, security headers, WS origin check, SSE activity, accessibility fixes

- **Status:** Accepted
- **Date:** 2026-12-04

## Context

Phases 2–5 shipped a working framework with a documented list of
deliberate gaps (PROJECT_STATUS "Known limitations"): session creation
was unauthenticated and uncapped, no security headers were sent, the
WebSocket handshake had no origin check, stream buffers and generator
tasks were unbounded, uploads had no per-session quota, idle SSE
keep-alives postponed session expiry forever, modal focus management
was partial (no trap; Escape closed *every* open modal), error toasts
were announced politely, the page flashed the wrong theme before React
loaded, metric deltas were always success-green, `styleFor` mangled
CSS custom properties, a text input's Enter-commit could double-fire
`on_change` when the blur followed, and no performance numbers had
ever been measured. Phase 6 closes that list. The frozen v1 API
(ADR 0005) is unchanged; the only API *addition* is four optional
keyword-only limits on `App(...)`.

## Decision

### Resource caps (server-enforced, app-configurable)

All four limits are `App(...)` keyword arguments with defaults chosen
so a small deployment never notices them and a public one is bounded:

| Limit | Default | Enforcement |
| --- | --- | --- |
| `max_sessions` | 1000 | `POST /api/sessions` → **503** once the cap is reached; expired sessions are reaped (`SessionStore.live_count()`) before counting, so idle-expired sessions never block new ones. |
| `max_upload_bytes_per_session` | 50,000,000 (50 MB) | An upload that would push the session's total held upload bytes past the quota → **413**; replacing a file on the same element frees its old bytes first. Complements the per-element `max_bytes` from Phase 4. |
| `max_stream_chars` | 1,000,000 | A chunk that would grow a stream key's buffer past the cap is truncated to the cap, published as a final `stream` event, and the stream ends with the SSE `error` event (buffer-cap message) before `refresh` — the Phase 4 visible-failure channel. |
| `max_concurrent_streams` | 4 | Starting a stream while the session is at the cap does not start it; an SSE `error` event ("Too many streams…") is published instead. The click still replies with the current tree. |

Stream stop semantics: the producer runs in a worker thread, and a
Python thread cannot be killed. The consumer sets a stop flag the
producer checks at each chunk boundary, so a cooperative generator
stops at its next yield; a generator blocked in one long computation
between yields finishes that step first. This is documented in
`run_stream`'s docstring rather than papered over.

### Security headers + Content-Security-Policy

`create_app` now returns the Starlette app wrapped in a small ASGI
middleware (`SecurityHeadersMiddleware`) that sets, on every HTTP
response (existing values are never overwritten):

- `X-Content-Type-Options: nosniff`
- `Referrer-Policy: no-referrer` — chosen over `same-origin`: the app
  never relies on `Referer` for anything, and the strongest policy
  also protects any future URL shape from leaking to third parties.
- `Content-Security-Policy` (the value lives in
  `zolvane.server.CONTENT_SECURITY_POLICY`):
  `default-src 'self'; script-src 'self'; style-src 'self'
  'unsafe-inline'; img-src 'self' data:; connect-src 'self';
  object-src 'none'; base-uri 'self'; frame-ancestors 'self';
  form-action 'self'`.

The policy is the strongest one the built frontend verifiably works
under (the suite drives the app with the headers present, and a live
check fetched the page, boot script, JS and CSS and completed a
WebSocket round-trip under them):

- `script-src 'self'` with **no** `'unsafe-inline'`: the frontend has
  no inline scripts. The theme boot script (below) is an external
  same-origin file precisely so this stays true — no hash bookkeeping
  and no inline-script exception.
- `style-src 'self' 'unsafe-inline'` is the one deliberate relaxation:
  stylesheets are same-origin files, but React sets per-element
  `style` *attributes* (the renderer's `styleFor` output, the
  progress bar's width), and CSP offers no narrower switch for style
  attributes. Style attributes cannot execute script.
- `img-src 'self' data:` — `data:` covers inline data-URI images
  (the gallery example uses one).
- `frame-ancestors 'self'` rather than `'none'`: same-origin
  embedding (the common internal-dashboard case) keeps working;
  cross-origin framing is blocked.

### WebSocket origin check

The `/ws/{session_id}` handshake now rejects a request whose `Origin`
header is present and whose host does not exactly match the `Host`
header (close code 1008, before `accept()`). A missing `Origin`
(non-browser clients: CLIs, tests, native apps) is allowed — browsers
always send `Origin` on WebSocket handshakes, and non-browser clients
have no ambient-authority problem for this check to solve. This is
cross-site WebSocket hijacking defence-in-depth; the session id
remains the actual credential (see docs/THREAT_MODEL.md).

### SSE keep-alives are not activity

The `/events` keep-alive comment no longer touches the session.
Expiry is driven by real activity only (events, tree fetches,
uploads, stream progress/completion). The alternative — a maximum
SSE connection lifetime with forced reconnect — was rejected: it
adds reconnect churn for every idle client to fix a problem the
simpler change already solves (an idle connection no longer pins a
session). When a session does expire, its stream events stop and the
client's next interaction gets the usual expired-session handling.

### Accessibility

- **Modal focus trap:** Tab/Shift+Tab cycle through the open dialog's
  focusable elements. Open modals register on a module-level stack;
  only the **topmost** modal answers Tab/Escape, so Escape closes
  exactly one dialog (previously every open modal's listener fired).
  Focus still moves into the dialog on open and is restored to the
  opener on close.
- **Error toasts are assertive:** `role="alert"` (implicit
  `aria-live="assertive"`); info/success stay `role="status"`.
- **Theme flash:** `frontend/public/theme-init.js` — a tiny classic
  script loaded in `<head>` — sets `data-theme` from the stored
  choice / OS preference during parsing, before first paint. The
  `data-theme="light"` attribute in `index.html` is now only the
  no-JavaScript fallback. (An inline script would have forced
  `script-src 'unsafe-inline'` or a hash; an external file keeps the
  CSP strict — see above.) Caveat, documented honestly: an app that
  *pins* a theme differing from the visitor's system preference can
  still re-theme when the first tree arrives, because the static
  `index.html` cannot know the app's theme; the stored-choice and
  system cases — the ones that flashed on every load — are fixed.
- **`prefers-reduced-motion`:** spinner animation and the progress
  bar transition are disabled under the media query.
- **Metric delta colouring:** the renderer classifies the delta
  string — leading `+`/positive → success colour, leading
  `-`/negative → danger colour, zero or unparseable (e.g. a text
  label) → muted neutral. Previously every delta was green.
- **`styleFor`:** CSS custom properties (`--*`) are passed through
  verbatim (React applies them as-is; kebab-to-camel conversion
  corrupted them). Non-string values are ignored, never coerced —
  the Python side serialises style values to strings, so a
  non-string means a hand-crafted tree.
- **DraftInput double-fire:** an Enter commit followed by a blur
  (before the server's reply landed) sent the same change twice and
  ran `on_change` twice. The component now remembers the last draft
  it sent and suppresses the duplicate; the marker resets when the
  server sends a new value.
- **Contrast:** a computed WCAG check (`tests/unit/test_contrast.py`)
  parses the token values from `index.css` and asserts ≥ 4.5:1 for
  21 text foreground/background pairs in both themes. Exactly one
  pair failed: light-theme warning badge text
  (`--zv-color-warning` on `--zv-color-warning-soft`, 4.02:1). The
  token was darkened minimally, `#b25e09` → `#9c5206` (same hue
  family), which also lifts warning text on the page background and
  surfaces. Measured ratios (both themes, computed by the check's
  own code on 2026-12-04):

  | Pair | Light | Dark |
  | --- | --- | --- |
  | body text on bg / surface / raised | 17.76 / 16.57 / 17.76 | 16.43 / 15.27 / 13.96 |
  | muted text on bg / surface / raised | 5.98 / 5.58 / 5.98 | 7.37 / 6.85 / 6.26 |
  | primary button label (normal / hover) | 5.37 / 6.85 | 6.29 / 8.30 |
  | danger button label (normal / hover) | 5.43 / 7.01 | 6.41 / 8.17 |
  | secondary button label (normal / hover) | 17.76 / 15.29 | 13.96 / 12.94 |
  | badge info / success / warning / danger | 4.59 / 4.67 / **4.98** / 4.57 | 4.78 / 6.03 / 6.27 / 5.15 |
  | badge neutral | 5.58 | 6.85 |
  | warning text on page background | 5.80 | 8.78 |
  | field error on bg / raised | 5.43 / 5.43 | 6.41 / 5.45 |
  | toast text | 17.76 | 13.96 |

### Performance measurement

`benchmarks/benchmark.py` measures a real server (gallery example):
session creation, WebSocket round-trips for both protocols, 50
concurrent sessions, and per-session memory via `tracemalloc`.
Results and method are in docs/PERFORMANCE.md. Nothing was
embarrassingly slow, so no optimisation was bundled into this phase;
protocol 2's win is payload size (Phase 4), not round-trip latency,
and the numbers say so honestly.

## Consequences

- Public deployments get bounded memory/CPU exposure from
  unauthenticated session creation, uploads and streams — the caps
  are per-app tuning knobs, not a substitute for deployer-side rate
  limiting and authentication (docs/THREAT_MODEL.md).
- `create_app` returns the middleware-wrapped ASGI app rather than
  the bare Starlette instance (the return annotation changed
  accordingly); it remains a plain ASGI callable for uvicorn /
  TestClient / mounting.
- The wheel now also bundles `theme-init.js` (a `frontend/public/`
  asset, copied into `dist/` by Vite and force-included like the
  rest of the frontend).
- Browser E2E is **still** unrun (no browser in the development
  environment) and the Dockerfile is **still** unverified; neither
  is claimed anywhere.

## Alternatives considered

- **Rate limiting session creation (token bucket) instead of a
  cap:** rejected as the only mechanism — a rate limit alone still
  allows unbounded live sessions over time. The cap bounds memory
  directly; deployers can add rate limiting in front.
- **Inline theme boot script + CSP hash:** rejected — every
  `index.html` change would silently invalidate the hash; an
  external file keeps `script-src 'self'` sufficient.
- **Maximum SSE connection lifetime:** rejected (see above).
- **Killing runaway generator threads:** impossible in Python;
  the stop-flag design is the honest version.
