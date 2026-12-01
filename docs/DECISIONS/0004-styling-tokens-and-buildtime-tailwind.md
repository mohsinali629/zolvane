# 0004. Styling: CSS-variable design tokens; Tailwind build-time only

- **Status:** Accepted
- **Date:** 2026-12-01

## Context

A core product promise is that standard UI looks good by default and
that app authors are never forced to write utility classes or learn a CSS
framework. NiceGUI exposes Tailwind classes to Python authors; several
frameworks load styling from CDNs, which the product brief forbids for
production.

## Decision

All theming is driven by CSS custom properties (design tokens, `--zv-*`)
with light/dark themes switched via `[data-theme]`. Components consume
tokens, never hard-coded colours. Tailwind, where used at all, is an
internal framework build-time tool only: its output is compiled CSS shipped
in the wheel. Zolvane does not advertise "full Tailwind compatibility", and
the Tailwind Play CDN is never used.

## Consequences

- Apps re-theme by overriding variables — a documented, stable API.
- No CDN dependency in production; assets are self-hosted in the wheel.
- Token discipline must be enforced in code review for every component.

## Alternatives considered

- Exposing Tailwind classes to Python authors: rejected — violates the
  "no Tailwind knowledge required" product constraint.
- Runtime CSS-in-JS: rejected — runtime cost and complexity for theming that
  CSS variables solve natively.
- Plain hand-written CSS with no token system: rejected — inconsistent
  theming and no dark-mode story.
