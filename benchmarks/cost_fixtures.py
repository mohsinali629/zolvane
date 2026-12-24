"""M0-lite cost fixtures — patch and stream payload costs, measured.

Development-only, deterministic, no network. Two fixture families:

1. **Tree patch costs** at exactly 322 and 3,000 element nodes
   (page root excluded from the count). Each tree is built from a
   repeating 7-node unit (card > heading, text, row > badge+button,
   divider) with sequential ``el-N`` ids, mirroring real render
   output shape. Two changes are measured per size: one changed text
   node, and a mixed batch (10 text updates, 5 badge updates,
   3 inserts, 3 removes). Reported: full-tree reply bytes vs patch
   reply bytes (``json.dumps`` default separators — the same
   comparison the server itself makes when choosing a reply), gzip
   sizes of both, and server-side ``diff_trees`` + serialization
   time (median of repeated runs). Browser-side apply/paint cost is
   NOT measured here — that needs a browser trace.

2. **Stream payload cost** for a deterministic 1,000-chunk stream of
   4-byte ASCII chunks. Frames are built byte-for-byte the way the
   server builds them (``event: stream`` + ``data:`` + ``json.dumps``
   of the frame dict — see ``src/zolvane/server.py`` publish path),
   so byte totals are the actual wire formats, simulated offline
   rather than captured live. Regimes reported: pre-M2b
   one-frame-per-chunk legacy frames (the 2,068,000 B baseline,
   reproducible before-number), M2b step 1 batching with legacy
   frames (50 ms window / 1,024 pending chars — a rapid producer
   flushes on the size bound; a producer slower than the window
   still publishes per chunk), and M2b step 2 sequenced delta frames
   ``{"key", "seq", "chunk"}`` for slow (per-chunk flush) and rapid
   (batched) producers, plus the master plan's compact-JSON
   arithmetic reproduced for reference.

Usage (from the repository root)::

    python benchmarks/cost_fixtures.py
"""

from __future__ import annotations

import copy
import gzip
import json
import statistics
import sys
import time
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "src"))

from zolvane.differ import diff_trees  # noqa: E402
from zolvane.server import (  # noqa: E402
    _STREAM_BATCH_MAX_CHARS,
    _STREAM_BATCH_WINDOW_SECONDS,
)

Node = dict[str, Any]


def build_tree(node_count: int) -> Node:
    """A deterministic tree with exactly ``node_count`` element nodes."""
    counter = 0

    def node(node_type: str, props: dict[str, Any], children: list[Node] | None = None) -> Node:
        nonlocal counter
        element: Node = {"type": node_type, "id": f"el-{counter}", "props": props}
        counter += 1
        if children is not None:
            element["children"] = children
        return element

    children: list[Node] = []
    unit = 0
    while counter + 7 <= node_count:
        children.append(
            node(
                "card",
                {"title": f"Section {unit}"},
                [
                    node("heading", {"text": f"Heading {unit}", "level": 2}),
                    node(
                        "text", {"text": f"Body copy for section {unit}, long enough to be real."}
                    ),
                    node(
                        "row",
                        {},
                        [
                            node("badge", {"text": "Active", "variant": "success"}),
                            node("button", {"label": f"Open {unit}", "variant": "secondary"}),
                        ],
                    ),
                    node("divider", {}),
                ],
            )
        )
        unit += 1
    while counter < node_count:
        children.append(node("text", {"text": f"Filler line {counter}."}))
    assert counter == node_count
    return {"type": "page", "children": children}


def _walk(node: Node) -> list[Node]:
    nodes = [node]
    for child in node.get("children", []):
        nodes.extend(_walk(child))
    return nodes


def one_text_change(tree: Node) -> Node:
    changed = copy.deepcopy(tree)
    texts = [n for n in _walk(changed) if n["type"] == "text"]
    texts[len(texts) // 2]["props"]["text"] = "Updated body copy, one node changed."
    return changed


def mixed_batch(tree: Node) -> Node:
    changed = copy.deepcopy(tree)
    nodes = _walk(changed)
    texts = [n for n in nodes if n["type"] == "text"]
    badges = [n for n in nodes if n["type"] == "badge"]
    for index in range(10):
        texts[index * 3]["props"]["text"] = f"Batch-updated text {index}."
    for index in range(5):
        badges[index]["props"] = {"text": "In review", "variant": "warning"}
    # 3 removes + 3 inserts among the root's children (no reordering).
    changed["children"] = changed["children"][3:]
    for index in range(3):
        changed["children"].append(
            {"type": "text", "id": f"el-new-{index}", "props": {"text": f"Inserted {index}."}}
        )
    return changed


def measure_patch(old: Node, new: Node, repeats: int = 50) -> dict[str, Any]:
    ops = diff_trees(old, new)
    assert ops is not None, "fixture change must be patchable"
    tree_reply = {"type": "tree", "tree": new, "effects": []}
    patch_reply = {"type": "patch", "ops": ops, "effects": []}
    tree_bytes = json.dumps(tree_reply).encode()
    patch_bytes = json.dumps(patch_reply).encode()
    timings = []
    for _ in range(repeats):
        start = time.perf_counter()
        diff_trees(old, new)
        json.dumps({"type": "patch", "ops": ops, "effects": []})
        timings.append(time.perf_counter() - start)
    return {
        "ops": len(ops),
        "tree_bytes": len(tree_bytes),
        "patch_bytes": len(patch_bytes),
        "tree_gzip": len(gzip.compress(tree_bytes)),
        "patch_gzip": len(gzip.compress(patch_bytes)),
        "diff_serialize_median_ms": statistics.median(timings) * 1000,
    }


# M2b step 1 batching bounds, imported from the server (top of
# file) so the measured figure cannot drift from shipped constants.
BATCH_WINDOW_SECONDS = _STREAM_BATCH_WINDOW_SECONDS
BATCH_MAX_CHARS = _STREAM_BATCH_MAX_CHARS


def _frame_bytes(payload: dict[str, Any]) -> int:
    data = json.dumps(payload)
    return len(f"event: stream\ndata: {data}\n\n".encode())


def _legacy_frame_bytes(key: str, seq: int, chunk: str, text: str) -> int:
    return _frame_bytes({"key": key, "seq": seq, "chunk": chunk, "text": text})


def _delta_frame_bytes(key: str, seq: int, chunk: str) -> int:
    return _frame_bytes({"key": key, "seq": seq, "chunk": chunk})


def stream_costs(chunks: int = 1000, chunk: str = "abcd", key: str = "demo") -> dict[str, int]:
    """Frame bytes before/after M2b batching + sequenced deltas.

    Slow producer: chunks spaced beyond the batch window flush one
    frame each — legacy frames carry the accumulated text (the
    quadratic 2,068,000 B baseline), delta frames carry only the
    chunk. Rapid producer: all chunks arrive inside one window, so
    flushes happen on the 1,024-char bound and at the terminal item,
    for both frame formats.
    """
    legacy_slow = 0
    legacy_slow_current = 0
    delta_slow = 0
    accumulated = ""
    for seq in range(1, chunks + 1):
        accumulated += chunk
        # Pre-M2b baseline frames had no seq; current legacy frames do.
        legacy_slow += _frame_bytes({"key": key, "chunk": chunk, "text": accumulated})
        legacy_slow_current += _legacy_frame_bytes(key, seq, chunk, accumulated)
        delta_slow += _delta_frame_bytes(key, seq, chunk)
    legacy_rapid = 0
    delta_rapid = 0
    rapid_frame_count = 0
    pending = ""
    accumulated = ""
    seq = 0
    for _ in range(chunks):
        accumulated += chunk
        pending += chunk
        if len(pending) >= BATCH_MAX_CHARS:
            seq += 1
            legacy_rapid += _legacy_frame_bytes(key, seq, pending, accumulated)
            delta_rapid += _delta_frame_bytes(key, seq, pending)
            rapid_frame_count += 1
            pending = ""
    if pending:  # terminal flush
        seq += 1
        legacy_rapid += _legacy_frame_bytes(key, seq, pending, accumulated)
        delta_rapid += _delta_frame_bytes(key, seq, pending)
        rapid_frame_count += 1
    refresh_data = json.dumps({"key": key, "seq": seq, "length": len(accumulated)})
    refresh = len(f"event: refresh\ndata: {refresh_data}\n\n".encode())
    # Master-plan arithmetic: compact JSON payloads only, no SSE framing.
    plan_current = sum(
        len(
            json.dumps(
                {"key": key, "chunk": chunk, "text": chunk * i}, separators=(",", ":")
            ).encode()
        )
        for i in range(1, chunks + 1)
    )
    plan_delta = sum(
        len(json.dumps({"key": key, "chunk": chunk, "seq": i}, separators=(",", ":")).encode())
        for i in range(1, chunks + 1)
    )
    return {
        "current_frames": legacy_slow,
        "batched_frames": legacy_rapid,
        "batched_frame_count": rapid_frame_count,
        "batched_slow_frames": legacy_slow_current,
        "delta_slow_frames": delta_slow,
        "delta_rapid_frames": delta_rapid,
        "delta_rapid_frame_count": rapid_frame_count,
        "delta_model_frames": delta_slow,
        "refresh_frame": refresh,
        "plan_current_payload": plan_current,
        "plan_delta_payload": plan_delta,
    }


def frontend_asset_costs() -> list[tuple[str, int, int]]:
    """Raw + gzip sizes of the built frontend assets, if present."""
    dist = REPO_ROOT / "frontend" / "dist"
    assets = []
    if dist.is_dir():
        for path in sorted(dist.rglob("*")):
            if path.is_file() and path.suffix in {".js", ".css", ".html"}:
                raw = path.read_bytes()
                assets.append((str(path.relative_to(dist)), len(raw), len(gzip.compress(raw))))
    return assets


def main() -> int:
    print("M0-lite cost fixtures (deterministic; timings from THIS run)\n")
    for size in (322, 3000):
        tree = build_tree(size)
        for label, changed in (
            ("one text change", one_text_change(tree)),
            ("mixed batch (10 text + 5 badge + 3 insert + 3 remove)", mixed_batch(tree)),
        ):
            result = measure_patch(tree, changed)
            ratio = result["patch_bytes"] / result["tree_bytes"] * 100
            print(
                f"{size:,} nodes, {label}: {result['ops']} ops | "
                f"tree reply {result['tree_bytes']:,} B (gzip {result['tree_gzip']:,}) | "
                f"patch reply {result['patch_bytes']:,} B (gzip {result['patch_gzip']:,}) "
                f"= {ratio:.2f}% of tree | "
                f"diff+serialize median {result['diff_serialize_median_ms']:.3f} ms"
            )
    costs = stream_costs()
    print(
        f"\n1,000-chunk stream (4-byte chunks, 4,000 B final text):\n"
        f"  pre-M2b legacy, one frame per chunk: {costs['current_frames']:,} B\n"
        f"  terminal refresh frame (current):    {costs['refresh_frame']} B "
        f"(key/seq/length metadata, rapid-producer seq)\n"
        f"  M2b batched legacy, rapid producer:  {costs['batched_frames']:,} B "
        f"in {costs['batched_frame_count']} frames "
        f"({costs['batched_frames'] / costs['current_frames'] * 100:.2f}% of pre-M2b)\n"
        f"  M2b batched legacy, slow producer:   {costs['batched_slow_frames']:,} B "
        f"(per-chunk flush; batching alone does not help slow streams)\n"
        f"  M2b delta, slow producer:            {costs['delta_slow_frames']:,} B "
        f"in 1,000 frames "
        f"({costs['delta_slow_frames'] / costs['current_frames'] * 100:.1f}% of pre-M2b)\n"
        f"  M2b batched + delta, rapid:          {costs['delta_rapid_frames']:,} B "
        f"in {costs['delta_rapid_frame_count']} frames "
        f"({costs['delta_rapid_frames'] / costs['current_frames'] * 100:.2f}% of pre-M2b)\n"
        f"  master-plan payload arithmetic:      {costs['plan_current_payload']:,} B vs "
        f"{costs['plan_delta_payload']:,} B (compact JSON, no framing)"
    )
    assets = frontend_asset_costs()
    if assets:
        print("\nBuilt frontend assets (frontend/dist):")
        for name, raw, gzipped in assets:
            print(f"  {name}: {raw:,} B raw, {gzipped:,} B gzip")
    else:
        print("\nfrontend/dist not present — asset sizes unavailable in this checkout.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
