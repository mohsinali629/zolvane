# 0002. License: Apache-2.0

- **Status:** Accepted
- **Date:** 2026-12-01

## Context

Zolvane is an open-source framework intended for wide adoption,
including inside companies (internal tools, admin panels). The license must
be permissive, patent-aware, and familiar. Most directly comparable
frameworks (Streamlit, Gradio, Reflex) use Apache-2.0; NiceGUI/Solara/Dash
use MIT; Panel uses BSD-3-Clause.

## Decision

License Zolvane under the Apache License, Version 2.0. The full license
text ships in `LICENSE` at the repository root and is declared in
`pyproject.toml`.

## Consequences

- Users get an express patent grant and patent-retaliation clause, which
  matters for corporate adoption.
- Slightly longer compliance burden than MIT (NOTICE/state-changes clauses),
  accepted as standard for infrastructure projects.

## Alternatives considered

- MIT: simpler, but no express patent grant.
- BSD-3-Clause: comparable permissiveness, less common in this ecosystem and
  no patent grant.
- Copyleft (GPL/AGPL): rejected — would block the internal-tools/commercial
  adoption the framework targets.
