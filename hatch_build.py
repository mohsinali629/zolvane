"""Hatchling custom build hook: bundle the pre-built React frontend into the wheel.

Zolvane's product promise is that app authors never need Node: the React
frontend is compiled once, at *framework* build time, and shipped inside
the Python wheel as ``zolvane/static/`` (which
:func:`zolvane.server._discover_frontend_dist` checks first). This hook
makes that promise real for every wheel build:

* If ``src/zolvane/static/index.html`` already exists — e.g. staged by
  the multi-stage Dockerfile, which builds the frontend in a Node stage
  and copies it into the Python stage — the hook force-includes that
  directory and runs no build. The staged directory is *validated*
  before inclusion (see :meth:`CustomHook._validate_frontend_dir`):
  a stale or incomplete pre-staged build fails the wheel build loudly
  instead of shipping a broken UI.
* Otherwise it runs ``npm ci && npm run build`` in ``frontend/`` and
  force-includes ``frontend/dist`` as ``zolvane/static`` in the wheel.
  The freshly built output is validated the same way.
* **The build fails loudly — it never silently ships a frontend-less
  wheel.** If Node/npm are missing and no pre-built frontend is staged,
  the hook raises a clear error. Likewise a failed ``npm ci`` / ``npm
  run build`` fails the wheel build. (Building an *sdist* does not run
  this hook and never needs Node: the sdist carries the frontend
  source + lockfile, and the wheel built from the sdist runs the hook
  then.)

The hook is scoped to the wheel target only (see ``pyproject.toml``,
``[tool.hatch.build.targets.wheel.hooks.custom]``). Editable installs
(``pip install -e .``) also build a wheel, so they build the frontend
too — which is what makes an editable install serve the real UI.

Implementation note: the hook adds the frontend via
``build_data["force_include"]`` (the documented hatchling mechanism for
a build hook to add files). Simply copying the built files into
``src/zolvane/static/`` during ``initialize`` does *not* work —
hatchling has already enumerated the package files by then, and the
copy would be silently left out of the wheel.
"""

from __future__ import annotations

import re
import shutil
import subprocess
from pathlib import Path
from urllib.parse import unquote, urlparse

from hatchling.builders.hooks.plugin.interface import BuildHookInterface


class CustomHook(BuildHookInterface):
    """Build (or reuse) the frontend and force-include it in the wheel."""

    PLUGIN_NAME = "custom"

    def initialize(self, version: str, build_data: dict) -> None:
        root = Path(self.root)
        static_dir = root / "src" / "zolvane" / "static"

        if (static_dir / "index.html").is_file():
            source_dir = static_dir
            self._validate_frontend_dir(source_dir, staged=True)
            print(
                "zolvane: reusing pre-built frontend at src/zolvane/static "
                "(skipping npm build)"
            )
        else:
            node = shutil.which("node")
            npm = shutil.which("npm")
            if node is None or npm is None:
                raise RuntimeError(
                    "Zolvane wheel build requires Node.js (>= 20) and npm: "
                    "the React frontend must be built at framework build "
                    "time and bundled into the wheel. Install Node.js, or "
                    "place a pre-built frontend at "
                    "src/zolvane/static/index.html (e.g. staged by the "
                    "multi-stage Dockerfile). Building an sdist does not "
                    "require Node."
                )
            frontend_dir = root / "frontend"
            self._run([npm, "ci"], frontend_dir, "npm ci")
            self._run([npm, "run", "build"], frontend_dir, "npm run build")
            dist_dir = frontend_dir / "dist"
            if not (dist_dir / "index.html").is_file():
                raise RuntimeError(
                    "frontend build finished but frontend/dist/index.html "
                    "is missing — refusing to build a frontend-less wheel"
                )
            self._validate_frontend_dir(dist_dir, staged=False)
            source_dir = dist_dir
            print(f"zolvane: bundling frontend from {dist_dir} into the wheel")

        build_data.setdefault("force_include", {})[str(source_dir)] = "zolvane/static"

    @staticmethod
    def _validate_frontend_dir(source_dir: Path, *, staged: bool) -> None:
        """Verify a built frontend directory is complete before inclusion.

        A wheel that ships a broken frontend is worse than no wheel:
        the app would serve an ``index.html`` whose JS/CSS 404. So,
        whether the directory was pre-staged (Docker path) or freshly
        built, check that ``index.html`` exists, that ``assets/``
        exists, and that every local ``src``/``href`` referenced by
        ``index.html`` resolves to a file inside the directory.
        External references (absolute URLs, ``data:`` URIs, anchors)
        are not the bundle's responsibility and are skipped. Any
        failure raises a loud ``RuntimeError`` naming the missing
        piece — no wheel is produced.
        """
        origin = (
            "pre-staged frontend at src/zolvane/static"
            if staged
            else f"freshly built frontend at {source_dir}"
        )
        index = source_dir / "index.html"
        if not index.is_file():
            raise RuntimeError(
                f"Zolvane wheel build: {origin} is incomplete — "
                "index.html is missing — refusing to build a "
                "frontend-less wheel"
            )
        if not (source_dir / "assets").is_dir():
            raise RuntimeError(
                f"Zolvane wheel build: {origin} is incomplete — "
                "index.html exists but the assets/ directory is "
                "missing (its bundled JS/CSS are absent) — refusing "
                "to build a wheel with a broken frontend"
            )
        html = index.read_text(encoding="utf-8")
        refs = re.findall(r'(?:src|href)\s*=\s*["\']([^"\']+)["\']', html)
        root = source_dir.resolve()
        missing: list[str] = []
        for ref in refs:
            if not ref or ref.startswith(("#", "data:", "javascript:")):
                continue
            parsed = urlparse(ref)
            if parsed.scheme or parsed.netloc:
                continue  # external URL — not part of the bundle
            path = unquote(parsed.path)
            if not path:
                continue
            target = (root / path.lstrip("/")).resolve()
            try:
                target.relative_to(root)
            except ValueError:
                # Reference escapes the staged directory.
                missing.append(ref)
                continue
            if not target.is_file():
                missing.append(ref)
        if missing:
            joined = ", ".join(sorted(set(missing)))
            raise RuntimeError(
                f"Zolvane wheel build: {origin} is incomplete — "
                f"index.html references files that are missing from "
                f"the staged directory: {joined} — refusing to build "
                "a wheel with a broken frontend"
            )

    @staticmethod
    def _run(command: list[str], cwd: Path, label: str) -> None:
        result = subprocess.run(command, cwd=cwd, capture_output=True, text=True)
        if result.returncode != 0:
            tail = "\n".join(
                line
                for line in (result.stdout + "\n" + result.stderr).splitlines()
                if line.strip()
            )[-2000:]
            raise RuntimeError(
                f"Zolvane frontend build failed at `{label}` "
                f"(exit code {result.returncode}):\n{tail}"
            )
