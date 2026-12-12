"""Real-server CLI tests (Phase 5): port-in-use refusal, --reload smoke.

These spawn the real ``zolvane run`` entry point in subprocesses; they
are not browser tests (no browser is available in this environment).
"""

import socket
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

import pytest

httpx = pytest.importorskip("httpx2")

REPO_ROOT = Path(__file__).resolve().parents[2]
COUNTER_EXAMPLE = REPO_ROOT / "examples" / "counter.py"


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def http_client() -> Any:
    return httpx.Client(trust_env=False, timeout=5.0)


def wait_for_server(base_url: str, proc: subprocess.Popen[str], timeout: float = 30.0) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if proc.poll() is not None:
            output = proc.stdout.read() if proc.stdout else ""
            raise AssertionError(f"server exited early with code {proc.returncode}:\n{output}")
        try:
            with http_client() as http:
                if http.get(base_url + "/").status_code == 200:
                    return
        except Exception:
            pass
        time.sleep(0.2)
    raise AssertionError("server did not come up in time")


def start_server(*extra_args: str, port: int) -> subprocess.Popen[str]:
    return subprocess.Popen(
        [
            sys.executable,
            "-m",
            "zolvane.cli",
            "run",
            str(COUNTER_EXAMPLE),
            "--host",
            "127.0.0.1",
            "--port",
            str(port),
            *extra_args,
        ],
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )


def test_port_already_in_use_exits_one() -> None:
    """A second server on the same port refuses with a clear message."""
    port = free_port()
    first = start_server(port=port)
    try:
        wait_for_server(f"http://127.0.0.1:{port}", first)
        second = subprocess.run(
            [
                sys.executable,
                "-m",
                "zolvane.cli",
                "run",
                str(COUNTER_EXAMPLE),
                "--host",
                "127.0.0.1",
                "--port",
                str(port),
            ],
            capture_output=True,
            text=True,
            timeout=30,
        )
        assert second.returncode == 1
        assert "already in use" in second.stdout + second.stderr
    finally:
        first.terminate()
        first.wait(timeout=10)


def test_reload_serves_and_reloads(tmp_path: Path) -> None:
    """--reload starts, serves, and picks up an edit to the app file."""
    app_file = tmp_path / "reload_app.py"
    app_file.write_text(
        "import zolvane as ui\n\n"
        "app = ui.App(title='Reload')\n\n\n"
        "@app.page('/')\n"
        "def page(pg: ui.Page) -> None:\n"
        "    pg.heading('Version one')\n",
        encoding="utf-8",
    )
    port = free_port()
    base_url = f"http://127.0.0.1:{port}"
    proc = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "zolvane.cli",
            "run",
            str(app_file),
            "--host",
            "127.0.0.1",
            "--port",
            str(port),
            "--reload",
        ],
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )
    try:
        wait_for_server(base_url, proc)
        with http_client() as http:
            created = http.post(base_url + "/api/sessions", json={"path": "/"})
            assert created.status_code == 200
            assert created.json()["tree"]["children"][0]["props"]["text"] == "Version one"
            # Give the file watcher time to take its baseline snapshot:
            # an edit that lands before the snapshot is (correctly, for
            # any watcher) the baseline, not a change, and is never
            # picked up. Real users edit seconds after starting; the
            # test edits ~immediately, so settle first.
            time.sleep(2)
            # Edit the app file; the reloader should pick it up.
            app_file.write_text(
                "import zolvane as ui\n\n"
                "app = ui.App(title='Reload')\n\n\n"
                "@app.page('/')\n"
                "def page(pg: ui.Page) -> None:\n"
                "    pg.heading('Version two')\n",
                encoding="utf-8",
            )
            deadline = time.monotonic() + 30
            seen_two = False
            retried = False
            while time.monotonic() < deadline:
                try:
                    created = http.post(base_url + "/api/sessions", json={"path": "/"})
                    if (
                        created.status_code == 200
                        and created.json()["tree"]["children"][0]["props"]["text"] == "Version two"
                    ):
                        seen_two = True
                        break
                except Exception:
                    pass
                if not retried and time.monotonic() > deadline - 15:
                    # Belt and braces: if the first edit was missed,
                    # re-write the file (mtime bump) once.
                    app_file.write_text(
                        "import zolvane as ui\n\n"
                        "app = ui.App(title='Reload')\n\n\n"
                        "@app.page('/')\n"
                        "def page(pg: ui.Page) -> None:\n"
                        "    pg.heading('Version two')\n",
                        encoding="utf-8",
                    )
                    retried = True
                time.sleep(0.5)
            assert seen_two, "reload did not pick up the edited app file"
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=10)
