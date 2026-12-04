"""Integration test: GET /health (Phase 5 liveness endpoint)."""

from starlette.testclient import TestClient

import zolvane as ui
from zolvane.server import create_app


def test_health_returns_ok() -> None:
    app = ui.App(title="Health")

    @app.page("/")
    def page(page: ui.Page) -> None:
        page.heading("Hi")

    with TestClient(create_app(app)) as client:
        response = client.get("/health")
        assert response.status_code == 200
        assert response.json() == {"status": "ok"}
