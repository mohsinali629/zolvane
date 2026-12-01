"""Greeting example — text input + button + state, end to end.

Run it with:

    zolvane run examples/greeting.py

then open http://127.0.0.1:8000, type a name, press Enter (or click into
another element) so the change event reaches the server, then click
"Say hello".
"""

import zolvane as ui

app = ui.App(title="Greeting")


@app.page("/")
def greeting(page: ui.Page) -> None:
    page.heading("Greeting")
    name = page.text_input("Your name", value="")

    def say_hello() -> None:
        cleaned = name.strip()
        page.state["greeting"] = f"Hello, {cleaned}!" if cleaned else "Hello, stranger!"

    page.button("Say hello", on_click=say_hello)

    message = page.state.get("greeting")
    if message:
        page.text(str(message))
