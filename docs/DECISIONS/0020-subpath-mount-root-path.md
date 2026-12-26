# 0020. Subpath mounting: root_path-aware shell and frontend base

- **Status:** Accepted
- **Date:** 2026-12-26

## Context

ARCHITECTURE.md claimed Zolvane apps "can be mounted inside larger
Starlette or FastAPI applications", but nothing tested it. An audit
mounted the ASGI app under `/ui` in a parent Starlette app and
found the server endpoints already worked under the prefix
(Starlette `Mount` strips it into `root_path`), while everything
the browser was told to fetch did not:

- the built `index.html` references root-absolute assets
  (`/assets/...`, `/theme-init.js`) — 404 under a mount;
- the frontend called root-absolute `/api/sessions`, tree, SSE
  events, `/ws/{id}` and upload URLs — 404 under a mount;
- session creation sent `window.location.pathname` (including the
  prefix) as the page path — no page registered for `/ui/`;
- API responses lost `Cache-Control: no-store`, because
  `SecurityHeadersMiddleware` compared the full scope path against
  `/api/` — a real, if quiet, security-header regression;
- there was also no documented embedding entry point: `App` has no
  ASGI accessor, so mounting required knowing about the
  undocumented `zolvane.server.create_app`.

Alternatives considered: relative URLs throughout (fragile for
deep-linked pages at arbitrary paths, and the WebSocket URL needs
an absolute path anyway); a Vite `base` rebuild per deployment
(end users never build the frontend); softening the docs to
"root-only" (mounting is a standard ASGI expectation and the fix
turned out small).

## Decision

**Serving is `root_path`-aware; unmounted serving is byte-for-byte
unchanged.**

- `spa_fallback` checks `request.scope["root_path"]`. When set, it
  serves a rewritten shell: `src="/` / `href="/` references are
  prefixed with the root path, and `<meta name="zv-base"
  content="...">` is injected into `<head>`. A meta tag rather
  than an inline script keeps the `script-src 'self'` CSP intact.
  The root path is attribute-escaped; it comes from mount/proxy
  configuration, never from the request line.
- The frontend reads the meta tag once (`frontend/src/base.ts`,
  validating it is a plain absolute path) and prefixes every
  API/WebSocket/SSE/upload URL with it; the session page path is
  the pathname with the prefix stripped. With no meta tag the base
  is `""` and every URL is exactly as before.
- `SecurityHeadersMiddleware` compares the path relative to
  `root_path`, restoring `no-store` on mounted API responses.
- `zolvane.server.create_app(app)` is documented as the embedding
  entry point (GUIDE, ARCHITECTURE, SUPPORT, README). It is
  explicitly **not** part of the frozen v1 component API; whether
  to promote a public accessor (e.g. `App.asgi()`) is a separate
  maintainer decision.
- FastAPI is not a dependency and is not directly tested; its
  `app.mount()` uses the same ASGI `root_path` mechanism as the
  Starlette `Mount` the regression tests exercise
  (`tests/unit/test_subpath_mount.py`, `frontend/src/base.test.ts`).

This also covers the reverse-proxy shape where the proxy strips a
prefix and sets `root_path` (e.g. uvicorn `--root-path /ui`),
which previously had the same broken shell.
