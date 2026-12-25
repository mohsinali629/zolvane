"""Project Inbox example — list, search, select, edit, validate, save.

Run it with:

    zolvane run examples/project_inbox.py

then open http://127.0.0.1:8000. Search filters the seeded project
list (the search box commits on blur/Enter, like every text input),
clicking a project opens its detail form (the selected project is
marked in the list), clearing the required name and saving shows a
deterministic validation error with a form error summary, editing a
field shows an unsaved-changes indicator, and a valid save shows a
success toast and alert. A search with no matches shows the empty
state. All edits are session-local: every browser session edits its
own copy of the seeded records.

Test fixture: set ``ZOLVANE_INBOX_SAVE_DELAY`` (seconds) in the
environment to make saves take a repeatable, artificial delay — the
test suite uses it to exercise the delayed-save path deterministically.
It defaults to no delay and is not a framework feature.
"""

import asyncio
import os

import zolvane as ui

app = ui.App(title="Project Inbox")

STATUSES = ["Active", "In review", "Draft"]

# Seeded synthetic records with stable IDs (fixture data — in a real
# app this would come from the app's own storage).
SEED_PROJECTS: list[dict[str, str]] = [
    {"id": "p1", "name": "Revenue dashboard", "status": "Active"},
    {"id": "p2", "name": "Field notes", "status": "In review"},
    {"id": "p3", "name": "Atlas library", "status": "Active"},
    {"id": "p4", "name": "Release guide", "status": "Draft"},
]


def _save_delay_seconds() -> float:
    """Artificial save delay for tests (0 unless the env var is set)."""
    try:
        return max(0.0, float(os.environ.get("ZOLVANE_INBOX_SAVE_DELAY", "0")))
    except ValueError:
        return 0.0


@app.page("/")
def inbox(page: ui.Page) -> None:
    page.heading("Projects")
    projects: list[dict[str, str]] = page.state.setdefault(
        "projects", [dict(project) for project in SEED_PROJECTS]
    )
    query = page.text_input("Search projects", placeholder="Type, then press Enter", key="search")
    matches = [p for p in projects if query.strip().lower() in p["name"].lower()]

    if not matches:
        page.empty_state(
            f"No projects match {query!r}.", description="Clear the search to see all projects."
        )
    for project in matches:

        def select(project_id: str = project["id"]) -> None:
            page.state["selected_id"] = project_id
            page.state.pop("saved_message", None)

        page.button(
            f"{project['name']} — {project['status']}",
            on_click=select,
            variant="secondary",
            key=f"project-{project['id']}",
            selected=project["id"] == page.state.get("selected_id"),
        )

    selected = next((p for p in projects if p["id"] == page.state.get("selected_id")), None)
    if selected is None:
        page.text("Select a project to edit it.")
        return

    page.divider()
    page.heading(selected["name"], level=2)

    async def save() -> None:
        # Runs only when validation passes; the closure reads the
        # values the submit dispatch stored before re-rendering.
        delay = _save_delay_seconds()
        if delay:
            await asyncio.sleep(delay)
        selected["name"] = name.strip()
        selected["status"] = status
        page.state["saved_message"] = f"Saved {selected['name']} ({selected['status']})."
        page.toast("Project saved.", variant="success")

    # Field keys carry the record ID so each project's draft is its
    # own stored value; switching projects never mixes drafts.
    with page.form(
        on_submit=save, key=f"edit-{selected['id']}", error_summary=True, dirty_indicator=True
    ):
        name = page.text_input(
            "Project name",
            value=selected["name"],
            validate=ui.validators.required(),
            key=f"name-{selected['id']}",
        )
        status = page.select(
            "Status", STATUSES, value=selected["status"], key=f"status-{selected['id']}"
        )
        page.submit_button("Save changes", key="save")

    saved_message = page.state.get("saved_message")
    if saved_message:
        page.alert(str(saved_message), variant="success")
