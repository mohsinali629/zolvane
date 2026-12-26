"""Subpath-mount regression tests.

ARCHITECTURE.md claims a Zolvane app can be mounted inside a larger
Starlette/FastAPI application. FastAPI is not a declared dependency,
so these tests mount via Starlette ``Mount`` — the same ASGI
mechanism FastAPI's ``app.mount`` uses (prefix stripped into
``root_path``).

Before the fix the server endpoints already worked under a prefix,
but the served shell referenced root-absolute assets
(``/assets/...``), the frontend called root-absolute API/WebSocket/
SSE/upload URLs, session creation sent the full prefixed pathname
as the page path, and API responses lost ``Cache-Control:
no-store``. All of those are pinned here.
"""

import re
from pathlib import Path

import pytest
from starlette.applications import Starlette
from starlette.responses import JSONResponse
from starlette.routing import Mount, Route
from starlette.testclient import TestClient

import zolvane as ui
from zolvane.server import _mounted_index_html, create_app


def make_app(**kwargs: object) -> ui.App:
    app = ui.App(title="Mounted", **kwargs)  # type: ignore[arg-type]

    @app.page("/")
    def home(page: ui.Page) -> None:
        page.heading("Home")
        page.button("Click", key="go", on_click=lambda: None)
        page.file_upload("Pick", key="file")

    @app.page("/admin")
    def admin(page: ui.Page) -> None:
        page.heading("Admin")

    return app


@pytest.fixture()
def frontend_dist(tmp_path: Path) -> Path:
    """A minimal built frontend, so shell tests do not depend on
    whether ``frontend/dist`` happens to be built in this checkout."""
    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "assets" / "app.js").write_text("// app", encoding="utf-8")
    (dist / "assets" / "app.css").write_text("/* css */", encoding="utf-8")
    (dist / "theme-init.js").write_text("// theme", encoding="utf-8")
    (dist / "index.html").write_text(
        "<!doctype html><html><head>"
        '<script src="/theme-init.js"></script>'
        '<script type="module" src="/assets/app.js"></script>'
        '<link rel="stylesheet" href="/assets/app.css">'
        '</head><body><div id="root"></div></body></html>',
        encoding="utf-8",
    )
    return dist


def mounted_client(
    frontend_dist: Path, prefix: str = "/ui", app: ui.App | None = None
) -> TestClient:
    async def host_home(request):  # type: ignore[no-untyped-def]
        return JSONResponse({"host": True})

    parent = Starlette(
        routes=[
            Route("/", host_home),
            Mount(prefix, app=create_app(app or make_app(), frontend_dist=frontend_dist)),
        ]
    )
    return TestClient(parent)


def test_index_shell_is_prefix_aware(frontend_dist: Path) -> None:
    client = mounted_client(frontend_dist)
    response = client.get("/ui/")
    assert response.status_code == 200
    assert '<meta name="zv-base" content="/ui" />' in response.text
    refs = re.findall(r'(?:src|href)="([^"]+)"', response.text)
    assert refs, "index shell references no assets — test itself is broken"
    for ref in refs:
        assert ref.startswith("/ui/"), f"unprefixed asset ref {ref!r}"
        assert client.get(ref).status_code == 200, ref


def test_deep_link_shell_is_prefix_aware(frontend_dist: Path) -> None:
    client = mounted_client(frontend_dist)
    response = client.get("/ui/admin")
    assert response.status_code == 200
    assert 'content="/ui"' in response.text


def test_session_tree_websocket_and_upload_under_prefix(
    frontend_dist: Path,
) -> None:
    client = mounted_client(frontend_dist)
    created = client.post("/ui/api/sessions", json={"path": "/", "protocol": 3})
    assert created.status_code == 200
    # API responses keep no-store under a mount (root_path-aware).
    assert created.headers["cache-control"] == "no-store"
    session_id = created.json()["session_id"]

    tree = client.get(f"/ui/api/sessions/{session_id}/tree")
    assert tree.status_code == 200
    assert tree.headers["cache-control"] == "no-store"

    with client.websocket_connect(f"/ui/ws/{session_id}") as websocket:
        websocket.send_json({"type": "event", "element_id": "key-go", "event": "click"})
        reply = websocket.receive_json()
        assert reply["type"] in {"tree", "patch"}

    upload = client.post(
        f"/ui/api/sessions/{session_id}/upload?element_id=key-file",
        files={"file": ("hello.txt", b"hello", "text/plain")},
        data={"element_id": "key-file"},
    )
    assert upload.status_code == 200


def test_sse_under_prefix(frontend_dist: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    # Separate short-idle app so the stream ends by itself: closing a
    # TestClient stream whose generator is blocked on the keep-alive
    # wait hangs on Python 3.10 (anyio portal cancellation), which
    # once stalled CI for the full 30-minute session idle timeout.
    import zolvane.server as server

    monkeypatch.setattr(server, "_SSE_KEEPALIVE_SECONDS", 0.05)
    client = mounted_client(frontend_dist, app=make_app(session_idle_timeout=0.2))
    created = client.post("/ui/api/sessions", json={"path": "/", "protocol": 3})
    session_id = created.json()["session_id"]
    with client.stream("GET", f"/ui/api/sessions/{session_id}/events") as events:
        assert events.status_code == 200
        assert events.headers["content-type"].startswith("text/event-stream")
        body = "".join(events.iter_text())  # ends when session expires
    assert "keep-alive" in body or body == ""


def test_health_under_prefix_and_host_app_untouched(frontend_dist: Path) -> None:
    client = mounted_client(frontend_dist)
    assert client.get("/").json() == {"host": True}
    assert client.get("/ui/health").json() == {"status": "ok"}
    # The mount does not leak routes onto the host root.
    assert client.post("/api/sessions", json={"path": "/"}).status_code == 404


def test_nested_mount_prefix(frontend_dist: Path) -> None:
    client = mounted_client(frontend_dist, "/apps/zolvane")
    response = client.get("/apps/zolvane/")
    assert response.status_code == 200
    assert 'content="/apps/zolvane"' in response.text
    created = client.post("/apps/zolvane/api/sessions", json={"path": "/admin", "protocol": 3})
    assert created.status_code == 200
    assert created.headers["cache-control"] == "no-store"


def test_unmounted_serving_unchanged(frontend_dist: Path) -> None:
    client = TestClient(create_app(make_app(), frontend_dist=frontend_dist))
    response = client.get("/")
    assert response.status_code == 200
    assert "zv-base" not in response.text
    refs = re.findall(r'(?:src|href)="([^"]+)"', response.text)
    assert refs and all(ref.startswith("/") and not ref.startswith("/ui") for ref in refs)
    created = client.post("/api/sessions", json={"path": "/", "protocol": 3})
    assert created.status_code == 200
    assert created.headers["cache-control"] == "no-store"


def test_mounted_index_html_escapes_root_path() -> None:
    html = '<html><head><script src="/assets/app.js"></script></head></html>'
    rewritten = _mounted_index_html(html, '/ui"><script>alert(1)</script>')
    assert "<script>alert(1)</script>" not in rewritten
    assert "&quot;" in rewritten
    assert _mounted_index_html(html, "") == html
    assert _mounted_index_html(html, "/") == html


def test_log_redaction_still_covers_prefixed_paths() -> None:
    from zolvane._log_redaction import redact_session_ids

    line = 'POST /ui/api/sessions/SECRETID123/tree 200 "GET /ui/ws/SECRETID123"'
    redacted = redact_session_ids(line)
    assert "SECRETID123" not in redacted
    assert "/ui/api/sessions/<redacted>/tree" in redacted


def test_hostile_root_path_does_not_rewrite_shell() -> None:
    from zolvane.server import _mounted_index_html

    html = '<head></head><script src="/assets/app.js"></script>'
    for hostile in ("//evil.example", "https://evil.example", "/\\evil"):
        assert _mounted_index_html(html, hostile) == html
    assert "/ui/assets/app.js" in _mounted_index_html(html, "/ui")
