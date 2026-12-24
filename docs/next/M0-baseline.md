# M0-lite baseline — new evidence only

**Date:** 25 December 2026
**Base:** remote head `e30fe90` + maintainer's `ci.yml` upload (CI 10/10
green). Local tree is plain files, not a git checkout. This baseline
was pushed at `4793c83` (M0-lite + docs truthfulness fixes); nothing
was published. No framework APIs were added and no `src/` or
`frontend/` behaviour was changed in this milestone.

**Environment:** Linux x86_64 (shared sandbox, 4 CPUs visible),
Python 3.12.3, Node v24.22.1, npm 10.9.4. **No local browser** —
screenshots at 390/1280 px, paint timing, and screen-reader checks are
**unavailable in this environment** and were not faked; they belong to
the CI Playwright job or a reviewer machine with a browser.

## Cited prior evidence (not re-proved here)

As of 12 December 2026 (Batch A close): pytest 286 passed + 7 skipped
on Python 3.10.22 / 3.12.3 / 3.14.10, coverage 91.10% (90% gate),
packaging suite 7 passed, vitest 49 passed, zero warnings, wheel
141,490 B, CI 10/10 green including Python 3.14, browser smoke and
Docker. 0.1.0b1 is on TestPyPI; 0.1.0b2 is built/verified with
publishing held by the maintainer; nothing is on real PyPI.

## What M0-lite added

| Artifact | Purpose |
| --- | --- |
| `examples/project_inbox.py` | Smallest Project Inbox on today's public API only |
| `tests/integration/test_project_inbox.py` | Behaviour tests (search/empty, select, validation, save, delayed save, isolation) |
| `benchmarks/cost_fixtures.py` | 322/3,000-node patch costs + 1,000-chunk stream cost |
| `benchmarks/log_exposure_check.py` | Synthetic-ID log-exposure measurement |
| `docs/next/M0-baseline.md` | This record |

Exact commands (repository root, dev environment):

```bash
python -m pytest                       # full suite
python benchmarks/benchmark.py         # existing benchmark
python benchmarks/cost_fixtures.py     # patch/stream fixtures
python benchmarks/log_exposure_check.py
zolvane run examples/project_inbox.py  # the Inbox itself
```

## Project Inbox on today's API

Seeded synthetic records with stable IDs (`p1`–`p4`), session-local
edits, search + select list, detail form with required name
(deterministic `"This field is required"` error), status select,
save + success toast + saved line, empty-results state, and a
repeatable delayed-save fixture (`ZOLVANE_INBOX_SAVE_DELAY` env var,
test-only, defaults to no delay). No external data, no new packages,
no screen-specific CSS, no inline styles, no remote fonts.

**Code size:** 106 lines total (85 non-blank). The page builder
function is 59 physical lines / **47 logical lines** (non-blank,
non-comment); seed data + delayed-save fixture are 13 logical lines;
the rest is docstring, imports and app setup. Against the master
plan's provisional ≤60 logical UI lines: inside budget, with the
workarounds below counted in those 47 lines.

### Ranked gap list — what could not be expressed cleanly

1. **No live search.** `text_input` commits on blur/Enter only; there
   is no per-keystroke or debounced commit option. The search box
   needs a "press Enter" placeholder to be discoverable — the single
   most visible friction in the workflow.
2. **No list/selection semantics.** The record list is a stack of
   secondary buttons. There is no selected state (visual or
   `aria-current`/`aria-pressed`), no listbox pattern, and selection
   is conveyed only by the detail heading appearing below.
3. **No adaptive master/detail layout.** `row`/`grid` collapse on
   narrow screens, but there is no split layout, no narrow-screen
   detail view with Back, and no scroll/focus restoration — all
   impossible to express from Python today.
4. **Draft identity is manual.** Per-record drafts work only because
   field keys embed the record ID (`key=f"name-{id}"`). Nothing
   warns an author who omits this; there is no dirty/unsaved
   indicator, no cancel/reset, and no error summary or focus move
   to the first error.
5. **No Python-visible pending state.** During an async save the
   only feedback is the frontend's busy button while the reply is
   outstanding; app code cannot render a spinner or disable fields
   mid-save (state set before the `await` renders only after the
   handler returns). The delayed-save fixture proves the wait, and
   exposes this gap.
6. **No empty-state or alert component.** Empty results and the
   saved confirmation are plain `page.text` (plus a toast). No
   Python API exists to announce list-count or empty-state changes
   to assistive technology.
7. **Search can hide the selected record** while its detail form
   stays open; the framework offers no help reconciling filter and
   selection state.

## Measured costs (this run, this machine)

Existing benchmark (`benchmarks/benchmark.py`, gallery example, real
server subprocess): session creation mean 1.02 ms (n=20); WebSocket
round-trip protocol 1 mean 0.64 ms, protocol 2 mean 0.57 ms (n=20
each); 50 sessions × 5 clicks = 250 clicks in 0.21 s (1,164.7
clicks/s), click latency mean 8.32 ms / p95 20.51 ms; memory per
session 25,853 B traced (n=100).

Patch fixtures (`benchmarks/cost_fixtures.py`; deterministic trees of
exactly 322 / 3,000 element nodes, page root excluded; reply bytes
via `json.dumps` default separators — the server's own comparison;
diff+serialize = median of 50 runs):

| Tree | Change | Ops | Tree reply | Patch reply | Patch % | Diff+serialize |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| 322 nodes | one text change | 1 | 25,530 B (gzip 1,876) | 140 B (gzip 129) | 0.55% | ~0.68 ms |
| 322 nodes | mixed batch¹ | 17 | 23,882 B (gzip 1,850) | 1,467 B (gzip 290) | 6.14% | ~0.67 ms |
| 3,000 nodes | one text change | 1 | 241,911 B (gzip 14,408) | 141 B (gzip 130) | 0.06% | ~6.5 ms |
| 3,000 nodes | mixed batch¹ | 17 | 240,264 B (gzip 14,380) | 1,470 B (gzip 291) | 0.61% | ~6.5–7.0 ms |

¹ 10 text updates + 5 badge updates + 3 inserts + 3 removes (the
removes take out whole 7-node cards, so the mixed-batch tree is
slightly smaller than the base tree).

Reading: patch payloads are tiny as designed, but **server-side diff
cost grows with tree size** (~6.5 ms at 3,000 nodes before any
browser work) because the differ walks the whole tree on every
event. Browser-side patch application (including the current
JSON-clone in `patch.ts`) is not measured here — no browser.

Stream fixture (1,000 chunks × 4-byte ASCII, 4,000 B final text;
frames built byte-for-byte as the server builds them today —
`event: stream` + `json.dumps({"key", "chunk", "text"})`):

- **Current format, actual SSE frame bytes: 2,068,000 B**
  (+ 25 B refresh frame).
- Delta **model** (same framing, `seq` instead of accumulated
  `text`): 65,893 B — 3.2% of current. A model, not a measurement
  of shipped code.
- Master-plan payload arithmetic reproduced exactly: 2,041,000 B vs
  38,893 B (compact JSON, no SSE framing).

Built frontend assets (`frontend/dist`, present in this checkout):
JS 245,514 B raw / 75,927 B gzip; CSS 13,190 B / 2,814 B gzip;
`index.html` 857 B / 494 B; `theme-init.js` 1,376 B / 751 B.
Initial JS+CSS+`theme-init.js` ≈ 77.6 KiB gzip
(75,927 + 2,814 + 751 = 79,492 B) — inside the master plan's
provisional ≤120 KiB budget.

## Log-exposure findings (confirmed)

`benchmarks/log_exposure_check.py` started the real CLI server and
made browser-shaped requests with the throwaway test session's real
ID and with a never-issued synthetic ID. **Every ID-bearing route
prints the full session ID in uvicorn's default access log**
(`cli.py` sets no `access_log` option):

```
INFO: 127.0.0.1:PORT - "GET /api/sessions/<SESSION_ID>/tree HTTP/1.1" 200 OK
INFO: 127.0.0.1:PORT - "POST /api/sessions/<SESSION_ID>/upload HTTP/1.1" 400 Bad Request
INFO: 127.0.0.1:PORT - "GET /api/sessions/<SESSION_ID>/events HTTP/1.1" 200 OK
INFO: 127.0.0.1:PORT - "WebSocket /ws/<SESSION_ID>" [accepted]
```

The synthetic ID likewise appeared in 3 log lines (tree 404, events
404, WebSocket accepted-then-error — note the handshake is accepted
before the session check rejects it). Session creation itself does
not log the ID (it travels in the response body), and no app-logger
line contained an ID. Since session IDs are bearer credentials,
anyone with log access (including a reverse proxy's logs, which
this check cannot see) holds live session credentials. This is the
M1b fix target; the check script's counts should go to zero.

## Tabs accessibility audit (current state, verified in source)

Renderer: `frontend/src/renderer.tsx` `TabGroupNode`; server sends
active tab content only (inactive children sink-built, not rendered).

Present: `role="tablist"`, header `<button role="tab">` with
`aria-selected`, one `role="tabpanel"` holding the active tab's
children, `:focus-visible` outline on tab headers, native
Enter/Space/click activation.

Missing (the M1a scope):

- **No arrow-key navigation** — no `ArrowLeft`/`ArrowRight`/`Home`/
  `End` handling anywhere in the frontend; every tab header is its
  own Tab stop (no roving `tabIndex`), so keyboard users tab
  through every header.
- **No tab↔panel association** — tab buttons and the panel have no
  DOM `id`s, no `aria-controls`, no `aria-labelledby`; the tablist
  has no accessible name (`aria-label`).
- **Single reused panel** — inactive panels don't exist in the DOM,
  so associations for inactive tabs cannot resolve without hidden
  panel shells.
- **Focus behaviour unverified** — selection is a server round-trip;
  whether focus reliably stays on the activated header after the
  reply (including delayed replies) is not covered by tests and
  cannot be checked here without a browser. The one existing
  frontend tab test (`phase4.test.tsx`) covers headers, active
  content and click dispatch only.

## Verification of this milestone

- `pytest`: **292 passed, 7 skipped** (286 prior + 5 new Inbox
  behaviour tests + 1 new example render test; the 7 skips are the
  gated packaging tests, not run here).
- `ruff check src tests examples benchmarks`: clean.
  `ruff format --check src tests examples benchmarks`: clean.
  `mypy src`: clean (7 source files).
- Not run: packaging suite (gated), vitest (no frontend change),
  browser/Docker (CI), screenshots/paint (no local browser).

## Three ranked improvement tickets

1. **M1b — stop logging session credentials.** Redact session IDs
   from access logs (route templates + status + safe correlation
   ID), document the reverse-proxy boundary. Evidence:
   `log_exposure_check.py` counts above. Security before visuals.
2. **M1a — accessible tabs.** Roving tab stop, arrow/Home/End focus
   movement with manual Enter/Space activation, stable tab/panel
   IDs with `aria-controls`/`aria-labelledby`, named tablist,
   hidden panel shells, focus preserved across delayed replies.
   Evidence: audit above.
3. **Sequenced stream deltas (M2).** Negotiate delta delivery with
   snapshot recovery; measured current cost 2,068,000 B vs 65,893 B
   delta model for a 4,000 B answer. Largest measured byte saving
   in the baseline; needs the protocol-negotiation design, so it
   follows M1 rather than jumping it.
