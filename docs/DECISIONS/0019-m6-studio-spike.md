# 0019. M6 Studio spike: a visual builder that is itself a Zolvane app

- **Status:** Accepted (spike)
- **Date:** 2026-12-25

## Context

The master plan's M6 is a visual Studio: compose a page from
components, edit properties, export runnable Python. M4 (patterns,
key helpers, design tokens, radio/switch/menu) was the stated
prerequisite and is closed; desktop mode (M5 spike) is verified on
Windows. Before committing to a full builder, the open question is
whether Studio needs privileged framework support — a special
frontend, new protocol surface, or builder-only APIs — or whether
the public API is already sufficient. That question decides Studio's
whole architecture and cost, so M6 starts as a time-boxed spike whose
job is to answer it with running code.

Constraints carried in: additive only on the frozen v1 API; no new
runtime dependencies for end users; the JS+CSS budget (≤ 120 KiB
gzip) is not Studio's to spend; generated code must be real,
hand-editable Zolvane, not a serialised format only Studio can read.

## Decision

**Studio is an example app, built by dogfooding.**
`examples/studio.py` runs with `zolvane run examples/studio.py` and
`zolvane desktop examples/studio.py`, using only the public API —
palette, canvas, property editor, live preview and export are
ordinary components, `page.state`, and `on_change` handlers. No
frontend changes, no new protocol, no builder-only hooks. If Studio
had needed one, that would have been the spike's most valuable
finding; it did not.

**The design model is a flat list of component dicts.**
`{"uid", "type", "props"}`, where `props` maps one-to-one onto
`page.<component>(...)` arguments. Builder operations (add, move,
duplicate, delete, property edit) are plain functions over that list,
separated from the page builder and unit-tested directly
(`tests/unit/test_studio.py`). `uid` is Studio-internal identity; it
is never exported.

**Spike scope, deliberately narrow:**

- Click-to-add palette of eleven core components (heading, text,
  button, text input, select, checkbox, switch, radio group, metric,
  alert, divider). No drag-and-drop.
- Canvas list with select (the M1c `selected=` button state) plus a
  single Move up / Move down / Duplicate / Delete action row for the
  selected component — unique accessible names (not four buttons per
  row) and a stable keyboard/focus target that survives deletion.
- Property editor for the selected component: label/text, key,
  variant, comma-separated options, placeholder, heading level,
  metric value/delta. Edits commit through `on_change` and reflect in
  the preview immediately. Keys are repaired, not rejected:
  invalid characters and duplicates are sanitised so the design is
  always renderable, and the user is told what changed.
- Live preview renders the design as real components with inert
  handlers (buttons toast). Preview element keys derive from the
  component uid, not the designed key, so preview identity is stable
  while editing and a designed key can never collide with Studio's
  own chrome.
- Code export generates a complete app: `ui.Design` branding, input
  values assigned to underscore variables named after their keys
  (rename to use; keeps the export ruff-clean with no `noqa`), button
  handlers as named TODO stubs — honest placeholders, not
  fake-working behaviour. Every user string goes through an escaping
  literal formatter, so quotes/triple-quotes/backslashes/newlines/
  f-string braces/code-looking text/unicode in labels cannot break
  or inject into the generated code; identifier collisions and
  keyword/digit-leading keys are uniquified deterministically. The
  test suite execs the generated code, checks it passes ruff check
  and format, verifies byte-identical re-export, and asserts the
  exported tree matches the preview tree node-for-node.
- Save/load is copy-paste design JSON with validation (unknown types
  and wrong-typed props fail with readable errors; keys are
  sanitised/uniquified; unknown props dropped). No file persistence.

**Studio brands itself** with `ui.Design(accent="#7c3aed")`, and the
generated app carries the same accent: what you preview is what you
ship.

## Consequences

- The dogfood answer is yes: the public API is sufficient for a
  builder of this scope. Studio doubles as a showcase example and as
  a regression surface — it exercises `selected=` list buttons,
  `on_change` closure semantics, keyed identity, and design tokens
  the way a real app does, and the examples smoke test builds its
  initial tree in CI.
- Two API facts shaped the spike and are worth recording. Display
  components (heading, text, metric, alert, divider) accept no
  `key=` in the frozen v1 API, so Studio offers keys only where the
  framework does. And there is no code-display component, so export
  uses a textarea re-keyed by content hash (a textarea's stored value
  otherwise wins over fresh `value=` props).
- Honest gaps: no drag-and-drop, no nested containers or layout
  editing (row/grid/card composition is the biggest missing piece),
  eleven of the component set, no handler/logic editing, no
  multi-page designs, no file save/load, no undo. Preview inputs are
  live but their values go nowhere.
- A full Studio would need, in rough order: container/layout
  composition in the design model (tree, not flat list); the
  remaining components (table, chart, form, modal, tabs, menu,
  upload, streaming); drag-and-drop (the one item that may genuinely
  need frontend work); file persistence and project structure;
  handler editing or at least handler stubs per component; and a
  decision on whether Studio graduates from `examples/` to a
  first-class command (`zolvane studio`). None of that is claimed by
  this spike.
