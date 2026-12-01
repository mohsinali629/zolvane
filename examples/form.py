"""Form example — validated form with a submit handler.

Run it with:

    zolvane run examples/form.py

then open http://127.0.0.1:8000. Submitting with an empty name or a
bad email shows the validation errors under the fields and does NOT
run the submit handler; fixing the fields and submitting again shows
a success toast and a summary line.
"""

import zolvane as ui

app = ui.App(title="Sign up")


@app.page("/")
def signup(page: ui.Page) -> None:
    page.heading("Sign up")

    def submit() -> None:
        # Runs only when every field validates. The values come from
        # the input return values captured by this render's closure —
        # the submit dispatch stores the submitted values and re-renders
        # before calling this, so the closure reads the fresh values.
        page.state["summary"] = f"Welcome, {name}! ({email}), age {age}."
        page.toast("Signed up successfully.", variant="success")

    with page.form(on_submit=submit):
        name = page.text_input("Name", validate=ui.validators.required())
        email = page.text_input("Email", validate=ui.validators.email())
        age = page.number_input("Age", value=18, validate=ui.validators.number_range(0, 120))
        page.submit_button("Sign up")

    summary = page.state.get("summary")
    if summary:
        page.text(str(summary))
