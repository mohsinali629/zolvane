# 0006. Phase 3 API additions (additive extensions to frozen v1)

- **Status:** Accepted
- **Date:** 2026-12-01

## Context

ADR 0005 froze the v1 public API and explicitly allowed *additions*:
Phase 3 was scheduled to add the component library and the optional
`key=` parameter (the recorded remedy for positional element identity,
ADR 0005 constraint (c)). This note records what Phase 3 added, so the
frozen surface and the additions stay distinguishable. No v1 signature
or semantic changed; `examples/counter.py` and `examples/greeting.py`
run unmodified.

## Decision

The following are added to the public API:

- **Identity:** optional `key=` on every interactive element (`button`,
  `text_input`, `textarea`, `number_input`, `select`, `checkbox`,
  `slider`). A keyed element's id is `key-<key>` instead of its
  call-order position; keys must be unique within a render.
- **Containers** (context managers; nodes gain a recursive `children`
  list): `row()`, `column()`, `card(title=None)`, `grid(columns=1..6)`,
  and `modal(modal_id, title)` with `open_modal(modal_id)` /
  `close_modal(modal_id)` helpers. Modal visibility is framework state
  on the session, not `page.state`.
- **Typography/display:** `heading(text, level=1..3)` (additive optional
  parameter), `badge(text, variant=)`, `divider()`,
  `metric(label, value, delta=None)`, `table(rows, columns=None)`,
  `image(src, alt)` with `alt` a required parameter.
- **Inputs** (all following the frozen `text_input` return-value +
  commit model): `textarea`, `number_input`, `select`, `checkbox`,
  `slider`; `text_input` gains `placeholder=` / `disabled=`; `button`
  gains `variant=` (`primary`/`secondary`/`danger`) / `disabled=`.
  Wire change values stay strings; the server coerces/validates them
  per element spec (numbers parse, select values must be options,
  slider values clamp).
- **Feedback:** `toast(message, variant=)` — a one-shot *effect* in the
  server reply's `effects` list, not a tree node — plus `progress()` and
  `spinner()` nodes.
- **Styling hooks:** optional `classes=` / `style=` (kebab-case CSS
  property dict) on every element. Defaults are fully styled without
  them; no Tailwind classes are ever required from Python.
- **Theming:** `App(title=..., theme="system"|"light"|"dark")` sets the
  initial theme, carried on the tree root; the frontend adds a built-in
  toggle persisting the visitor's choice in `localStorage`.
