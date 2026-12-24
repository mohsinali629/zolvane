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

## Amendment — M1a fix pass (2026-12-25, reviewer CHANGES REQUIRED)

Independent Chromium review of the first M1a candidate found a
focus-after-validation race plus two tabs-pattern deviations; the
choices below supersede the corresponding details above:

- **Reply correlation (app shell):** every event send is queued
  FIFO, not only click/submit. The server answers each event
  message with exactly one reply in send order, so the queue is
  the reply-to-send correlation. Previously a blur-commit `change`
  reply could retire a later submit's busy state before the
  submit's own reply (carrying validation errors) landed, and form
  focus resolved against the pre-error tree. Only click/submit
  sends show busy state; change/close entries retire silently.
- **Panel tab stop is conditional:** the selected panel is a tab
  stop only when it contains no focusable descendants (APG
  guidance); with form fields inside, Tab goes header → first
  field with no dead panel stop.
- **Re-entry lands on the selected tab:** when focus leaves the
  tablist, the roving stop resets to the server-selected tab, so
  tabbing back in lands on the active tab rather than the
  last-focused inactive header.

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
