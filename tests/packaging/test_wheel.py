"""Packaging tests: the wheel bundles the built frontend (Phase 5).

These tests are slow (they run real ``python -m build`` invocations,
including ``npm ci``) and are skipped unless
``ZOLVANE_PACKAGING_TESTS=1`` is set — the CI packaging job sets it.
The headline test installs the built wheel into a fresh venv and
serves the Phase 2 examples from it with Node *not* on PATH.
"""

import json
import os
import shutil
import socket
import subprocess
import sys
import tarfile
import zipfile
from pathlib import Path
from typing import Any

import pytest

httpx = pytest.importorskip("httpx")
websockets_sync = pytest.importorskip("websockets.sync.client")

pytestmark = pytest.mark.skipif(
    os.environ.get("ZOLVANE_PACKAGING_TESTS") != "1",
    reason="slow packaging tests; set ZOLVANE_PACKAGING_TESTS=1 to run them",
)

REPO_ROOT = Path(__file__).resolve().parents[2]
BUILD_TIMEOUT = 300


def node_free_path() -> str:
    """PATH with every directory containing a node/npm binary removed.

    Also asserts the result really has no node — the tests must never
    silently run in an environment where Node is still reachable.
    A directory is dropped when it literally contains a ``node`` or
    ``npm`` executable (checked with ``Path.exists``, so symlinked
    directories — ``/bin`` is a symlink to ``/usr/bin`` here — and
    symlinked binaries are both handled).
    """
    kept = [
        d
        for d in os.environ.get("PATH", "").split(os.pathsep)
        if d and not (Path(d) / "node").exists() and not (Path(d) / "npm").exists()
    ]
    filtered = os.pathsep.join(kept)
    assert shutil.which("node", path=filtered) is None, "node still on filtered PATH"
    assert shutil.which("npm", path=filtered) is None, "npm still on filtered PATH"
    return filtered


def run_build(args: list[str], cwd: Path, node_on_path: bool) -> subprocess.CompletedProcess[str]:
    """Run ``python -m build`` with or without Node on PATH."""
    env = dict(os.environ)
    if not node_on_path:
        env["PATH"] = node_free_path()
    return subprocess.run(
        [sys.executable, "-m", "build", *args],
        cwd=cwd,
        env=env,
        capture_output=True,
        text=True,
        timeout=BUILD_TIMEOUT,
    )


def built_wheel_path(outdir: Path) -> Path:
    wheels = sorted(outdir.glob("zolvane-*.whl"))
    assert len(wheels) == 1, f"expected exactly one wheel in {outdir}, got {wheels}"
    return wheels[0]


def wheel_frontend_files(wheel: Path) -> list[str]:
    with zipfile.ZipFile(wheel) as zf:
        return [name for name in zf.namelist() if name.startswith("zolvane/static/")]


def test_wheel_contains_frontend(tmp_path: Path) -> None:
    """The wheel ships the built frontend as ``zolvane/static/``."""
    wheel = Path(os.environ["ZOLVANE_WHEEL"]) if os.environ.get("ZOLVANE_WHEEL") else None
    if wheel is None:
        outdir = tmp_path / "wheel"
        outdir.mkdir()
        result = run_build(["--wheel", "--outdir", str(outdir)], REPO_ROOT, node_on_path=True)
        assert result.returncode == 0, result.stdout + result.stderr
        wheel = built_wheel_path(outdir)
    frontend = wheel_frontend_files(wheel)
    assert "zolvane/static/index.html" in frontend
    assert any(name.endswith(".js") for name in frontend), frontend
    assert any(name.endswith(".css") for name in frontend), frontend


def test_wheel_build_without_node_fails_loudly(tmp_path: Path) -> None:
    """A wheel build with no Node fails — never a silent frontend-less wheel."""
    outdir = tmp_path / "wheel"
    outdir.mkdir()
    result = run_build(["--wheel", "--outdir", str(outdir)], REPO_ROOT, node_on_path=False)
    assert result.returncode != 0
    assert "requires Node.js" in result.stdout + result.stderr
    assert not list(outdir.glob("*.whl"))


def test_wheel_build_with_incomplete_staged_frontend_fails(tmp_path: Path) -> None:
    """A pre-staged frontend missing its assets/ fails loudly (S1).

    The Docker path stages a built frontend at src/zolvane/static/;
    if that staging is incomplete (index.html present, assets/
    absent), the hook must refuse to build a wheel instead of
    shipping a UI whose JS/CSS 404. The build runs in a throwaway
    copy of the repo so the real checkout is untouched.
    """
    staged = tmp_path / "repo"
    shutil.copytree(
        REPO_ROOT,
        staged,
        ignore=shutil.ignore_patterns(
            "node_modules",
            "dist",
            ".venv",
            "__pycache__",
            ".git",
            "*.egg-info",
            ".pytest_cache",
            ".mypy_cache",
            ".ruff_cache",
        ),
    )
    static_dir = staged / "src" / "zolvane" / "static"
    static_dir.mkdir(parents=True)
    (static_dir / "index.html").write_text(
        "<!doctype html><html><head>"
        '<link rel="stylesheet" href="/assets/index.css">'
        "</head><body>"
        '<script src="/assets/index.js"></script>'
        "</body></html>",
        encoding="utf-8",
    )
    outdir = tmp_path / "wheel"
    outdir.mkdir()
    result = run_build(["--wheel", "--outdir", str(outdir)], staged, node_on_path=True)
    assert result.returncode != 0
    assert "assets" in result.stdout + result.stderr
    assert not list(outdir.glob("*.whl"))


def test_sdist_builds_without_node_and_contains_frontend_source(tmp_path: Path) -> None:
    """The sdist needs no Node and carries the frontend source + hook."""
    outdir = tmp_path / "sdist"
    outdir.mkdir()
    result = run_build(["--sdist", "--outdir", str(outdir)], REPO_ROOT, node_on_path=False)
    assert result.returncode == 0, result.stdout + result.stderr
    tarballs = sorted(outdir.glob("zolvane-*.tar.gz"))
    assert len(tarballs) == 1
    with tarfile.open(tarballs[0]) as tf:
        names = tf.getnames()
    for wanted in (
        "hatch_build.py",
        "frontend/package.json",
        "frontend/package-lock.json",
        "frontend/src/App.tsx",
    ):
        assert any(name.endswith(wanted) for name in names), f"{wanted} missing from sdist"
    assert not any("zolvane/static" in name for name in names)


def test_wheel_built_from_sdist_contains_frontend(tmp_path: Path) -> None:
    """A wheel built from the sdist still builds + bundles the frontend."""
    sdist_dir = tmp_path / "sdist"
    sdist_dir.mkdir()
    result = run_build(["--sdist", "--outdir", str(sdist_dir)], REPO_ROOT, node_on_path=True)
    assert result.returncode == 0, result.stdout + result.stderr
    tarball = sorted(sdist_dir.glob("zolvane-*.tar.gz"))[0]
    extracted = tmp_path / "extracted"
    extracted.mkdir()
    with tarfile.open(tarball) as tf:
        tf.extractall(extracted)
    source_dir = next(extracted.iterdir())
    wheel_dir = tmp_path / "wheel"
    wheel_dir.mkdir()
    result = run_build(["--wheel", "--outdir", str(wheel_dir)], source_dir, node_on_path=True)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "zolvane/static/index.html" in wheel_frontend_files(built_wheel_path(wheel_dir))


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def http_client() -> Any:
    return httpx.Client(trust_env=False, timeout=5.0)


def test_wheel_install_serves_app_without_node(tmp_path: Path) -> None:
    """Headline test: install the wheel, run the examples, no Node on PATH.

    The server subprocess runs with a PATH that contains only the venv's
    bin dir (verified node-free above); the served page must be the real
    frontend bundle, not the placeholder, and a WebSocket click must
    increment the counter.
    """
    outdir = tmp_path / "wheel"
    outdir.mkdir()
    result = run_build(["--wheel", "--outdir", str(outdir)], REPO_ROOT, node_on_path=True)
    assert result.returncode == 0, result.stdout + result.stderr
    wheel = built_wheel_path(outdir)

    venv_dir = tmp_path / "venv"
    subprocess.run([sys.executable, "-m", "venv", str(venv_dir)], check=True, timeout=120)
    venv_python = venv_dir / "bin" / "python"
    subprocess.run(
        [str(venv_python), "-m", "pip", "install", "-q", str(wheel)],
        check=True,
        timeout=180,
    )
    venv_bin = str(venv_dir / "bin")
    assert shutil.which("node", path=venv_bin) is None
    server_env = dict(os.environ)
    server_env["PATH"] = venv_bin

    for example, is_counter in (("counter.py", True), ("greeting.py", False)):
        port = free_port()
        proc = subprocess.Popen(
            [
                str(venv_dir / "bin" / "zolvane"),
                "run",
                str(REPO_ROOT / "examples" / example),
                "--host",
                "127.0.0.1",
                "--port",
                str(port),
            ],
            env=server_env,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
        )
        try:
            import time

            deadline = time.monotonic() + 30
            up = False
            while time.monotonic() < deadline:
                if proc.poll() is not None:
                    raise AssertionError(
                        f"server for {example} exited early:\n{proc.stdout.read()}"
                    )
                try:
                    with http_client() as http:
                        if http.get(f"http://127.0.0.1:{port}/").status_code == 200:
                            up = True
                            break
                except Exception:
                    time.sleep(0.3)
            assert up, f"server for {example} did not come up"
            with http_client() as http:
                home = http.get(f"http://127.0.0.1:{port}/")
                assert home.status_code == 200
                assert "/assets/" in home.text, "served page has no frontend bundle"
                assert "has not been built yet" not in home.text, "placeholder page served!"
                if not is_counter:
                    continue
                created = http.post(f"http://127.0.0.1:{port}/api/sessions", json={"path": "/"})
                assert created.status_code == 200
                payload = created.json()
                session_id = payload["session_id"]
                button_id = next(
                    node["id"] for node in payload["tree"]["children"] if node["type"] == "button"
                )
                with websockets_sync.connect(
                    f"ws://127.0.0.1:{port}/ws/{session_id}", proxy=None
                ) as ws:
                    ws.send(
                        json.dumps({"type": "event", "element_id": button_id, "event": "click"})
                    )
                    reply = json.loads(ws.recv())
                texts = [
                    node["props"].get("text", "")
                    for node in reply["tree"]["children"]
                    if node["type"] == "text"
                ]
                assert texts == ["Count: 1"], texts
        finally:
            proc.terminate()
            try:
                proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=10)
