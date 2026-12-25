# Zolvane patterns

Copy-paste recipes for the shapes real apps take. Every pattern is
tied to a runnable example in [examples/](../examples/README.md) —
run it, then lift the code. Concepts behind the recipes are in
[GUIDE.md](GUIDE.md); exact signatures in [API.md](API.md).

## Master/detail record editor

Searchable list, selected record marked, detail form with per-record
drafts. The load-bearing ideas: selection lives in `page.state`,
the list buttons use `selected=` (honest `aria-current`, not a fake
listbox), `empty_state` covers no-matches, and `key_scope(record_id)`
plus a keyed form gives every record its own field drafts with no
per-field `key=` boilerplate.

```python
import zolvane as ui

app = ui.App(title="Projects")
STATUSES = ["Active", "In review", "Draft"]


@app.page("/")
def inbox(page: ui.Page) -> None:
    projects = page.state.setdefault("projects", load_projects())
    query = page.text_input("Search projects", key="search")
    matches = [p for p in projects if query.lower() in p["name"].lower()]
    if not matches:
        page.empty_state(f"No projects match {query!r}.")
    for project in matches:
        def select(project_id=project["id"]) -> None:
            page.state["selected_id"] = project_id

        page.button(
            f"{project['name']} — {project['status']}",
            on_click=select,
            variant="secondary",
            key=f"project-{project['id']}",
            selected=project["id"] == page.state.get("selected_id"),
        )

    selected = next(
        (p for p in projects if p["id"] == page.state.get("selected_id")), None
    )
    if selected is None:
        page.text("Select a project to edit it.")
        return

    def save() -> None:
        selected["name"] = name.strip()
        selected["status"] = status
        page.toast("Project saved.", variant="success")

    with page.key_scope(selected["id"]):
        with page.form(on_submit=save, key="edit",
                       error_summary=True, dirty_indicator=True):
            name = page.text_input(
                "Project name", value=selected["name"],
                validate=ui.validators.required(),
            )
            status = page.select("Status", STATUSES, value=selected["status"])
            page.submit_button("Save changes")
```

Runnable: [examples/project_inbox.py](../examples/project_inbox.py).
Switching records never mixes drafts — field identity derives from
the scope + form key + label. Renaming a label changes that field's
identity (like renaming a manual key); give a field an explicit
`key=` if its label is unstable or duplicated in the form.

## Form with error summary and dirty indicator

Any validated form can opt into the two M1c aids. The summary lists
every failing field with a focus-moving link; the dirty line counts
text-like drafts that differ from their last server-known value,
computed in the browser with no event traffic.

```python
with page.form(on_submit=save, key="profile",
               error_summary=True, dirty_indicator=True):
    page.text_input("Display name", value="Ada",
                    validate=ui.validators.required())
    page.select("Role", ["Admin", "Editor", "Viewer"], value="Editor")
    page.submit_button("Save profile")
```

Runnable: the "Pattern: record form" section of
[examples/gallery.py](../examples/gallery.py). Note the dirty
indicator *informs*; it does not block navigation or selection
changes. Immediate-commit fields (select, checkbox, slider) never
count as dirty.

## Streaming chat

A generator handler yields chunks; `stream_into=` routes them to a
`stream_output` region. Use a fresh stream key per exchange so each
reply gets its own buffer, and append the finished exchange to the
transcript before the generator returns.

```python
history = page.state.setdefault("history", [])
stream_key = f"reply-{len(history) // 2}"
prompt = page.text_input("Your message", key="prompt")

def send():
    answer = ask_model(prompt)          # your code
    for chunk in answer:
        yield chunk
    history.append(("You", prompt))
    history.append(("Assistant", answer))

page.stream_output(stream_key)
page.button("Send", on_click=send, stream_into=stream_key, key="send")
```

Runnable: [examples/ai_chat.py](../examples/ai_chat.py) (canned
local replies, no API keys) and
[examples/streaming.py](../examples/streaming.py). Streaming is
batched and delta-encoded on the wire; there is no stream-buffer
reset API, which is why the per-exchange key matters.

## Auth-gated app

Zolvane ships no login or user store. If your deployment already
knows the visitor (login service or proxy cookie, injected identity
headers), the `auth` hook binds each session to that principal and
re-checks it on every request; `page.principal` drives per-user UI.

```python
import zolvane as ui


def auth(request: ui.AuthRequest) -> str | None:
    return request.cookie("session_user")  # set by your login service


app = ui.App(title="Team dashboard", auth=auth,
             max_sessions_per_principal=5)


@app.page("/")
def home(page: ui.Page) -> None:
    page.heading(f"Hello, {page.principal}")
```

Guide: [Authentication](GUIDE.md#authentication-optional);
deployment and cookie guidance in [DEPLOYMENT.md](DEPLOYMENT.md).
Keep the hook cheap and never log credential values.

## Desktop app

The same app file runs in a native window behind a per-launch
secret gate (loopback only, ephemeral port):

```bash
pip install 'zolvane[desktop]'
zolvane desktop app.py
```

or from Python, `app.run_desktop(title="Counter", width=1100,
height=760)`. Runnable:
[examples/desktop_counter.py](../examples/desktop_counter.py).
Status, honestly: the gate and lifecycle are tested against the
real loopback server with a fake webview, and a real window is
verified on Windows (2026-12-25); macOS/Linux are unverified —
see [SUPPORT.md](SUPPORT.md).

## One-change branding

Typed design tokens re-skin every component in both themes — no
custom CSS. The accent family (hover/soft/on-accent/focus) is
derived and contrast-checked at startup; a colour that would make
labels unreadable raises with the measured ratios.

```python
app = ui.App(
    title="Reports",
    design=ui.Design(accent="#0f766e", radius="rounded", density="touch"),
)
```

Runnable: [examples/gallery.py](../examples/gallery.py) brands
itself teal/rounded. `accent_dark=` overrides the derived
dark-theme accent; `radius` is `sharp`/`rounded`/`pill`; `density`
is `compact`/`comfortable`/`touch` (36/40/44 px controls).

## Settings: radio, switch, and an actions menu

The M4 choice controls (ADR 0018) in their natural habitat: a
settings card where the radio picks one visible option, the
switch takes effect immediately, and secondary actions collapse
into a menu instead of a row of buttons.

```python
import zolvane as ui

app = ui.App(title="Settings")


@app.page("/")
def settings(page: ui.Page) -> None:
    with page.card(title="Workspace"):
        plan = page.radio_group(
            "Plan",
            ["Free", {"value": "pro", "label": "Pro"},
             {"value": "ent", "label": "Enterprise", "disabled": True}],
            key="plan",
            help="Enterprise is not available on this workspace yet.",
        )
        notify = page.switch("Email notifications", value=True, key="notify")
        with page.row():
            page.menu("Actions", [
                ("Rename workspace", lambda: page.toast("Rename chosen.")),
                {"label": "Archive", "on_click": lambda: page.toast("Archived."),
                 "disabled": True},
                {"label": "Delete workspace",
                 "on_click": lambda: page.toast("Delete chosen.", variant="error"),
                 "danger": True},
            ], key="actions")
        page.text(f"Plan: {plan}. Notifications: {'on' if notify else 'off'}.")
```

Rules of thumb: radio for a small set the user should see all at
once, `select` for longer lists; switch when toggling takes
effect immediately, `checkbox` for a field inside a form being
filled in (both are form fields when you need them to be); menu
for secondary actions, a plain `button` for the primary one.
Runnable: [examples/gallery.py](../examples/gallery.py),
"Choice controls & menu".
