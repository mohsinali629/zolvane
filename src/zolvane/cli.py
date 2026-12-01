"""Command-line interface for Zolvane.

Phase 1 stub: the real CLI (``zolvane run app.py`` etc.) arrives in Phase 2.
"""

from __future__ import annotations

import sys


def main(argv: list[str] | None = None) -> int:
    """Entry point for the ``zolvane`` console script."""
    args = sys.argv[1:] if argv is None else argv
    print(
        "zolvane: the CLI is not yet implemented — it arrives in Phase 2 "
        "(vertical slice). You passed: " + (" ".join(args) if args else "(no arguments)")
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
