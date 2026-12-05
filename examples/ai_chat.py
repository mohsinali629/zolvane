"""AI chat example — a chat-style app with a streaming reply.

Run it with:

    zolvane run examples/ai_chat.py

then open http://127.0.0.1:8000, type a message, press Enter (or click
into another element) to commit it, then click "Send". The "assistant"
is a plain Python generator yielding a canned reply word by word; the
server streams it over SSE into the live-reply region, and the finished
exchange joins the transcript. Everything is local and fake: no
network, no API keys, no model.

Implementation note: each exchange streams into its own stream key
(``reply-0``, ``reply-1``, ...). Stream buffers accumulate per key for
the life of a session and there is no buffer-reset API yet, so a fresh
key per exchange is how this example keeps the live region showing
only the current reply; finished replies live in the transcript.
Sending with an empty prompt shows a toast instead of streaming, so
the warning never lands in a stream buffer.
"""

import re
import time
from collections.abc import Iterator

import zolvane as ui

app = ui.App(title="AI Chat (demo)")

_WORD = re.compile(r"[a-z0-9]+")


def _words(text: str) -> set[str]:
    """The whole words of ``text``, lowercased (split on non-word runs)."""
    return set(_WORD.findall(text.lower()))


def canned_reply(prompt: str) -> str:
    """A deterministic, clearly fake reply — pattern-matched, not AI.

    Keywords match as whole words: the prompt is tokenised first, so
    "Which planet…?" does not trip the "hi" greeting — and neither do
    "think" (no "hi" word) or "they" (no "hey" word).
    """
    words = _words(prompt)
    if words & {"hello", "hi", "hey"}:
        return (
            "Hello! I am a canned demo reply, generated locally by a "
            "Python generator. Ask me about streaming, pricing or Zolvane."
        )
    if words & {"stream", "streams", "streaming", "streamed"}:
        return (
            "Streaming works like this: a generator button handler yields "
            "string chunks, the server appends each chunk to a server-side "
            "buffer and publishes it over SSE, and the page updates live "
            "while the event loop stays free."
        )
    if words & {"price", "prices", "pricing", "cost", "costs"}:
        return (
            "This demo has no pricing — it is a few dozen lines of Python "
            "and a canned answer. A real assistant would need a model, a "
            "network and an API key; this example deliberately has none."
        )
    return (
        f"You wrote: {prompt!r}. Here is a canned answer: Zolvane streams "
        "this reply word by word from a Python generator, so a chat UI "
        "needs no JavaScript and no model connection to feel alive."
    )


@app.page("/")
def chat(page: ui.Page) -> None:
    page.heading("AI chat — demo assistant")
    page.text(
        "A chat pattern with a streaming reply. The assistant is fake: "
        "canned local replies, no network, no API keys."
    )

    history: list[tuple[str, str]] = page.state.setdefault("history", [])
    exchange = len(history) // 2
    stream_key = f"reply-{exchange}"

    if history:
        with page.card(title="Conversation"):
            for role, text in history:
                page.text(f"{role}: {text}")

    prompt = page.text_input(
        "Your message",
        value="",
        placeholder="Ask about streaming…",
        key="prompt",
    )

    def send() -> Iterator[str]:
        question = prompt.strip()
        answer = canned_reply(question)
        # The generator runs when the server starts the stream; the
        # finished exchange joins the transcript before the server's
        # completion re-render, so the transcript is complete in the
        # tree the client fetches on `refresh`.
        for word in answer.split():
            yield word + " "
            time.sleep(0.05)
        history.append(("You", question))
        history.append(("Assistant", answer))

    def warn_empty() -> None:
        page.toast("Type a message above first, then click Send.", variant="error")

    with page.card(title="Live reply"):
        page.stream_output(stream_key)
    # The Send handler is chosen at render time from the committed
    # prompt: with a message it is the streaming generator; with an
    # empty prompt it is a plain handler that shows a toast — so an
    # empty send never starts a stream or leaves a stale warning in
    # the reply buffer.
    if prompt.strip():
        page.button("Send", on_click=send, stream_into=stream_key, key="send")
    else:
        page.button("Send", on_click=warn_empty, key="send")
