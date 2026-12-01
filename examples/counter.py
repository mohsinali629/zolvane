"""Counter example — the Zolvane Phase 2 vertical slice.

Run it with:

    zolvane run examples/counter.py

then open http://127.0.0.1:8000 in a browser. Each browser session gets its
own independent counter.
"""

import zolvane as ui

app = ui.App(title="Counter")


@app.page("/")
def counter(page: ui.Page) -> None:
    count = page.state.get("count", 0)
    page.heading("Counter")
    page.text(f"Count: {count}")

    def increment() -> None:
        # Read and write page.state inside the handler, so the handler
        # always works on the session's current value — not on the value
        # the builder happened to see when this render ran.
        page.state["count"] = page.state.get("count", 0) + 1

    page.button("Increment", on_click=increment)
