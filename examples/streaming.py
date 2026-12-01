"""Streaming example — a generator handler streaming into the page.

Run it with:

    zolvane run examples/streaming.py

then open http://127.0.0.1:8000 and click "Generate". The fake "AI"
answer is produced by a plain Python generator function; the server
runs it in a background thread and streams each chunk over SSE into
the ``stream_output`` region, word by word. The full text is kept in
the session's stream buffer, so it is still there after a reconnect.
Clicking Generate again appends another answer to the buffer.
"""

import time
from collections.abc import Iterator

import zolvane as ui

app = ui.App(title="Streaming")

ANSWER = (
    "Zolvane streams tokens from a Python generator straight into the "
    "page, one word at a time, while the event loop stays free."
)


def generate() -> Iterator[str]:
    """Yield the fake answer word by word, pausing between words."""
    for word in ANSWER.split():
        yield word + " "
        time.sleep(0.05)


@app.page("/")
def main(page: ui.Page) -> None:
    page.heading("Streaming")
    page.text("Click Generate and watch the answer stream in, word by word.")
    page.stream_output("answer")
    page.button("Generate", on_click=generate, stream_into="answer")
