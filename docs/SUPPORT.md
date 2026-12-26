# Support matrix

What is actually verified, stated plainly. "Supported" here means
exercised by the test suite or CI on that platform — not merely
expected to work. Last updated 2026-12-26 (subpath mount).

## Python

| Version | Status |
| ------- | ------ |
| 3.10 – 3.14 | **Supported** — full CI matrix, packaging tests included |
| < 3.10 | Not supported (`requires-python = ">=3.10"`) |
| > 3.14 | Untested; likely works, no claim made |

Runtime dependencies: Starlette, uvicorn, python-multipart. The
frontend ships pre-built inside the wheel — end users need no Node.
`pip install 'zolvane[desktop]'` adds pywebview (see Desktop).

## Browsers (web mode)

The frontend is a bundled React app using WebSocket + SSE.

| Browser | Status |
| ------- | ------ |
| Chromium (current) | **Verified** — Playwright CI job + independent real-browser review of reference flows (tabs, focus, overflow 320/390 px, streaming resync, auth, rotation, M1c components) |
| Firefox / Safari / Edge | **Unverified** — standard web platform APIs only, no browser-specific code paths known, but no test run exists; do not read this as a support claim |
| Mobile browsers | Layout verified at 320/390 CSS px in Chromium emulation; no real-device testing |

Accessibility: WCAG 2.2 AA is the target for reference flows —
contrast is computed by tests in both themes, tabs follow the APG
pattern, focus is managed on form errors. **No real screen-reader
testing has been done**; automated checks do not establish
conformance.

## Desktop mode (`zolvane[desktop]`, ADR 0016)

**Spiked, not supported.** The launch gate (loopback ephemeral
port, one-time token → HttpOnly cookie, exact-Host check), shutdown
lifecycle, and `auth=` composition are tested against the real
loopback server with a fake webview, and independently reviewed.
A real pywebview window is verified on Windows only:

| Platform | Webview | Status |
| -------- | ------- | ------ |
| Windows | WebView2 | Window verified 2026-12-25 (rendering + interaction, maintainer smoke) |
| macOS | WKWebView | Window unverified |
| Linux | GTK/WebKit or Qt | Window unverified; system libraries required beyond pip |

Theme choice and session restore do not persist across desktop
launches (private-mode storage). No installer/executable packaging.

## Deployment shape

- **Subpath mount supported and tested.** `zolvane.server.create_app(app)`
  can be mounted under a prefix (e.g. `/ui`) inside a larger Starlette
  application — shell, assets, session API, WebSocket, SSE and uploads
  all resolve under the prefix (`tests/unit/test_subpath_mount.py`).
  FastAPI's `app.mount(...)` uses the same ASGI `root_path` mechanism,
  but FastAPI is not a dependency and is not directly tested.
  `create_app` is outside the frozen v1 component API.

- **One worker, in-memory state.** Sessions, uploads and stream
  buffers live in process memory; lost on restart; no multi-worker
  serving. This is by design for now — a pluggable session store
  is the planned unlock.
- Sessions expire (30 min idle / 24 h absolute) and rotate hourly
  by default; each bound is tunable or disable-able.
- No built-in login or user store: `App(auth=...)` binds sessions
  to a principal your deployment authenticates.
- Session ids travel in WebSocket/SSE URLs; framework logs redact
  them, reverse-proxy logs are outside framework control. Auth
  binding + rotation bound, but do not eliminate, that exposure.

## Known limitations (consolidated)

- No stream-buffer reset API (use a fresh stream key per exchange);
  generator tasks cannot be force-cancelled; no handler timeout.
- Upload `accept=` is hint-level only, not a security boundary.
- Generic browser title ("Zolvane") unless the app shell sets one;
  npm audit status of frontend dependencies is unknown (registry
  access blocked in the build environment) — not claimed clean.
- Docker: the Dockerfile is CI-verified; `docker-compose.yml`
  itself has never been run.
- Beta: pin your version. The v1 API is frozen additive-only
  (ADR 0005), but the framework is young.

## Where to check

[Project status](../PROJECT_STATUS.md) is the detailed record of
what is verified and what is not, milestone by milestone.
[Threat model](THREAT_MODEL.md) covers the security boundaries;
[deployment](DEPLOYMENT.md) the production shape.
