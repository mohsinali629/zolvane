# 0018. M4 components: radio group, switch, menu

- **Status:** Accepted
- **Date:** 2026-12-25

## Context

ADR 0017 closed the M4 first slice and named the remaining
component-order-B gaps from the master plan §4: radio group,
switch, and menu. Each had an existing near-neighbour whose
semantics had to be mirrored, not reinvented: `select` (single
choice, options validated server-side, stored value resets when it
falls out of the options), `checkbox` (immediate boolean commit),
and `button` (click dispatch, disabled registers no handler, busy
state). Constraints: additive only on the frozen v1 API; existing
apps render identical trees; JS+CSS ≤ 120 KiB gzip; every
interactive element stays covered by the Phase 8 rendered-tree
dispatch check.

## Decision

**Radio group — `page.radio_group(...)`, APG radio pattern.**

- Options mirror `select`: plain strings, or mappings
  `{"value", "label", "disabled"}`. Values must be unique;
  `value=` defaults to the first *enabled* option. The server
  rejects change values outside the options **and** values of
  disabled options; a stored value that falls out of the options
  resets to the default permanently (the `select` sanitize rule).
- Rendering: `role="radiogroup"` labelled by the field label, one
  `role="radio"` button per option with `aria-checked`. Exactly
  one enabled option is the tab stop (roving tabindex, on the
  checked option; re-entry after focus leaves lands back on the
  checked option). Arrow keys move **and select** — the APG radio
  model, deliberately unlike manual-activation tabs (ADR 0011) —
  wrapping, skipping disabled options, horizontal arrows
  RTL-aware. Home/End jump to first/last enabled and select;
  Space selects the focused option. Focus movement is local and
  immediate; `aria-checked` follows the server tree, so a failed
  dispatch never leaves the UI claiming a selection the server
  refused.
- `help=` text and validation errors are linked from the group
  via `aria-describedby`; `aria-invalid` sits on the group. (Help
  text is new with these components; older fields have error
  linkage only.) Inside a form the group is a field like
  `select`: collected on submit, `validate=` runs, errors attach
  to the group node, and the M1a focus move / error-summary link
  can focus the group (`tabIndex=-1`).

**Switch — `page.switch(...)`, immediate-effect boolean.**

- `role="switch"` with `aria-checked`; Space/Enter/click toggles
  and commits immediately, exactly like `checkbox` on the wire
  (`"true"`/`"false"`, same coercion). The distinction is
  semantic guidance, documented in API/GUIDE: switch for settings
  that take effect at once, checkbox for a field in a form being
  filled in. `disabled=`, `help=` and `validate=` are supported
  (checkbox predates them and keeps its frozen signature).
- A per-target send guard dedupes the native button activation
  that can follow a handled Space/Enter keydown, so one gesture
  is one change event; the same guard covers radio Space/click.

**Menu — `page.menu(label, items)`, APG menu button.**

- Items are `(label, handler)` tuples or mappings
  `{"label", "on_click", "disabled", "danger"}`. Handlers are
  zero-argument plain or coroutine functions; generator streaming
  stays button-only and is rejected at build time.
- **Dispatch safety is the design centre:** each item is a real
  child node of the menu node with a derived id
  (`<menu-id>-item-<index>`) and its own registered `click`
  handler. The Phase 8 rendered-tree check therefore covers menu
  items exactly like buttons — a menu sink-built inside a closed
  modal or inactive tab cannot be invoked by a crafted client
  guessing ids. A disabled item, or any item of a disabled menu,
  registers **no handler**, so a crafted click finds nothing to
  dispatch. Derived item keys are reserved in the render's key
  set, so an explicit `key="<menu-key>-item-0"` raises the usual
  duplicate-key error instead of colliding silently.
- The menu button itself registers no click handler: open/closed
  and the active item are frontend-local state, never session
  state, and a server re-render never reopens a closed menu.
  Keyboard: click/Enter/Space opens focusing the first enabled
  item, ArrowDown/ArrowUp open to first/last enabled; inside,
  arrows cycle skipping disabled items, Home/End jump, printable
  keys typeahead (500 ms buffer, repeated-character cycling),
  Escape closes and refocuses the button, Tab closes and lets
  focus move on from the button, click-outside closes without
  stealing focus, activation dispatches, closes, and refocuses
  the button. While an item handler's reply is outstanding the
  button shows the busy state, like a button.
- Pure navigation arithmetic (wrap/skip-disabled, radio and menu
  key models, typeahead) lives in `frontend/src/keyboard.ts`,
  unit-tested without the DOM.

**Form collection.** Radio groups and switches are button-based,
so the submit collector cannot read them from form controls; they
expose their current value as `data-zv-value` under the field id,
and the collector merges those into the submit payload. Server
coercion/validation then runs through the same spec path as every
other field. Keyed-form key derivation (ADR 0017) applies
unchanged, since both go through the shared `_add_input` plumbing.

## Consequences

- The three order-B gaps close; `select` is no longer the only
  single-choice input, and GUIDE's "no radio-group component yet"
  limitation is removed.
- Honest gaps: the menu popup is positioned below its button with
  no viewport flip/shift logic (a menu near the page bottom can
  overflow; it scrolls internally past 20rem). There are no
  submenus, menuitemcheckbox/radio items, or separators — items
  are actions only. Radio options are a vertical list; no
  horizontal layout option yet. Keyboard behaviour is proven in
  jsdom plus pure-helper tests in this environment; real-browser
  verification (native Space activation timing, tab order, popup
  placement) is for independent review, as with M1a.
- Existing apps are unaffected: no existing node shape, event, or
  signature changed.
