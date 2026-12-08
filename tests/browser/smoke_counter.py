"""Real-browser smoke test: the packaged Counter example in Chromium.

This is a plain script, NOT a pytest module — deliberately. The file
is not named ``test_*.py``, so the default suite never collects it:
the development environment has no browser, and the unit/integration
suite must not depend on one. It is run by the CI ``browser`` job
(.github/workflows/ci.yml) against a server started from the
*installed wheel*, so it also re-proves that the wheel's bundled
frontend works in a real browser.

Usage:
    python tests/browser/smoke_counter.py [base_url]

``base_url`` defaults to ``$ZOLVANE_SMOKE_BASE_URL`` or
``http://127.0.0.1:8931``. Requires the ``playwright`` package and an
installed Chromium (``python -m playwright install chromium``).

Assertions use Playwright's polling ``expect`` API (with timeouts)
rather than fixed sleeps: the heading must render, the button must
be enabled (the shell enables interaction once the session and
WebSocket are live), and after the click the re-rendered tree must
show the incremented count.
"""

import os
import sys

from playwright.sync_api import expect, sync_playwright

DEFAULT_BASE_URL = "http://127.0.0.1:8931"
TIMEOUT_MS = 15_000


def main() -> int:
    base_url = (
        sys.argv[1]
        if len(sys.argv) > 1
        else os.environ.get("ZOLVANE_SMOKE_BASE_URL", DEFAULT_BASE_URL)
    )
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        try:
            page = browser.new_page()
            page.goto(base_url + "/")
            expect(page.get_by_role("heading", name="Counter")).to_be_visible(timeout=TIMEOUT_MS)
            expect(page.get_by_text("Count: 0")).to_be_visible(timeout=TIMEOUT_MS)
            button = page.get_by_role("button", name="Increment")
            expect(button).to_be_enabled(timeout=TIMEOUT_MS)
            button.click()
            expect(page.get_by_text("Count: 1")).to_be_visible(timeout=TIMEOUT_MS)
        finally:
            browser.close()
    print(
        f"PASS: browser smoke at {base_url} — Counter rendered, "
        "Increment clicked over the live session, 'Count: 1' shown"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
