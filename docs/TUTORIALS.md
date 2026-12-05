# Zolvane Tutorials

_Last updated: 2026-12-05 (Phase 7). Every step of both tutorials is
a complete, runnable app — save any step as a file and run it with
`zolvane run <file>`. The documentation tests compile every step's
code and execute, at module level, the steps that construct an app;
builders and handlers are not invoked by the tests, so the guarantee
is structural, not semantic (ADR 0010) — the code is real and written
against the current API, and the bundled examples, which the suite
does render, build on the same patterns._

Two walkthroughs:

1. **An interactive dashboard** — metrics, a dataframe and charts
   over a small data table, then sidebar filters that drive all of
   it.
2. **A streaming chat app** — a generator handler streaming a reply
   word by word, a prompt input, and a conversation transcript.

Prerequisite for both: Zolvane installed (see
[GUIDE.md](GUIDE.md), *Installation*).

---

## Tutorial 1 — An interactive dashboard

The data: a small shop's monthly sales, by category. We will show
headline numbers, the detail table and two charts, then add filters.

### Step 1 — A page with numbers

An app is an `App` plus a builder. The builder computes the headline
numbers from the data on every render — cheap arithmetic, so there
is nothing to cache:

```python
import zolvane as ui

app = ui.App(title="Shop Dashboard")

MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun"]
SALES = {
    "Books": [4200, 4600, 4400, 5100, 5400, 5800],
    "Games": [3100, 2900, 3600, 3400, 3900, 4200],
    "Music": [1800, 2000, 1900, 2200, 2100, 2400],
}
ROWS = [
    {"Month": month, "Category": category, "Revenue": revenue}
    for category, monthly in SALES.items()
    for month, revenue in zip(MONTHS, monthly, strict=True)
]


@app.page("/")
def dashboard(page: ui.Page) -> None:
    total = sum(int(str(row["Revenue"])) for row in ROWS)
    best = max(ROWS, key=lambda row: int(str(row["Revenue"])))

    page.heading("Shop dashboard")
    with page.grid(columns=2):
        with page.card(title="Revenue"):  # noqa: SIM117
            page.metric("Total revenue", f"${total:,}")
        with page.card(title="Best month"):  # noqa: SIM117
            page.metric("Best single month", f"${int(str(best['Revenue'])):,}")
            page.text(f"{best['Category']} in {best['Month']}")
```

Run it and you get two metric cards. Notice the pattern: the builder
*computes from data* and *describes UI*; it never stores the numbers
anywhere.

### Step 2 — Add the detail table

`page.dataframe` renders rows with server-side sorting and
pagination. It takes the same row shape as `page.table` — a list of
dicts:

```python
import zolvane as ui

app = ui.App(title="Shop Dashboard")

MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun"]
SALES = {
    "Books": [4200, 4600, 4400, 5100, 5400, 5800],
    "Games": [3100, 2900, 3600, 3400, 3900, 4200],
    "Music": [1800, 2000, 1900, 2200, 2100, 2400],
}
ROWS = [
    {"Month": month, "Category": category, "Revenue": revenue}
    for category, monthly in SALES.items()
    for month, revenue in zip(MONTHS, monthly, strict=True)
]


@app.page("/")
def dashboard(page: ui.Page) -> None:
    total = sum(int(str(row["Revenue"])) for row in ROWS)
    best = max(ROWS, key=lambda row: int(str(row["Revenue"])))

    page.heading("Shop dashboard")
    with page.grid(columns=2):
        with page.card(title="Revenue"):  # noqa: SIM117
            page.metric("Total revenue", f"${total:,}")
        with page.card(title="Best month"):  # noqa: SIM117
            page.metric("Best single month", f"${int(str(best['Revenue'])):,}")
            page.text(f"{best['Category']} in {best['Month']}")

    page.heading("Detail", level=2)
    page.text("Click a column header to sort; the footer pages through the rows.")
    page.dataframe(ROWS, page_size=6, key="sales")
```

Click a header: sorting happens on the server, and the sort/page
state belongs to this session and this dataframe (that is what
`key="sales"` pins — see *Element identity* in the guide).

### Step 3 — Add charts

`page.chart` takes a kind (`"bar"` or `"line"`) and a list of
`{"label": str, "value": number}` points. We aggregate the rows by
month for the bar chart and by category for the line chart:

```python
import zolvane as ui

app = ui.App(title="Shop Dashboard")

MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun"]
SALES = {
    "Books": [4200, 4600, 4400, 5100, 5400, 5800],
    "Games": [3100, 2900, 3600, 3400, 3900, 4200],
    "Music": [1800, 2000, 1900, 2200, 2100, 2400],
}
ROWS = [
    {"Month": month, "Category": category, "Revenue": revenue}
    for category, monthly in SALES.items()
    for month, revenue in zip(MONTHS, monthly, strict=True)
]


@app.page("/")
def dashboard(page: ui.Page) -> None:
    total = sum(int(str(row["Revenue"])) for row in ROWS)
    best = max(ROWS, key=lambda row: int(str(row["Revenue"])))

    page.heading("Shop dashboard")
    with page.grid(columns=2):
        with page.card(title="Revenue"):  # noqa: SIM117
            page.metric("Total revenue", f"${total:,}")
        with page.card(title="Best month"):  # noqa: SIM117
            page.metric("Best single month", f"${int(str(best['Revenue'])):,}")
            page.text(f"{best['Category']} in {best['Month']}")

    by_month = [
        {
            "label": month,
            "value": sum(
                int(str(row["Revenue"])) for row in ROWS if row["Month"] == month
            ),
        }
        for month in MONTHS
    ]
    by_category = [
        {"label": category, "value": sum(monthly)} for category, monthly in SALES.items()
    ]
    with page.grid(columns=2):
        with page.card(title="Revenue by month"):  # noqa: SIM117
            page.chart("bar", by_month, title="Revenue by month")
        with page.card(title="Revenue by category"):  # noqa: SIM117
            page.chart("line", by_category, title="Revenue by category")

    page.heading("Detail", level=2)
    page.text("Click a column header to sort; the footer pages through the rows.")
    page.dataframe(ROWS, page_size=6, key="sales")
```

The charts are deliberately minimal (no axis labels or legends) —
they are for quick internal dashboards, not publication graphics.

### Step 4 — Filter it from the sidebar

Now the interactive part. A `select` in a `sidebar` picks a
category; because inputs return their current value during the
render, the builder simply filters with it — metrics, charts and
table all follow, with no wiring code:

```python
import zolvane as ui

app = ui.App(title="Shop Dashboard")

MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun"]
SALES = {
    "Books": [4200, 4600, 4400, 5100, 5400, 5800],
    "Games": [3100, 2900, 3600, 3400, 3900, 4200],
    "Music": [1800, 2000, 1900, 2200, 2100, 2400],
}
ROWS = [
    {"Month": month, "Category": category, "Revenue": revenue}
    for category, monthly in SALES.items()
    for month, revenue in zip(MONTHS, monthly, strict=True)
]


@app.page("/")
def dashboard(page: ui.Page) -> None:
    with page.sidebar():
        page.heading("Filters", level=2)
        category = page.select("Category", ["All categories", *SALES], key="category")

    rows = ROWS if category == "All categories" else [r for r in ROWS if r["Category"] == category]
    total = sum(int(str(row["Revenue"])) for row in rows)
    best = max(rows, key=lambda row: int(str(row["Revenue"])))

    page.heading("Shop dashboard")
    with page.grid(columns=2):
        with page.card(title="Revenue"):  # noqa: SIM117
            page.metric("Total revenue", f"${total:,}")
        with page.card(title="Best month"):  # noqa: SIM117
            page.metric("Best single month", f"${int(str(best['Revenue'])):,}")
            page.text(f"{best['Category']} in {best['Month']}")

    by_month = [
        {
            "label": month,
            "value": sum(int(str(row["Revenue"])) for row in rows if row["Month"] == month),
        }
        for month in MONTHS
    ]
    by_category = [
        {"label": name, "value": sum(monthly)} for name, monthly in SALES.items()
    ]
    with page.grid(columns=2):
        with page.card(title="Revenue by month"):  # noqa: SIM117
            page.chart("bar", by_month, title="Revenue by month")
        with page.card(title="Revenue by category"):  # noqa: SIM117
            page.chart("line", by_category, title="Revenue by category")

    page.heading("Detail", level=2)
    page.text("Click a column header to sort; the footer pages through the rows.")
    page.dataframe(rows, page_size=6, key="sales")
```

Pick "Games": the select commits immediately, the builder re-runs,
and every widget shows the filtered numbers. That is the dashboard
pattern — *inputs return values; the builder derives everything
else*. The bundled [dashboard example](../examples/dashboard.py)
takes the same pattern further (two filters, three metrics with a
computed delta, more data).

---

## Tutorial 2 — A streaming chat app

A chat UI over a **fake** assistant: a Python generator yields a
canned reply word by word. No network, no API keys — the point is
the streaming pattern, which is identical with a real model behind
the generator.

### Step 1 — Stream a fixed answer

Two pieces: a `stream_output` region, and a button whose handler is
a generator function registered with `stream_into=` naming the
region's key:

```python
import time
from collections.abc import Iterator

import zolvane as ui

app = ui.App(title="Chat (demo)")


def generate() -> Iterator[str]:
    for word in "This answer is streamed one word at a time.".split():
        yield word + " "
        time.sleep(0.05)


@app.page("/")
def chat(page: ui.Page) -> None:
    page.heading("Chat — demo")
    page.stream_output("answer")
    page.button("Generate", on_click=generate, stream_into="answer")
```

Click Generate: the generator runs in a worker thread, each chunk
is appended to the server-side buffer for `"answer"` and pushed to
the page over SSE. Reload or reconnect mid-stream and the buffer —
being session state — is still there.

### Step 2 — Ask it something

Add a prompt input. The reply generator is now defined *inside* the
builder so it can close over the prompt's current value:

```python
import time
from collections.abc import Iterator

import zolvane as ui

app = ui.App(title="Chat (demo)")


@app.page("/")
def chat(page: ui.Page) -> None:
    page.heading("Chat — demo")
    page.text("Canned local replies — no network, no API keys.")

    prompt = page.text_input("Your message", value="", key="prompt")

    def send() -> Iterator[str]:
        answer = f"You wrote {prompt.strip()!r}. This canned reply is streamed word by word."
        for word in answer.split():
            yield word + " "
            time.sleep(0.05)

    def warn_empty() -> None:
        page.toast("Type a message above first, then click Send.", variant="error")

    page.stream_output("answer")
    if prompt.strip():
        page.button("Send", on_click=send, stream_into="answer")
    else:
        page.button("Send", on_click=warn_empty)
```

Type a message, press Enter (text inputs commit on blur/Enter), then
click Send. The commit matters: the click handler is the one built
by the most recent render, and the commit is what makes that render
see your text. The Send handler is chosen at render time from the
committed prompt: with a message it is the streaming generator; with
an empty prompt it is a plain handler that shows a toast — an empty
send never starts a stream.

### Step 3 — Keep the conversation

Finally, a transcript. Two details make it work:

- Finished exchanges are appended to a list in `page.state` at the
  end of the generator — before the server's completion re-render,
  so the transcript is complete in the tree the client fetches.
- Each exchange streams into its **own key** (`reply-0`, `reply-1`,
  …). Stream buffers accumulate per key and there is no reset API
  yet, so a fresh key per exchange keeps the live region showing
  only the current reply:

```python
import time
from collections.abc import Iterator

import zolvane as ui

app = ui.App(title="Chat (demo)")


@app.page("/")
def chat(page: ui.Page) -> None:
    page.heading("Chat — demo")
    page.text("Canned local replies — no network, no API keys.")

    history: list[tuple[str, str]] = page.state.setdefault("history", [])
    stream_key = f"reply-{len(history) // 2}"

    if history:
        with page.card(title="Conversation"):
            for role, text in history:
                page.text(f"{role}: {text}")

    prompt = page.text_input("Your message", value="", key="prompt")

    def send() -> Iterator[str]:
        question = prompt.strip()
        answer = f"You wrote {question!r}. This canned reply is streamed word by word."
        for word in answer.split():
            yield word + " "
            time.sleep(0.05)
        history.append(("You", question))
        history.append(("Assistant", answer))

    def warn_empty() -> None:
        page.toast("Type a message above first, then click Send.", variant="error")

    with page.card(title="Live reply"):
        page.stream_output(stream_key)
    if prompt.strip():
        page.button("Send", on_click=send, stream_into=stream_key, key="send")
    else:
        page.button("Send", on_click=warn_empty, key="send")
```

Send two messages: each streams into the live-reply card, then joins
the transcript. As in Step 2, the Send handler is chosen at render
time, so an empty prompt shows the toast instead of streaming — the
warning never lands in a stream buffer, and no reply key is consumed
by it. The bundled [AI chat example](../examples/ai_chat.py)
adds keyword-matched canned replies on top of exactly this skeleton.
To make it real, replace the body of `send()` with calls to your
model of choice — the Zolvane side (input, streaming, transcript)
does not change.
