/**
 * M2a patch-apply benchmark — client cost of applying a protocol-2
 * patch, before/after path-copying structural sharing.
 *
 * Development-only, deterministic, no network. Trees mirror
 * benchmarks/cost_fixtures.py: repeating 7-node unit (card > heading,
 * text, row > badge+button, divider), sequential el-N ids, exactly
 * 322 and 3,000 element nodes (page root excluded). Two patches per
 * size: one deep update_props, and a mixed batch (10 text updates,
 * 5 badge updates, 3 inserts, 3 removes). Reported: median apply
 * time over 50 runs after warmup. Node timings, not browser paint —
 * the browser-side render cost is not measured here.
 *
 * Usage (Node >= 22, type stripping):
 *
 *     node benchmarks/patch_apply_bench.ts
 */

import { applyPatch } from "../frontend/src/patch.ts";
import type { PatchOp, UINode, UITree } from "../frontend/src/types.ts";

function buildTree(nodeCount: number): UITree {
  const children: UINode[] = [];
  let next = 0;
  const id = (): string => `el-${next++}`;
  while (next + 7 <= nodeCount) {
    children.push({
      type: "card",
      id: id(),
      props: {},
      children: [
        { type: "heading", id: id(), props: { text: "Project title" } },
        { type: "text", id: id(), props: { text: "Status summary line" } },
        {
          type: "row",
          id: id(),
          props: {},
          children: [
            { type: "badge", id: id(), props: { text: "active" } },
            { type: "button", id: id(), props: { label: "Open" } },
          ],
        },
        { type: "divider", id: id(), props: {} },
      ],
    });
  }
  while (next < nodeCount) {
    children.push({ type: "text", id: id(), props: { text: "filler" } });
  }
  return { type: "page", theme: "system", children };
}

function countNodes(nodes: UINode[]): number {
  let total = 0;
  for (const node of nodes) {
    total += 1 + (node.children ? countNodes(node.children) : 0);
  }
  return total;
}

/** Ids of text nodes (unit offset 2) and badges (offset 4), in order. */
function collectIds(tree: UITree): { texts: string[]; badges: string[] } {
  const texts: string[] = [];
  const badges: string[] = [];
  const walk = (nodes: UINode[]): void => {
    for (const node of nodes) {
      if (node.type === "text") texts.push(node.id);
      if (node.type === "badge") badges.push(node.id);
      if (node.children) walk(node.children);
    }
  };
  walk(tree.children);
  return { texts, badges };
}

function median(values: number[]): number {
  const sorted = [...values].sort((a, b) => a - b);
  return sorted[Math.floor(sorted.length / 2)] as number;
}

function bench(tree: UITree, ops: PatchOp[]): number {
  for (let i = 0; i < 10; i += 1) applyPatch(tree, ops);
  const times: number[] = [];
  for (let i = 0; i < 50; i += 1) {
    const start = performance.now();
    applyPatch(tree, ops);
    times.push(performance.now() - start);
  }
  return median(times);
}

for (const size of [322, 3000]) {
  const tree = buildTree(size);
  const actual = countNodes(tree.children);
  const { texts, badges } = collectIds(tree);
  const deepText = texts[Math.floor(texts.length / 2)] as string;
  const single: PatchOp[] = [
    { op: "update_props", id: deepText, props: { text: "changed" } },
  ];
  const mixed: PatchOp[] = [
    ...texts
      .slice(0, 10)
      .map((id): PatchOp => ({
        op: "update_props",
        id,
        props: { text: "changed" },
      })),
    ...badges
      .slice(0, 5)
      .map((id): PatchOp => ({
        op: "update_props",
        id,
        props: { text: "done" },
      })),
    ...[0, 1, 2].map(
      (i): PatchOp => ({
        op: "insert",
        parent_id: "root",
        index: i,
        node: { type: "text", id: `el-new-${i}`, props: { text: "new" } },
      }),
    ),
    ...texts
      .slice(-3)
      .map((id): PatchOp => ({ op: "remove", id })),
  ];
  console.log(
    `${actual} nodes: single update_props median ${bench(tree, single).toFixed(3)} ms; ` +
      `mixed batch (21 ops) median ${bench(tree, mixed).toFixed(3)} ms`,
  );
}
