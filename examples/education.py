"""Education example — a quiz app with scoring and progress.

Run it with:

    zolvane run examples/education.py

then open http://127.0.0.1:8000. Answer the questions (the progress
bar fills as you answer), then click "Check answers" to see your
score and per-question feedback.

Zolvane has no radio-group component yet, so each single-choice
question uses a `select` — the natural single-choice input today —
with a "Choose…" placeholder that counts as unanswered.
"""

import zolvane as ui

app = ui.App(title="Quiz Time")

PLACEHOLDER = "Choose…"

QUESTIONS = [
    {
        "question": "What is 7 × 8?",
        "options": ["54", "56", "63"],
        "answer": "56",
    },
    {
        "question": "Which planet is known as the Red Planet?",
        "options": ["Venus", "Mars", "Jupiter"],
        "answer": "Mars",
    },
    {
        "question": "What is the capital of France?",
        "options": ["London", "Berlin", "Paris"],
        "answer": "Paris",
    },
]

MAMMAL_OPTIONS = ["Dolphin", "Shark", "Octopus"]
MAMMALS = {"Dolphin"}


@app.page("/")
def quiz(page: ui.Page) -> None:
    page.heading("Quiz time")
    page.text("Answer all four questions, then check your answers.")

    answers: list[str] = []
    for index, item in enumerate(QUESTIONS):
        page.heading(str(item["question"]), level=3)
        answers.append(
            page.select(
                f"Question {index + 1}",
                [PLACEHOLDER, *[str(option) for option in item["options"]]],
                key=f"q{index + 1}",
            )
        )

    page.heading("Which of these animals are mammals?", level=3)
    mammals: dict[str, bool] = {}
    for animal in MAMMAL_OPTIONS:
        mammals[animal] = page.checkbox(animal, key=f"mammal-{animal.lower()}")

    answered = sum(1 for answer in answers if answer != PLACEHOLDER)
    if any(mammals.values()):
        answered += 1
    total = len(QUESTIONS) + 1
    page.progress(answered / total * 100, max=100)
    page.text(f"Answered {answered} of {total} questions.")

    def check() -> None:
        score = 0
        feedback: list[tuple[str, bool, str]] = []
        for item, answer in zip(QUESTIONS, answers, strict=True):
            correct = answer == item["answer"]
            score += int(correct)
            feedback.append((str(item["question"]), correct, str(item["answer"])))
        chosen = {animal for animal, ticked in mammals.items() if ticked}
        mammals_correct = chosen == MAMMALS
        score += int(mammals_correct)
        feedback.append(("Mammal question", mammals_correct, "only the Dolphin"))
        page.state["score"] = score
        page.state["feedback"] = feedback

    def reset() -> None:
        page.state.pop("score", None)
        page.state.pop("feedback", None)

    with page.row():
        page.button("Check answers", on_click=check, key="check")
        page.button("Clear results", on_click=reset, variant="secondary", key="reset")

    score = page.state.get("score")
    if score is not None:
        page.divider()
        variant = "success" if score == total else "warning"
        page.badge(f"Score: {score} / {total}", variant=variant)
        for question, correct, answer in page.state.get("feedback", []):
            if correct:
                page.text(f"✓ {question} — correct.")
            else:
                page.text(f"✗ {question} — the answer is {answer}.")
