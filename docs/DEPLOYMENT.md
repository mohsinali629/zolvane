# Deploying Zolvane

This guide covers running a Zolvane app in production. The deployment
model is deliberately small: **one Python process, one worker**. Read
the limitation first — it shapes every option below.

## The single-worker limitation (read first)

Sessions — all user state, inputs, stream buffers and uploads — live in
the memory of the process that serves them. There is no shared store
yet, so:

- **Run exactly one worker process** (`--workers 1`, the default).
  `zolvane run --workers 2` is refused with an error: a second worker
  would silently own a different half of your users' sessions.
- **Do not load-balance across replicas** unless you accept that a
  user pinned to a different replica loses their session (sticky
  sessions would paper over it, but a replica restart still loses
  state). Multi-worker / multi-replica support needs a pluggable
  session store, which is the planned unlock — not built yet.
- **Sessions are not persisted across restarts.** A restart or
  redeploy ends every open session; users reload and start a fresh one.
- **Session creation is unauthenticated, but capped.** Anyone who
  can reach the server can create sessions; server-enforced caps
  bound the damage (live-session cap, per-client session limit,
  upload and stream quotas — see the `App(...)` options in
  [API.md](API.md)). There is still no built-in user authentication:
  put your own auth and rate limiting in front of Zolvane in
  production (see "In front of the server" below).

## Option A — run it directly

The simplest deployment: install the package and run the CLI.
Zolvane is in beta on TestPyPI (plain `pip install zolvane` arrives
with the PyPI release):

```bash
pip install --index-url https://test.pypi.org/simple/ --extra-index-url https://pypi.org/simple/ zolvane
zolvane run app.py --host 0.0.0.0 --port 8000
```

No Node is needed at runtime — the frontend is bundled inside the
wheel. Flags and environment:

| Setting | Flag | Environment variable | Default |
| ------- | ---- | -------------------- | ------- |
| Bind host | `--host` | `ZOLVANE_HOST` | `127.0.0.1` |
| Bind port | `--port` | `ZOLVANE_PORT` | `8000` |
| Dev reload | `--reload` | — | off |
| Open browser | `--open` | — | off |
| Trust proxy headers | `--proxy-headers` | — | off |

`zolvane run` binds to localhost by default — a safe default for
development. For production behind a proxy, bind `0.0.0.0` and let the
proxy terminate TLS (see Option B). `--reload` is for development only:
it restarts the server whenever the app file changes.

`zolvane --version` prints the installed version.

### systemd service

```ini
[Unit]
Description=My Zolvane app
After=network.target

[Service]
Type=simple
User=zolvane
WorkingDirectory=/srv/myapp
ExecStart=/srv/myapp/.venv/bin/zolvane run app.py --host 127.0.0.1 --port 8000
Restart=on-failure
RestartSec=5
# Keep the process's environment minimal; ZOLVANE_HOST/ZOLVANE_PORT
# can be set here instead of flags:
# Environment=ZOLVANE_PORT=8000

[Install]
WantedBy=multi-user.target
```

## Option B — behind nginx (reverse proxy)

Run `zolvane run` on localhost and let nginx terminate TLS and serve
as the public front door. The proxy must pass through two things
correctly:

1. **WebSocket upgrades** (`/ws/...`) — the event channel.
2. **SSE without buffering** (`/api/sessions/.../events`) — nginx's
   default response buffering would hold stream events until the
   buffer fills. `proxy_buffering off` (and a long
   `proxy_read_timeout`, since the server sends an SSE keep-alive only
   every ~15 s) is required.

```nginx
# /etc/nginx/sites-available/myapp
server {
    listen 443 ssl;
    server_name myapp.example.com;

    ssl_certificate     /etc/ssl/certs/myapp.example.com.crt;
    ssl_certificate_key /etc/ssl/private/myapp.example.com.key;

    location / {
        proxy_pass http://127.0.0.1:8000;
        proxy_http_version 1.1;

        # WebSocket upgrade (the /ws/... event channel).
        proxy_set_header Upgrade $http_upgrade;
        proxy_set_header Connection "upgrade";

        # Ordinary proxy headers.
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;

        # SSE must not be buffered, and the connection is long-lived:
        # the server sends an SSE keep-alive only every ~15 s.
        proxy_buffering off;
        proxy_read_timeout 3600s;
    }
}
```

Run the app with `--proxy-headers` so uvicorn trusts the
`X-Forwarded-*` headers nginx sets (only ever enable this behind a
proxy you control — a client that can reach the app directly could
spoof its address otherwise):

```bash
zolvane run app.py --host 127.0.0.1 --port 8000 --proxy-headers
```

## Health check

`GET /health` returns `{"status": "ok"}` with HTTP 200. Use it for
reverse-proxy health checks, systemd `ExecStartPost` smoke tests and
Docker `HEALTHCHECK`s. It answers even when the frontend was never
built — it is a liveness check ("the process is up and answering"),
not a readiness check, and it says nothing about session health.

```bash
curl -f http://127.0.0.1:8000/health
```

## In front of the server

The server enforces resource caps (live sessions, per-client
session limit, upload bytes, stream size/concurrency), but
authentication and network rate limiting remain deployer
responsibilities. Production deployments should put their own
controls in front of Zolvane:

- **Authentication** at the proxy (or in front of the proxy) if the
  app is not meant to be public — there is no built-in user auth,
  and a session id is a bearer credential: whoever holds it owns
  the session.
- **Rate limiting** on `POST /api/sessions` at the proxy, to bound
  session creation from any single source.
- **TLS** terminated at the proxy (Option B); `zolvane run` itself
  serves plain HTTP.

## Option C — Docker

A multi-stage `Dockerfile` and a `docker-compose.yml` are included at
the repo root. The Node stage builds the frontend; the Python stage
installs the package with the built frontend staged at
`src/zolvane/static/`, so the image needs no Node at runtime.

```bash
docker build -t zolvane-app .
docker run --rm -p 8000:8000 zolvane-app
# or: docker compose up --build
```

The image runs `examples/counter.py` by default. To run your own app,
mount it and override the command (see the comments in
`docker-compose.yml`).

> **Docker verification:** the Dockerfile is verified by the CI
> `docker` job — GitHub Actions builds the image and checks the
> running container's `/health` (first green run 2026-12-09). The
> compose file has not itself been run (no Docker is available in
> the development environment), so treat compose as a reviewed
> example and the Dockerfile as CI-proven.
