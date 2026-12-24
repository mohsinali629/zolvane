# 0012. M2b sequenced stream delta frames (protocol 3)

- **Status:** Accepted
- **Date:** 2026-12-25

## Context

SSE `stream` frames carried `{key, chunk, text}` with `text` the full
accumulated buffer, so wire cost was quadratic in stream length:
1,000 4-byte chunks cost 2,068,000 B of frames (M0-lite fixture).
M2b step 1 coalesced chunks server-side (50 ms window / 1,024
pending chars), which fixed rapid producers (14,392 B in 4 frames)
but not slow ones: a producer slower than the window still flushed
per chunk, each frame carrying the accumulated text.

Removing `text` naively is unsafe. A client that joins mid-stream,
reconnects after a drop, or misses a frame (bounded SSE queues drop
slow subscribers) cannot reconstruct the buffer from deltas alone,
and appending across a gap would silently corrupt the displayed
text. Tree snapshots racing delta frames can also regress text if
the snapshot was rendered before a delta flushed.

## Decision

- **Protocol 3** negotiates delta frames at session creation
  (`"protocol": 3` = protocol 2 patch replies plus sequenced stream
  deltas). The bundled frontend requests protocol 3 and falls back
  to protocol 2 if an older server rejects it with 400.
  Protocol-1/2 sessions keep legacy full-text frames
  `{key, seq, chunk, text}` (the added `seq` is ignored by older
  frontends), so a cached older frontend against a new server
  degrades to the old behaviour instead of blanking. The one
  bounded mixed-version case is an older frontend restoring a
  session a newer frontend created at protocol 3: it receives delta
  frames it cannot apply (its stream region blanks) until the
  terminal refresh re-fetches the tree. Sessions are per-tab
  (`sessionStorage`), so this needs a frontend downgrade mid-tab.
- **Delta frames** are `{key, seq, chunk}`. `seq` numbers frames
  per stream key from 1, monotonically for the session's life
  across generator runs; `chunk` is the coalesced delta since the
  previous frame (step-1 batching unchanged). One batcher/sequence
  per key is shared by concurrent runs into that key, so every
  frame's chunk is a contiguous buffer segment in publish order.
- **Snapshots carry the baseline.** `stream_output` nodes render
  the *published* buffer prefix with `stream_seq` — the seq whose
  frames account for exactly that text. Chunks still in the batcher
  (at most one 50 ms window) are excluded from snapshots until
  their frame flushes, so a delta always continues snapshot text
  exactly, with no duplication window.
- **Client apply rules:** a delta applies only at
  `seq = baseline + 1`; duplicates/old frames are ignored; a gap,
  unknown key, or missing baseline applies nothing and triggers a
  tree resync (`GET /tree` now re-renders, so the snapshot is
  authoritative). Snapshot reconciliation never regresses text a
  delta already delivered. SSE reconnects and first-open with a
  stream node present also resync. Legacy full-text frames set the
  text directly; a delta arriving after legacy mode is ignored
  until a sequenced snapshot/refresh resyncs — never guessed.
- **Terminal metadata, not full text or hash.** The `refresh` (and
  stream `error`) event carries `{key, seq, length}`: the published
  sequence and text length. The tree re-fetch refresh already
  triggers is the authoritative resync; seq/length let the client
  prove the snapshot caught up. Full text would reintroduce the
  quadratic cost at completion for long streams, and a hash would
  false-mismatch whenever a concurrent run into the same key
  appends before the fetch lands.

## Consequences

- Measured (`benchmarks/cost_fixtures.py`, 1,000 × 4 B chunks, exact
  wire format simulated offline): slow producer 2,068,000 B →
  **65,893 B** (1,000 delta frames, matching the M0 delta model);
  rapid producer batched + delta **4,240 B in 4 frames**. Legacy
  batched rapid is now 14,432 B (the added `seq` field).
- No public Python API change. `stream_output` nodes gain a
  `stream_seq` prop; `page.stream_output(...)` still returns the
  full buffer including pending chunks.
- A snapshot can lag the buffer by one batch window (≤50 ms) for
  pending chunks; their delta frame follows immediately.
- Correctness is proven by unit/integration tests on both sides
  (seq assignment, batching interaction, terminal/error/cap/cancel,
  gap/duplicate/unknown/legacy handling, snapshot reconciliation).
  No browser check was run in the build environment; independent
  Chromium review remains the browser proof.
