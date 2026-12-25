# 0017. M4 first slice: key helpers, typed design tokens, patterns, support matrix

- **Status:** Accepted
- **Date:** 2026-12-25

## Context

The master plan's M4 (reusable patterns and web candidate) asks for a
catalog, typed tokens, key helpers, curated patterns, a local
gallery, and a support matrix with documented limitations, verified
in part by external developer trials. ADR 0015 deferred two items
that belong here: manual draft identity (M0 gap 4, partially closed
by the dirty indicator) and `ui.Design` one-change branding. The
Inbox still hand-wrote `key=f"name-{record_id}"` on every field, and
branding meant overriding `--zv-*` variables in custom CSS — exactly
what the framework promises users never need.

Constraint: additive only on the frozen v1 API; existing apps render
identical trees; JS+CSS ≤ 120 KiB gzip; the Inbox builder stays
≤ 60 logical UI lines.

## Decision

**Key helpers — scope + derivation, no new identity model.**

- `page.key_scope(*parts)` is a context manager: every explicit
  `key=` built inside is prefixed with the slugified parts joined by
  `--` (`key_scope("p1")` + `key="edit"` → id `key-p1--edit`).
  Scopes nest. Parts are slugified so real record ids (spaces,
  punctuation) are safe; a part with no letters/digits raises.
- Inside a **keyed form**, an unkeyed field (any input, including
  `file_upload`) or submit button derives its key from the form's
  effective key plus a slug of its label
  (`p1--edit--project-name`). Explicit `key=` always wins; an
  unkeyed form keeps positional fields exactly as before.
- Rejected alternatives: a `page.keyed(...)` string helper (saves
  nothing over an f-string), and deriving keys for *all* unkeyed
  inputs from labels (label edits would silently move drafts
  everywhere; scoping derivation to keyed forms makes the opt-in
  explicit and the identity stable per record).
- Trade-off, documented: renaming a field label inside a keyed form
  changes its derived identity and orphans its draft — the same
  class of change as renaming a manual key. Duplicate labels in one
  keyed form raise the existing duplicate-key error.

**Typed design tokens — `ui.Design`, contrast-checked derivation.**

- `App(design=ui.Design(accent=..., accent_dark=..., radius=...,
  density=...))`. `App(theme=...)` keeps its frozen meaning
  (system/light/dark); branding is a separate typed value.
- The accent family (hover, soft, on-accent, focus ring) is derived
  deterministically in Python for both themes — the dark accent is
  the brand colour lightened until it passes, unless `accent_dark`
  is given — and checked at construction: button label and badge
  text ≥ 4.5:1, focus ring ≥ 3:1 (WCAG 2.2 AA). A failing colour
  raises `ValueError` with the measured ratios. Radius
  (sharp/rounded/pill) and density (compact 36 px / comfortable
  40 px / touch 44 px control height) map to the existing tokens.
- Tokens travel on the tree (`tree["design"]`, per theme) and the
  frontend applies them as inline `--zv-*` custom properties,
  re-applying on theme toggle so both families stay coherent. The
  differ falls back to a full tree if design tokens change. The
  frontend honours only `--zv-` names with plain values.
- `Design()` / no design renders byte-identical trees to before.

**Patterns catalog + support matrix (docs, not code).**

- `docs/PATTERNS.md`: copy-paste recipes — master/detail record
  editor, form with error summary + dirty indicator, streaming
  chat, auth-gated app, desktop app, one-change branding — each
  tied to a runnable example.
- `docs/SUPPORT.md`: Python 3.10–3.14 (CI matrix), browser and
  desktop status stated as actually verified (desktop window
  **unverified** on any OS — spike, not support), consolidated
  honest limitations.
- The gallery now brands itself via `ui.Design` and shows the
  record-form pattern, so both M4 features are visible in one page.

## Consequences

- Inbox field boilerplate is gone; drafts remain per-record
  (integration-tested). Element ids in the Inbox changed
  (`key-name-p2` → `key-p2--edit--project-name`) — an example, not
  an API; user apps with manual keys are unaffected.
- A brand colour that cannot meet AA contrast is now a startup
  error, not a silent accessibility regression. Some vivid colours
  (yellows, light greens) will be refused as accents; that is the
  intended behaviour, and the error says by how much.
- Remaining M4 items, explicitly not in this slice: external
  developer trials (cannot be done by the builders), a versioned
  public-contract statement beyond the existing API freeze, and
  component-order-B gaps (radio group, switch, menu, …) from the
  master plan §4.
