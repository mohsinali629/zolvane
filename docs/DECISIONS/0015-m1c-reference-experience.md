# 0015. M1c reference experience: design tokens + Inbox gaps

- **Status:** Accepted
- **Date:** 2026-12-25

## Context

M0-lite ranked the Project Inbox gaps: (1) no live search, (2) no
list/selection semantics, (3) no adaptive master/detail layout,
(4) manual draft identity, no dirty indicator, no error summary,
(5) no Python-visible pending state, (6) no empty-state/alert
component and no announce API, (7) search can hide the selection.
M1a/M1b closed tabs/focus and log redaction; M2/M3 hardened the
runtime. The design brief asks for the iris accent, motion tokens
(90/150/200 ms), consistent geometry, and WCAG 2.2 AA for reference
flows. Much of the token system already existed (iris pair, radii
4/8/12, spacing, light/dark); the gaps were motion, control height,
semantic aliases, and two contrast failures nobody had computed:
the light focus ring (`#8b8bf0`, 2.98:1 on the page background —
below the 3:1 non-text threshold) and essential control borders
(`#d9dee6`/`#2e3441`, ~1.3–1.5:1).

Constraint: additive only on the frozen v1 API; JS+CSS ≤ 120 KiB
gzip; no screen-specific CSS in the Inbox; the Inbox builder stays
≤ 60 logical UI lines.

## Decision

**Part A — tokens, applied through the existing CSS variables.**

- Motion tokens `--zv-motion-fast/medium/slow` = 90/150/200 ms plus
  easing tokens; every transition/animation duration in components
  now comes from a token (test-pinned; the spinner's continuous
  rotation is the one exception). Buttons/inputs/tabs/theme-toggle
  transition colour at 90–150 ms; modal and toast enter at 200 ms
  (opacity/transform only, interruptible). `prefers-reduced-motion`
  silences **all** of them, not just spinner/progress.
- `--zv-control-height: 2.5rem` (40 px) as `min-height` on buttons,
  single-line inputs, selects and the theme toggle; spacing scale
  completed (5/10/12 steps); tabular numbers for metric/table/slider
  values.
- Semantic aliases `--zv-color-canvas/layer/layer-raised/action/
  selection` resolve through the base theme tokens in both themes.
- Contrast fixes, computed not eyeballed: light focus ring becomes
  the iris accent `#5b5bd6` (5.37:1 on background; dark keeps
  `#8b8bf0`, 6.29:1). New `--zv-color-border-strong`
  (`#758196` light / `#66738a` dark, ≥ 3.08:1 against every surface
  including hover) for essential boundaries — inputs, selects,
  secondary buttons, theme toggle. The soft `--zv-color-border`
  stays for cards/tables, whose content is identifiable without the
  line (WCAG 1.4.11 applies to boundaries needed to identify a
  component). The contrast test now asserts text pairs ≥ 4.5:1 and
  non-text pairs ≥ 3:1 in both themes; measured minima: text
  4.57:1 light / 4.78:1 dark, non-text 3.39:1 light / 3.08:1 dark.

**Part B — the highest-value additive subset of the Inbox gaps.**

- `page.alert(message, variant, title=...)` — persistent inline
  status (info/success/warning/error). Error is `role="alert"`,
  others `role="status"`; the variant is named for screen readers,
  never colour alone. (Gap 6.)
- `page.empty_state(title, description=...)` — designed no-results
  panel, `role="status"` so its appearance is announced. Not a
  container: action buttons go after it as normal elements, which
  keeps interactive content out of a live region. (Gap 6.)
- `page.announce(message, politeness=...)` — one-shot effect into
  a visually hidden live region, capped like toasts. For outcomes
  visible from layout change alone; docs steer authors to
  toast/alert when a visible message exists, to avoid double
  announcement. (Gap 6.)
- `page.button(..., selected=True)` — selection styling +
  `aria-current="true"`. Deliberately **not** a listbox: no
  arrow-key model, no roving focus. The Inbox list is a stack of
  buttons; marking the current one honestly is the bounded step.
  (Gap 2, partial.)
- `page.form(..., error_summary=True)` — server prepends a summary
  node (count + one focus-moving link per failing field) derived
  from the same `form_errors` state as the per-field errors; node
  id derives from the form id so positional ids never shift. It
  complements the M1a focus move; it does not replace it. (Gap 4,
  partial.)
- `page.form(..., dirty_indicator=True)` — "N unsaved change(s)"
  computed in the browser from text-like drafts vs their last
  server-known value; no event traffic. Select/checkbox/slider
  commit immediately and never count; a value the server stored
  (even on failed validation) counts as clean. It informs; it does
  not block navigation or selection changes. (Gap 4, partial.)

The Inbox uses all of it (selected list item, empty state, success
alert, error summary + dirty indicator) at 52 logical builder
lines; the gallery shows alert/empty-state/selected/announce.

Also fixed in passing: `NodeView` dropped the `onSessionId` env
callback, so file-upload responses could not adopt a rotated
session id (M3b intended they could; the WebSocket reply path still
covered adoption). The env is now threaded whole.

## Deferred, and why

- **Live search (gap 1)** — per-keystroke/debounced commit is an
  event-rate and focus/IME design (composition events, reply
  ordering against typing), not a component. Needs its own
  milestone with browser evidence.
- **Listbox pattern (gap 2, rest)** — arrow-key navigation, type-
  ahead and selection-follows-focus semantics deserve a real
  component (`record_list` in the master plan sketch), designed
  against two reference screens, not retrofitted onto buttons.
- **Adaptive master/detail split (gap 3)** — container-width layout
  with narrow-screen detail + Back + focus restoration is the
  largest remaining reference-flow piece; it changes the shell,
  not a component. Next candidate after M1c.
- **Python-visible pending state (gap 5)** — requires rendering
  mid-handler, which contradicts the whole-page execution model;
  needs the regions/streaming design conversation first.
- **Draft cancel/reset + selection/filter reconciliation (gaps
  4/7, rest)** — app-level state today; a framework API here needs
  the record-editor pattern proven in plain Python first (master
  plan §3).
- **`ui.Design` branding object, radio group/switch/menu/etc.** —
  component order B/C in the master plan; each needs two reusing
  reference screens. Tokens are the substrate they will build on.
- **44 px touch density option** — control height is tokenised, so
  this is now a density variant, not a refactor; deferred until a
  touch-first reference flow exists.

## Consequences

- Existing apps render identically except: slightly stronger
  control borders, a darker light-theme focus ring, 40 px minimum
  control height, and short colour/entrance transitions (removed
  under reduced motion). No API breaks; no wire change except new
  node types and one new effect type, which older frontends render
  as "Unsupported element" / ignore — the bundled frontend ships
  with the wheel, so this only matters for hand-rolled clients.
- JS+CSS gzip: 79,701 + 3,572 = 83,273 B (81.3 KiB), inside the
  120 KiB budget.
- Honest gaps: no browser in the build environment — entrance
  motion, live-region announcement timing, dirty-indicator layout
  at 320/390 px and 200% text, and the stronger borders' visual
  weight all need Chromium verification (reviewer). jsdom tests
  cover roles, links, counting and region replacement; the CSS
  contract (tokens, reduced-motion coverage, contrast) is
  test-pinned numerically.
