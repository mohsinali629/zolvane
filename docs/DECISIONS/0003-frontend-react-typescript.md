# 0003. Frontend stack: React 19 + TypeScript (strict) + Vite

- **Status:** Accepted
- **Date:** 2026-12-01

## Context

The frontend is a generic renderer for server-defined UI trees; it must
support a rich component library, theming, and a large contributor pool.
Candidates evaluated in Mode A included Vue (NiceGUI's base), Svelte
(Gradio's base), and plain web components.

## Decision

Build the frontend with React 19 and TypeScript in strict mode, bundled
with Vite, tested with Vitest. The build output is a static asset bundle
shipped inside the Python wheel; no SSR and no Node at app runtime.

## Consequences

- Largest hiring/contributor pool and component ecosystem of the
  candidates.
- Strict TypeScript catches renderer/protocol mismatches at build time.
- React's licence and ecosystem churn are accepted risks; the renderer is
  deliberately thin so a future swap stays possible.

## Alternatives considered

- Vue 3: excellent, but a smaller pool for this project's contributors and
  NiceGUI already occupies the Vue-based Python-framework niche.
- Svelte: smaller runtime, but a smaller ecosystem for complex component
  libraries.
- Web components only: maximal longevity, too slow to build a rich library
  on for a small team.
