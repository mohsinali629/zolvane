# Performance — measured, not estimated

_Last updated: 2026-12-04 (Phase 6). Every figure below was produced
by running `benchmarks/benchmark.py` in the development environment
on the date above. Nothing here is extrapolated or estimated; if a
number is not in this file, we have not measured it._

## How to reproduce

```bash
pip install -e ".[dev]"
python benchmarks/benchmark.py            # defaults: 20 creations,
                                          # 20 round-trips/protocol,
                                          # 50 sessions x 5 clicks,
                                          # 100 memory sessions
```

The script boots a real `zolvane run` subprocess on
`examples/gallery.py` (the largest example page) and measures over
real loopback HTTP/WebSocket traffic. CI runs the same script with
tiny parameters as a smoke test only — it asserts that the benchmark
completes, never that timings meet a threshold (shared runners make
timing assertions flaky and meaningless).

## Environment

- Development sandbox VM: Linux (Ubuntu, kernel 7.0.0-44-generic),
  x86-64, **4 shared vCPUs**, ~8 GB RAM visible. This is a *shared,
  throttled* sandbox, not dedicated hardware — absolute numbers will
  differ (likely improve) on a real server, and are quoted to give
  orders of magnitude, not guarantees.
- Python 3.12.3, Node v24.22.1 (frontend build only; not involved in
  serving).
- All traffic is loopback (127.0.0.1): no network latency is included.
  Browser rendering time is **not** measured (no browser is available
  in this environment).

## Results — two full runs, 2026-12-04

| Measurement | Run 1 | Run 2 |
| --- | --- | --- |
| Session creation (n=20), mean | 1.83 ms | 1.91 ms |
| Session creation, median / p95 | 1.71 / 2.07 ms | 1.79 / 2.32 ms |
| WS round-trip, protocol 1 (n=20), mean | 1.09 ms | 1.00 ms |
| WS round-trip, protocol 1, median / p95 | 1.06 / 1.28 ms | 0.96 / 1.22 ms |
| WS round-trip, protocol 2 (n=20), mean | 0.99 ms | 1.13 ms |
| WS round-trip, protocol 2, median / p95 | 0.97 / 1.17 ms | 1.03 / 1.48 ms |
| Concurrent load: 50 sessions × 5 clicks | 250 clicks in 0.39 s (**636 clicks/s**) | 250 clicks in 0.42 s (**601 clicks/s**) |
| Concurrent click latency (n=250), mean | 19.70 ms | 17.77 ms |
| Concurrent click latency, median / p95 | 14.81 / 48.56 ms | 13.39 / 52.20 ms |
| Memory per session (gallery, tracemalloc, n=100) | 25,786 bytes (25.2 KiB) | 25,699 bytes (25.1 KiB) |

## Reading the numbers

- **A single user's interaction is ~1 ms server-side.** Session
  creation (which includes a full page render) is under 2 ms; a
  WebSocket event round-trip — handler, full re-render, reply — is
  ~1 ms for the gallery page on this hardware.
- **Protocol 2 is not a latency feature.** Its round-trips measure
  the same as protocol 1 (the server re-renders either way); its win
  is payload size — 110 B vs 31,364 B for a one-text change on a
  322-node tree (Phase 4 measurement, enforced by a test). Anyone
  quoting protocol 2 as "faster" beyond bandwidth is overselling it.
- **Concurrency is bounded by the single event loop + GIL.** With 50
  sessions clicking in parallel, mean click latency rises to
  ~18–20 ms and throughput tops out around 600 clicks/s on this
  shared sandbox. That is the honest cost of the single-worker,
  re-render-everything model: excellent for the dashboards, internal
  tools and classrooms Zolvane targets; not a high-frequency trading
  frontend. CPU-bound handlers in app code will dominate these
  numbers quickly.
- **Memory per session ≈ 25 KiB of traced Python allocations** for
  the gallery page (state, current tree, handler/input registries),
  measured with `tracemalloc` — warmup session excluded, 100-session
  average. This excludes interpreter baseline, per-connection ASGI
  buffers and browser memory; it is the *state* cost of one session.
  At the default `max_sessions=1000` cap, session state for
  gallery-sized pages is on the order of 25 MB — the cap, not
  memory, is what binds first for typical pages. Uploads and stream
  buffers are extra and separately capped (ADR 0009).

## Client patch-apply cost (M2a, 2026-12-25)

Applying a protocol-2 patch in the browser used to deep-clone the
whole UI tree (`JSON.parse(JSON.stringify(...))`) before applying
ops, so even a 140-byte patch paid a full-tree clone and every node
lost reference identity. M2a made application path-copying: only
ancestors of changed nodes are copied. Measured with
`benchmarks/patch_apply_bench.ts` (Node v24.22.1, same sandbox,
median of 50 runs; trees mirror `benchmarks/cost_fixtures.py`). The
bench measures both implementations — the pre-M2a clone-based
`applyPatch` is inlined in it as a reference — so both columns
reproduce from the current tree. Ranges below span three bench runs
on 2026-12-25; this is a shared sandbox, so absolute values move
with machine load, most visibly in the sub-0.1 ms cells. Node
timings, not browser paint:

| Tree | Patch | Before (clone) | After (path-copy) |
| --- | --- | --- | --- |
| 322 nodes | single `update_props` | 0.21–0.23 ms | 0.004–0.013 ms |
| 322 nodes | mixed batch, 21 ops | 0.22–0.23 ms | 0.019–0.036 ms |
| 3,000 nodes | single `update_props` | 2.07–2.10 ms | ~0.013 ms |
| 3,000 nodes | mixed batch, 21 ops | 2.16–2.26 ms | 0.16–0.18 ms |

The remaining cost is the per-op depth-first search for the target
id, still linear in tree size; the copy itself is now proportional
to the changed paths. Reproduce: `node benchmarks/patch_apply_bench.ts`
(prints before and after for both tree sizes).

## Stream frame cost (M2b, 2026-12-25)

Legacy SSE `stream` frames carried `{key, chunk, text}` with `text`
the full accumulated buffer, so one frame per yielded chunk made
wire cost quadratic in stream length: the M0-lite fixture measured
**2,068,000 B** of frames for 1,000 4-byte chunks (4,000 B final
text). M2b step 1 coalesces chunks server-side — one frame per
50 ms window (fixed from the first pending chunk, ~20 frames/s per
stream) or 1,024 pending characters, whichever first; terminal
events flush immediately. M2b step 2 (ADR 0012) adds sequenced
delta frames `{key, seq, chunk}` for protocol-3 sessions, removing
the accumulated `text` entirely; snapshots carry the published
prefix + `stream_seq`, and gaps resync from the tree. Same fixture,
simulated offline in the exact wire formats
(`benchmarks/cost_fixtures.py`, deterministic):

| Producer | Frames | Wire bytes |
| --- | --- | --- |
| Pre-M2b legacy, one frame per chunk | 1,000 | 2,068,000 B |
| Batched legacy, rapid producer | 4 | 14,432 B (0.70%) |
| Batched legacy, slower than the window | 1,000 | 2,079,893 B |
| Delta, slower than the window | 1,000 | 65,893 B (3.2%) |
| Batched + delta, rapid producer | 4 | 4,240 B (0.21%) |

The slow-producer delta row is the step-2 win: chunks spaced beyond
50 ms still flush individually, but each frame now carries only its
chunk, so cost is linear in stream length. (Batched legacy rapid
was 14,392 B at step 1; legacy frames now also carry `seq`.) Added
latency for a slow stream is at most one 50 ms window. Reproduce:
`python benchmarks/cost_fixtures.py`.
