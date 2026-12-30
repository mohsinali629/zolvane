# 0021. Studio phase 2: nested containers and undo/redo

- **Status:** Accepted
- **Date:** 2026-12-31

## Context

ADR 0019's Studio spike proved the builder can be dogfooded on the
public API, with two named gaps at the top of the full-Studio list:
the design model was a flat list (no nested containers or layout
editing — the biggest missing piece), and there was no undo. Phase 2
closes exactly those two, under the same constraints: Studio stays an
example app on the public API, no new runtime dependencies, and —
again — no frontend changes were needed.

## Decision

**The design model is a tree.** Container components (`card`, `row`,
`column`, `grid`) carry a recursive `children` list; every builder
operation (add, move, duplicate, delete, property edit, key
sanitising) works at any depth, and key uniqueness is enforced across
the whole tree. Nesting is capped at 8 levels (`MAX_DEPTH`) in the
builder, the indent operation (subtree height included) and JSON
loading, so hostile input cannot recurse without bound and the canvas
stays readable.

**Canvas UX without drag-and-drop.** The canvas list flattens the tree
pre-order with a `↳` indent prefix per level. Palette clicks add into
the selected container, or as a sibling of a selected leaf inside its
parent, or at the top level; the palette states the current target in
words and a switch forces top-level adds. The single action row gains
Indent (move into the container directly above) and Outdent (move out,
landing after the container) beside Move up/down (within the parent),
Duplicate (whole subtree, fresh uids, keys uniquified) and Delete
(whole subtree). Accessible names stay unique — one action row, not
buttons per canvas row.

**Undo/redo is snapshot history.** Before each canvas mutation that
actually changes the design (add, move, indent, outdent, duplicate,
delete, property edit, design load), the page records a deep-copied
`(design, selection)` snapshot; no-op mutations record nothing and
keep redo intact, a real mutation clears redo, and both stacks cap at
50 entries with the oldest dropped. Undo/redo restore the snapshot's
selection when that component still exists, else clear it — selection
never dangles. Buttons only: the public API has no keyboard-shortcut
hook, so Ctrl+Z is not faked. The app-title field is not a canvas
mutation and is not undoable.

**Export and preview recurse identically.** Containers generate
`with page.card("Title"):` / `row` / `column` / `grid(columns=N)`
blocks with correct indentation (empty containers export `pass`);
handler stubs nest at the right depth, and long literals split into
implicit concatenation so deep nesting still exports ruff-clean code
within the line limit. The preview renders the same recursion, and
the node-for-node preview↔export round-trip tests now cover nested,
empty-container and hostile-string-inside-container designs.

**Design JSON is version 2, version 1 still loads.** Containers
serialise `children` recursively. Loading validates recursively:
unknown types, wrong-typed props, children on a non-container,
non-list children, depth past 8 and total node count past 500 (nested
nodes count) are rejected with readable errors; keys are sanitised
and uniquified across the tree. Flat version-1 designs from the spike
load unchanged and re-save as version 2.

## Consequences

- The dogfood answer holds at phase-2 scope: nested layout editing
  and undo needed no privileged APIs and no frontend work. The
  remaining Studio gaps are the ones that may genuinely need more:
  drag-and-drop, file persistence/project structure, handler editing,
  the remaining components (table, chart, form, modal, tabs, menu,
  upload, streaming), multi-page designs, and the graduation decision
  (`zolvane studio` command vs example). None is claimed here.
- Snapshot undo trades memory for simplicity: at most 50 deep copies
  of a design capped at 500 nodes, per session, in process memory —
  consistent with the framework's session model.
- Fifteen palette components now (eleven leaves, four containers).
  Container methods accept no `key=` in the frozen v1 API, so Studio
  offers none for them, same as display components in the spike.
