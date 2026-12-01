"""Upload example — file upload with an in-memory UploadedFile.

Run it with:

    zolvane run examples/upload.py

then open http://127.0.0.1:8000 and choose a small .txt file. The file
is stored in the session's memory only (never on disk) and the page
shows its name, size and first characters.
"""

import zolvane as ui

app = ui.App(title="Upload")


@app.page("/")
def main(page: ui.Page) -> None:
    page.heading("Upload a text file")
    uploaded = page.file_upload("Choose a .txt file", accept=".txt", max_bytes=10_000)
    if uploaded is None:
        page.text("No file uploaded yet.")
        return
    page.text(f"{uploaded.name} — {uploaded.size} bytes ({uploaded.content_type})")
    try:
        preview = uploaded.text()[:80]
    except UnicodeDecodeError:
        preview = "(not valid UTF-8 text)"
    page.text(f"First characters: {preview!r}")
