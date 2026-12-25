"""Component gallery — every Phase 3 component on one interactive page.

Run it with:

    zolvane run examples/gallery.py

then open http://127.0.0.1:8000. Use the sun/moon toggle (top right) to
switch between the light and dark themes; every component below is styled
purely from the design tokens, so the whole page re-skins instantly.

The page is fully stateful: type in the inputs, move the slider (it drives
the progress bar), open the modal, and fire the toasts. State is per
session — a second browser gets its own gallery.
"""

import zolvane as ui

# One-change branding (M4): a teal accent + rounded corners re-skin
# every component below in both themes — no custom CSS anywhere.
app = ui.App(
    title="Zolvane Gallery",
    theme="system",
    design=ui.Design(accent="#0f766e", radius="rounded"),
)

# A tiny inline SVG (data URI) so the example needs no network or files.
LOGO = (
    "data:image/svg+xml,"
    "%3Csvg xmlns='http://www.w3.org/2000/svg' width='96' height='96'%3E"
    "%3Crect width='96' height='96' rx='16' fill='%235b5bd6'/%3E"
    "%3Ctext x='48' y='62' font-size='44' text-anchor='middle' fill='white' "
    "font-family='sans-serif'%3EZ%3C/text%3E%3C/svg%3E"
)

PLANETS = [
    {"Planet": "Mercury", "Moons": 0, "Type": "Rocky"},
    {"Planet": "Earth", "Moons": 1, "Type": "Rocky"},
    {"Planet": "Jupiter", "Moons": 95, "Type": "Gas giant"},
    {"Planet": "Saturn", "Moons": 146, "Type": "Gas giant"},
]


@app.page("/")
def gallery(page: ui.Page) -> None:
    page.heading("Zolvane Component Gallery")
    page.text("Every Phase 3 component, live. No styling hooks used anywhere on this page.")
    page.divider()

    page.heading("Buttons & toasts", level=2)
    with page.row():
        page.button(
            "Primary toast",
            key="toast-info",
            on_click=lambda: page.toast("This is an info toast."),
        )
        page.button(
            "Success toast",
            key="toast-success",
            variant="secondary",
            on_click=lambda: page.toast("Saved successfully.", variant="success"),
        )
        page.button(
            "Danger toast",
            key="toast-error",
            variant="danger",
            on_click=lambda: page.toast("Something went wrong.", variant="error"),
        )
        page.button("Disabled", on_click=lambda: None, variant="secondary", disabled=True)

    page.heading("Layout: cards in a grid", level=2)
    with page.grid(columns=3):
        with page.card(title="Metric"):
            page.metric("Active users", page.state.get("clicks", 0), delta="live click count")
        # Nested `with` is required here (not SIM117's combined form): a
        # container's node is created when the method is *called*, so the
        # inner container must be called after the outer one is entered.
        with page.card(title="Badges"):  # noqa: SIM117
            with page.row():
                page.badge("info")
                page.badge("ok", variant="success")
                page.badge("warn", variant="warning")
                page.badge("error", variant="danger")
                page.badge("plain", variant="neutral")
        with page.card(title="Media"):
            page.image(LOGO, alt="Zolvane logo: a white Z on an indigo rounded square")
            page.text("An image with real alt text.")

    page.heading("Inputs", level=2)
    name = page.text_input("Your name", value="", placeholder="e.g. Ada", key="name")
    bio = page.textarea("Short bio", value="", key="bio")
    age = page.number_input("Age", value=36, key="age")
    planet = page.select("Home planet", ["Mercury", "Earth", "Jupiter", "Saturn"], key="planet")
    subscribe = page.checkbox("Subscribe to the newsletter", value=True, key="subscribe")
    level = page.slider("Enthusiasm", min=0, max=100, value=40, key="level")
    page.text(
        f"Hello {name or 'stranger'} (age {age}) from {planet}. "
        f"Bio: {bio or '—'} Subscribed: {subscribe}."
    )

    page.heading("Choice controls & menu", level=2)
    page.text(
        "Radio group (arrows move and select), switch (immediate-effect "
        "boolean) and a menu button — try them with the keyboard: "
        "arrows, Home/End, typeahead in the menu, Escape to close."
    )
    plan = page.radio_group(
        "Plan",
        [
            "Free",
            {"value": "pro", "label": "Pro"},
            {"value": "ent", "label": "Enterprise", "disabled": True},
        ],
        key="plan",
        help="Enterprise is not available on this workspace yet.",
    )
    notifications = page.switch("Notifications", value=True, key="notifications")
    with page.row():
        page.menu(
            "Actions",
            [
                ("Rename", lambda: page.toast("Rename chosen.")),
                {"label": "Archive", "on_click": lambda: page.toast("Archived."), "disabled": True},
                {
                    "label": "Delete",
                    "on_click": lambda: page.toast("Delete chosen.", variant="error"),
                    "danger": True,
                },
            ],
            key="actions",
        )
    page.text(f"Plan: {plan}. Notifications: {'on' if notifications else 'off'}.")

    page.heading("Progress & spinner", level=2)
    page.progress(level, max=100)
    page.text("The progress bar follows the Enthusiasm slider.")
    page.spinner("Loading the next big thing…")

    page.heading("Alerts & empty state", level=2)
    page.alert("Your changes are saved.", variant="success", title="Saved")
    page.alert("This record is read-only for your role.", variant="warning")
    page.empty_state(
        "No results yet.",
        description="Run a search and matching records will appear here.",
    )
    with page.row():
        page.button(
            "Selected item",
            key="selected-demo",
            variant="secondary",
            selected=True,
            on_click=lambda: page.announce("Selected item is already current."),
        )
        page.button(
            "Announce politely",
            key="announce-demo",
            variant="secondary",
            on_click=lambda: page.announce("Announcement sent to screen readers."),
        )

    page.heading("Pattern: record form", level=2)
    page.text(
        "A keyed form with error summary and dirty indicator. Fields "
        "derive their keys from the form key and label — clear the "
        "name and save to see the summary; type to see the dirty line."
    )

    def save_profile() -> None:
        page.toast("Profile saved.", variant="success")
        page.announce("Profile saved.")

    with page.key_scope("profile"):  # noqa: SIM117 - scope wraps the form
        with page.form(
            on_submit=save_profile, key="edit", error_summary=True, dirty_indicator=True
        ):
            page.text_input("Display name", value="Ada", validate=ui.validators.required())
            page.select("Role", ["Admin", "Editor", "Viewer"], value="Editor")
            page.submit_button("Save profile")

    page.heading("Data table", level=2)
    page.table(PLANETS)

    page.heading("Modal", level=2)

    def count_click() -> None:
        page.state["clicks"] = page.state.get("clicks", 0) + 1

    page.button("Open modal", key="open-modal", on_click=lambda: page.open_modal("demo"))
    with page.modal("demo", "A modal dialog"):
        page.text("Dialogs render in an overlay. Close me three ways:")
        page.text("the × button, the backdrop, or the Escape key.")
        page.button("Count a click", key="modal-count", on_click=count_click)
        page.button(
            "Close from inside",
            key="close-modal",
            variant="secondary",
            on_click=lambda: page.close_modal("demo"),
        )
