"""Desktop counter example — the counter app in a native window.

Install the desktop extra, then run this file directly:

    pip install 'zolvane[desktop]'
    python examples/desktop_counter.py

or point the CLI at any app file (this one included):

    zolvane desktop examples/desktop_counter.py

The app is served on 127.0.0.1 at an ephemeral port behind a
per-launch secret gate and shown in a pywebview window (WebView2 on
Windows, WKWebView on macOS, GTK/WebKit or Qt on Linux). Closing
the window stops the server. The same file still works in a
browser with ``zolvane run examples/desktop_counter.py`` — desktop
mode changes the shell, not the app.
"""

import zolvane as ui

app = ui.App(title="Desktop Counter")


@app.page("/")
def counter(page: ui.Page) -> None:
    page.heading("Desktop Counter")
    page.text(f"Count: {page.state.get('count', 0)}")

    def increment() -> None:
        page.state["count"] = page.state.get("count", 0) + 1

    page.button("Increment", on_click=increment)


if __name__ == "__main__":
    app.run_desktop(width=520, height=420)
