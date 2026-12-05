"""Admin panel example — tabs, a data table, a settings form, a modal.

Run it with:

    zolvane run examples/admin.py

then open http://127.0.0.1:8000. The Users tab shows a sortable,
paginated dataframe of users; you can change the selected user's
status, or delete them behind a modal confirmation. The Settings tab
is a validated form. All data lives in per-session state — every
browser session administers its own copy.
"""

import zolvane as ui

app = ui.App(title="Admin Panel")

INITIAL_USERS: list[dict[str, object]] = [
    {"Name": "Ada Lovelace", "Email": "ada@example.com", "Role": "Admin", "Status": "Active"},
    {"Name": "Alan Turing", "Email": "alan@example.com", "Role": "Editor", "Status": "Active"},
    {"Name": "Grace Hopper", "Email": "grace@example.com", "Role": "Editor", "Status": "Invited"},
    {
        "Name": "Edsger Dijkstra",
        "Email": "edsger@example.com",
        "Role": "Viewer",
        "Status": "Active",
    },
    {
        "Name": "Barbara Liskov",
        "Email": "barbara@example.com",
        "Role": "Viewer",
        "Status": "Suspended",
    },
    {"Name": "Donald Knuth", "Email": "donald@example.com", "Role": "Editor", "Status": "Active"},
]

STATUSES = ["Active", "Invited", "Suspended"]


@app.page("/")
def admin(page: ui.Page) -> None:
    page.heading("Admin panel")
    users: list[dict[str, object]] = page.state.setdefault(
        "users", [dict(user) for user in INITIAL_USERS]
    )

    with page.tab_group(key="admin-tabs"):
        with page.tab("Users"):
            _users_tab(page, users)
        with page.tab("Settings"):
            _settings_tab(page)


def _users_tab(page: ui.Page, users: list[dict[str, object]]) -> None:
    page.dataframe(users, page_size=4, key="users-table")
    if not users:
        page.text("No users left. Reload the page (new session) to reset the demo data.")
        return

    names = [str(user["Name"]) for user in users]
    selected = page.select("Selected user", names, key="admin-user")
    new_status = page.select("New status", STATUSES, key="admin-status")

    def apply_status() -> None:
        for user in users:
            if user["Name"] == selected:
                user["Status"] = new_status
        page.toast(f"{selected} is now {new_status}.", variant="success")

    def confirm_delete() -> None:
        page.state["users"] = [user for user in users if user["Name"] != selected]
        page.close_modal("confirm-delete")
        page.toast(f"Deleted {selected}.", variant="success")

    with page.row():
        page.button("Apply status", on_click=apply_status, key="apply-status")
        page.button(
            "Delete user…",
            on_click=lambda: page.open_modal("confirm-delete"),
            variant="danger",
            key="delete-user",
        )

    with page.modal("confirm-delete", "Delete user?"):
        page.text(f"Really delete {selected}? This cannot be undone (in this demo).")
        with page.row():
            page.button("Delete", on_click=confirm_delete, variant="danger", key="confirm-delete")
            page.button(
                "Cancel",
                on_click=lambda: page.close_modal("confirm-delete"),
                variant="secondary",
                key="cancel-delete",
            )


def _settings_tab(page: ui.Page) -> None:
    def save() -> None:
        # Runs only when every field validates; the closure reads the
        # values the submit dispatch stored and re-rendered with.
        page.state["settings"] = {"site": site_name, "email": admin_email, "max_users": max_users}
        page.toast("Settings saved.", variant="success")

    with page.form(on_submit=save):
        site_name = page.text_input("Site name", validate=ui.validators.required())
        admin_email = page.text_input("Admin email", validate=ui.validators.email())
        max_users = page.number_input(
            "Max users", value=100, validate=ui.validators.number_range(1, 10_000)
        )
        page.submit_button("Save settings")

    saved = page.state.get("settings")
    if saved:
        page.text(
            f"Saved settings: site={saved['site']!r}, "
            f"admin={saved['email']!r}, max users={saved['max_users']}."
        )
