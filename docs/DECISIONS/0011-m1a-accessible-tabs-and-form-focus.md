# 0011. M1a accessible tabs and form focus (additive API)

- **Status:** Accepted
- **Date:** 2026-12-25

## Context

The independent M0 baseline review (reviewer budy, 2026-12-25)
confirmed three accessibility gaps in the shipped frontend:

1. Tab groups rendered `tablist`/`tab`/`tabpanel` roles but not the
   ARIA tabs pattern: every header was a keyboard tab stop, headers
   and panels had no DOM ids or `aria-controls`/`aria-labelledby`
   association, the tablist had no accessible name, and
   ArrowLeft/Right/Home/End did nothing.
2. After a failed validation and after a successful save, keyboard
   focus landed on `<body>` (the busy submit button is disabled
   while its reply is outstanding, which drops focus).
3. Validation errors rendered with `role="alert"` and
   `aria-invalid`, but were not linked to their field via
   `aria-describedby`.

The server selection model (active tab index in session state, only
the active tab's children in the tree, activation via a `click`
event on the tab node) is sound and unchanged. No new protocol.

## Decision

- **Additive API:** `Page.tab_group` gains an optional keyword
  `label: str | None = None`. When given, it is sent as the
  tablist's accessible name; without it the frontend uses "Tabs".
  Existing calls are unaffected (compatibility test in
  `tests/unit/test_phase4.py`). No other signature changes.
- **Tabs (frontend):** manual activation per the ARIA Authoring
  Practices tabs pattern. One roving tab stop; ArrowLeft/Right
  (RTL-aware) and Home/End move focus immediately without
  dispatching; Enter/Space/click activate through the header
  button's native click (no keydown dispatch, so activation can
  never double-send). Headers/panels get stable DOM ids derived
  from the tab node id (`<id>-tab` / `<id>-panel`) with
  `aria-controls`/`aria-labelledby`; inactive panels render as
  empty `hidden` shells so references resolve. Keyboard focus is
  tracked separately from server selection: a delayed or failed
  selection reply leaves focus on the activated header while
  `aria-selected` keeps reporting the server's selection. A focused
  tab that disappears hands focus to the selected tab.
- **Form focus (frontend):** when a submit's reply lands, focus
  moves to the first invalid field after a validation failure, or
  back to the submit button after success. First-field was chosen
  over a synthesized error summary: the field's label plus its
  linked error are announced and the user is where the fix happens,
  and no new UI is invented that the server knows nothing about.
  Focus the user has deliberately moved outside the form while a
  slow reply was outstanding is not stolen.
- **Error linkage (frontend):** every field kind that can carry an
  `error` prop renders it with a stable id (`<id>-error`) and the
  field gets `aria-invalid="true"` plus
  `aria-describedby="<id>-error"`.

## Consequences

- Mouse behaviour is unchanged; tab activation wire format is
  unchanged (one `click` event per activation).
- Inactive tab panels exist in the DOM as empty hidden shells;
  their content still never reaches the tree (sink-built as
  before), so dispatch validation against the rendered tree is
  unaffected.
- Keyboard behaviour is proven by vitest/jsdom component tests
  (`frontend/src/m1a.test.tsx`); no real-browser or screen-reader
  verification exists yet in this environment — that remains an
  explicit gap for the independent reviewer, who has Chromium.
