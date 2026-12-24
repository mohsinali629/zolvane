/**
 * applyPatch / applyStreamText tests (protocol 2, Phase 4): every op
 * kind, nested children, root-level inserts, and the guarantee that the
 * input tree is not mutated.
 */
import { describe, expect, it } from "vitest";
import {
  applyPatch,
  applyStreamFrame,
  applyStreamText,
  createStreamSyncState,
  findNodeById,
  isStreamDesynced,
  noteStreamTerminal,
  parseStreamFrame,
  reconcileStreamTree,
} from "./patch";
import type { PatchOp, UINode, UITree } from "./types";

const baseTree: UITree = {
  type: "page",
  theme: "system",
  children: [
    { type: "heading", id: "el-0", props: { text: "Counter" } },
    { type: "text", id: "el-1", props: { text: "Count: 0" } },
    {
      type: "card",
      id: "el-2",
      props: {},
      children: [
        { type: "text", id: "el-3", props: { text: "inside" } },
        { type: "button", id: "el-4", props: { label: "Go" } },
      ],
    },
  ],
};

describe("applyPatch", () => {
  it("update_props merges only the given props", () => {
    const ops: PatchOp[] = [
      { op: "update_props", id: "el-1", props: { text: "Count: 1" } },
    ];
    const next = applyPatch(baseTree, ops);
    expect(findNodeById(next, "el-1")?.props.text).toBe("Count: 1");
    expect(findNodeById(next, "el-0")?.props.text).toBe("Counter");
  });

  it("update_props reaches nested children", () => {
    const next = applyPatch(baseTree, [
      { op: "update_props", id: "el-3", props: { text: "changed" } },
    ]);
    expect(findNodeById(next, "el-3")?.props.text).toBe("changed");
  });

  it("replace swaps the whole node", () => {
    const replacement = {
      type: "heading",
      id: "el-1",
      props: { text: "Now a heading" },
    };
    const next = applyPatch(baseTree, [
      { op: "replace", id: "el-1", node: replacement },
    ]);
    expect(findNodeById(next, "el-1")?.type).toBe("heading");
    expect(next.children.map((child) => child.id)).toEqual([
      "el-0",
      "el-1",
      "el-2",
    ]);
    expect(findNodeById(next, "el-1")).toEqual(replacement);
  });

  it("insert adds a child under a parent and at the root", () => {
    const nested = { type: "text", id: "el-5", props: { text: "new inside" } };
    const atRoot = { type: "text", id: "el-6", props: { text: "new at root" } };
    const next = applyPatch(baseTree, [
      { op: "insert", parent_id: "el-2", index: 1, node: nested },
      { op: "insert", parent_id: "root", index: 0, node: atRoot },
    ]);
    expect(next.children[0]?.id).toBe("el-6");
    const card = findNodeById(next, "el-2");
    expect(card?.children?.map((child) => child.id)).toEqual([
      "el-3",
      "el-5",
      "el-4",
    ]);
  });

  it("remove deletes a nested node", () => {
    const next = applyPatch(baseTree, [{ op: "remove", id: "el-4" }]);
    expect(findNodeById(next, "el-4")).toBeNull();
    const card = findNodeById(next, "el-2");
    expect(card?.children?.map((child) => child.id)).toEqual(["el-3"]);
  });

  it("applies a sequence of ops in order", () => {
    const next = applyPatch(baseTree, [
      { op: "remove", id: "el-1" },
      {
        op: "insert",
        parent_id: "root",
        index: 1,
        node: { type: "text", id: "el-7", props: { text: "inserted" } },
      },
      {
        op: "update_props",
        id: "el-7",
        props: { text: "inserted then updated" },
      },
    ]);
    expect(next.children.map((child) => child.id)).toEqual([
      "el-0",
      "el-7",
      "el-2",
    ]);
    expect(findNodeById(next, "el-7")?.props.text).toBe(
      "inserted then updated",
    );
  });

  it("does not mutate the input tree", () => {
    const snapshot = JSON.parse(JSON.stringify(baseTree)) as UITree;
    applyPatch(baseTree, [{ op: "remove", id: "el-1" }]);
    expect(baseTree).toEqual(snapshot);
  });

  it("ignores ops for unknown ids instead of crashing", () => {
    const next = applyPatch(baseTree, [
      { op: "update_props", id: "el-999", props: { text: "ghost" } },
      { op: "remove", id: "el-999" },
    ]);
    expect(next.children).toHaveLength(3);
  });
});

describe("applyStreamText", () => {
  it("sets the text of the matching stream_output node only", () => {
    const tree: UITree = {
      type: "page",
      children: [
        {
          type: "stream_output",
          id: "el-0",
          props: { stream_key: "a", text: "" },
        },
        {
          type: "stream_output",
          id: "el-1",
          props: { stream_key: "b", text: "keep" },
        },
      ],
    };
    const next = applyStreamText(tree, "a", "streamed text");
    expect(findNodeById(next, "el-0")?.props.text).toBe("streamed text");
    expect(findNodeById(next, "el-1")?.props.text).toBe("keep");
    expect(findNodeById(tree, "el-0")?.props.text).toBe("");
  });
});

describe("path-copying structural sharing (M2a)", () => {
  it("keeps untouched subtrees reference-identical on update_props", () => {
    const next = applyPatch(baseTree, [
      { op: "update_props", id: "el-3", props: { text: "changed" } },
    ]);
    expect(next).not.toBe(baseTree);
    // Siblings of the changed path are the very same objects.
    expect(next.children[0]).toBe(baseTree.children[0]);
    expect(next.children[1]).toBe(baseTree.children[1]);
    const card = next.children[2] as UINode;
    const oldCard = baseTree.children[2] as UINode;
    expect(card).not.toBe(oldCard);
    expect(card.children?.[0]).not.toBe(oldCard.children?.[0]);
    expect(card.children?.[1]).toBe(oldCard.children?.[1]);
  });

  it("keeps untouched subtrees identical on insert/remove/replace", () => {
    const inserted = applyPatch(baseTree, [
      {
        op: "insert",
        parent_id: "el-2",
        index: 0,
        node: { type: "text", id: "el-5", props: { text: "new" } },
      },
    ]);
    expect(inserted.children[0]).toBe(baseTree.children[0]);
    expect(inserted.children[2]?.children?.[1]).toBe(
      baseTree.children[2]?.children?.[0],
    );

    const removed = applyPatch(baseTree, [{ op: "remove", id: "el-1" }]);
    expect(removed.children[0]).toBe(baseTree.children[0]);
    expect(removed.children[1]).toBe(baseTree.children[2]);

    const replaced = applyPatch(baseTree, [
      {
        op: "replace",
        id: "el-1",
        node: { type: "heading", id: "el-1", props: { text: "H" } },
      },
    ]);
    expect(replaced.children[0]).toBe(baseTree.children[0]);
    expect(replaced.children[2]).toBe(baseTree.children[2]);
  });

  it("returns the input tree itself when nothing changes", () => {
    expect(applyPatch(baseTree, [])).toBe(baseTree);
    expect(
      applyPatch(baseTree, [
        { op: "update_props", id: "el-999", props: { text: "ghost" } },
        { op: "remove", id: "el-999" },
        {
          op: "insert",
          parent_id: "el-999",
          index: 0,
          node: { type: "text", id: "el-5", props: {} },
        },
      ]),
    ).toBe(baseTree);
    expect(applyStreamText(baseTree, "no-such-key", "x")).toBe(baseTree);
  });

  it("insert into a childless parent is a no-op, as before", () => {
    const next = applyPatch(baseTree, [
      {
        op: "insert",
        parent_id: "el-0",
        index: 0,
        node: { type: "text", id: "el-5", props: {} },
      },
    ]);
    expect(next).toBe(baseTree);
  });

  it("a malformed op throws and leaves the input tree untouched", () => {
    const snapshot = JSON.parse(JSON.stringify(baseTree)) as UITree;
    const malformed = [
      { op: "update_props", id: "el-1", props: { text: "ok" } },
      // props missing: spreading undefined is fine, so use a null op
      // entry, which throws when its kind is read.
      null,
    ] as unknown as PatchOp[];
    expect(() => applyPatch(baseTree, malformed)).toThrow();
    expect(baseTree).toEqual(snapshot);
    expect(baseTree.children[1]?.props.text).toBe("Count: 0");
  });

  it("ignores an unknown op kind, preserving identity", () => {
    // A newer server may send op kinds this cached frontend predates;
    // mixed versions must degrade, not crash (pre-M2a behaviour).
    const ops = [{ op: "future_op" }] as unknown as PatchOp[];
    expect(applyPatch(baseTree, ops)).toBe(baseTree);
  });

  it("unknown op before a valid op still applies the valid op", () => {
    const ops = [
      { op: "future_op" },
      { op: "update_props", id: "el-1", props: { text: "Count: 1" } },
    ] as unknown as PatchOp[];
    const next = applyPatch(baseTree, ops);
    expect(findNodeById(next, "el-1")?.props.text).toBe("Count: 1");
    expect(next.children[0]).toBe(baseTree.children[0]);
  });

  it("unknown op after a valid op keeps the valid result", () => {
    const ops = [
      { op: "update_props", id: "el-1", props: { text: "Count: 1" } },
      { op: "future_op" },
    ] as unknown as PatchOp[];
    const next = applyPatch(baseTree, ops);
    expect(findNodeById(next, "el-1")?.props.text).toBe("Count: 1");
    expect(next.children[0]).toBe(baseTree.children[0]);
  });

  it("applyStreamText copies only the path to the stream node", () => {
    const tree: UITree = {
      type: "page",
      children: [
        { type: "text", id: "el-0", props: { text: "keep" } },
        {
          type: "card",
          id: "el-1",
          props: {},
          children: [
            {
              type: "stream_output",
              id: "el-2",
              props: { stream_key: "a", text: "" },
            },
          ],
        },
      ],
    };
    const next = applyStreamText(tree, "a", "hello");
    expect(next.children[0]).toBe(tree.children[0]);
    expect(next.children[1]).not.toBe(tree.children[1]);
    expect(next.children[1]?.children?.[0]?.props.text).toBe("hello");
    expect(tree.children[1]?.children?.[0]?.props.text).toBe("");
  });
});

/**
 * The pre-M2a clone-based implementation, kept here as the reference
 * for equivalence checks on generated trees/patches.
 */
function applyPatchReference(tree: UITree, ops: PatchOp[]): UITree {
  const next = JSON.parse(JSON.stringify(tree)) as UITree;
  const find = (nodes: UINode[], id: string): UINode | null => {
    for (const node of nodes) {
      if (node.id === id) return node;
      const found = node.children ? find(node.children, id) : null;
      if (found) return found;
    }
    return null;
  };
  const slot = (
    nodes: UINode[],
    id: string,
  ): { siblings: UINode[]; index: number } | null => {
    for (let index = 0; index < nodes.length; index += 1) {
      const node = nodes[index] as UINode;
      if (node.id === id) return { siblings: nodes, index };
      const found = node.children ? slot(node.children, id) : null;
      if (found) return found;
    }
    return null;
  };
  for (const op of ops) {
    if (op.op === "update_props") {
      const node = find(next.children, op.id);
      if (node) node.props = { ...node.props, ...op.props };
    } else if (op.op === "replace") {
      const found = slot(next.children, op.id);
      if (found) found.siblings[found.index] = op.node;
    } else if (op.op === "insert") {
      const siblings =
        op.parent_id === "root"
          ? next.children
          : find(next.children, op.parent_id)?.children;
      if (siblings) siblings.splice(op.index, 0, op.node);
    } else if (op.op === "remove") {
      const found = slot(next.children, op.id);
      if (found) found.siblings.splice(found.index, 1);
    }
  }
  return next;
}

/** Deterministic PRNG (mulberry32) so generated cases are stable. */
function rng(seed: number): () => number {
  let state = seed;
  return () => {
    state |= 0;
    state = (state + 0x6d2b79f5) | 0;
    let t = Math.imul(state ^ (state >>> 15), 1 | state);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

describe("equivalence with the clone-based implementation", () => {
  it("matches on seeded generated trees and op sequences", () => {
    for (let seed = 1; seed <= 40; seed += 1) {
      const random = rng(seed);
      let counter = 0;
      const makeNode = (depth: number): UINode => {
        const id = `el-${counter++}`;
        const node: UINode = {
          type: depth > 0 && random() < 0.4 ? "card" : "text",
          id,
          props: { text: `t-${id}` },
        };
        if (node.type === "card") {
          node.children = Array.from(
            { length: 1 + Math.floor(random() * 3) },
            () => makeNode(depth - 1),
          );
        }
        return node;
      };
      const tree: UITree = {
        type: "page",
        theme: "system",
        children: Array.from({ length: 4 }, () => makeNode(3)),
      };
      const ids: string[] = [];
      const collect = (nodes: UINode[]): void => {
        for (const node of nodes) {
          ids.push(node.id);
          if (node.children) collect(node.children);
        }
      };
      collect(tree.children);
      const pick = (): string =>
        ids[Math.floor(random() * ids.length)] as string;
      const ops: PatchOp[] = Array.from({ length: 12 }, () => {
        const kind = Math.floor(random() * 4);
        if (kind === 0) {
          return {
            op: "update_props",
            id: pick(),
            props: { text: `u-${Math.floor(random() * 1000)}` },
          };
        }
        if (kind === 1) {
          return { op: "remove", id: pick() };
        }
        if (kind === 2) {
          const id = `el-new-${counter++}`;
          return {
            op: "insert",
            parent_id: random() < 0.5 ? "root" : pick(),
            index: Math.floor(random() * 3),
            node: { type: "text", id, props: { text: "inserted" } },
          };
        }
        const id = pick();
        return {
          op: "replace",
          id,
          node: { type: "heading", id, props: { text: "replaced" } },
        };
      });
      const snapshot = JSON.parse(JSON.stringify(tree)) as UITree;
      expect(applyPatch(tree, ops)).toEqual(applyPatchReference(tree, ops));
      expect(tree).toEqual(snapshot);
    }
  });
});

describe("sequenced stream deltas (M2b step 2)", () => {
  const streamTree = (text: string, seq?: number): UITree => ({
    type: "page",
    children: [
      {
        type: "stream_output",
        id: "el-0",
        props: {
          stream_key: "answer",
          text,
          ...(seq === undefined ? {} : { stream_seq: seq }),
        },
      },
    ],
  });
  const textOf = (tree: UITree) => findNodeById(tree, "el-0")?.props.text;

  it("applies deltas in order and ignores duplicates", () => {
    const state = createStreamSyncState();
    let tree = streamTree("initial", 0);
    let result = applyStreamFrame(
      tree,
      { key: "answer", seq: 1, chunk: " one" },
      state,
    );
    expect(result.action).toBe("applied");
    tree = result.tree;
    expect(textOf(tree)).toBe("initial one");
    result = applyStreamFrame(
      tree,
      { key: "answer", seq: 1, chunk: " one" },
      state,
    );
    expect(result.action).toBe("ignored");
    expect(result.tree).toBe(tree);
    result = applyStreamFrame(
      tree,
      { key: "answer", seq: 2, chunk: " two" },
      state,
    );
    expect(textOf(result.tree)).toBe("initial one two");
    expect(findNodeById(result.tree, "el-0")?.props.stream_seq).toBe(2);
  });

  it("never appends across a gap; snapshot resync recovers", () => {
    const state = createStreamSyncState();
    const tree = streamTree("initial", 0);
    const gap = applyStreamFrame(
      tree,
      { key: "answer", seq: 2, chunk: " two" },
      state,
    );
    expect(gap.action).toBe("resync");
    expect(gap.tree).toBe(tree);
    expect(isStreamDesynced(state, "answer")).toBe(true);
    // The authoritative snapshot proves recovery at seq 2.
    const recovered = reconcileStreamTree(
      tree,
      streamTree("initial one two", 2),
      state,
    );
    expect(textOf(recovered)).toBe("initial one two");
    expect(isStreamDesynced(state, "answer")).toBe(false);
    const next = applyStreamFrame(
      recovered,
      { key: "answer", seq: 3, chunk: " three" },
      state,
    );
    expect(next.action).toBe("applied");
    expect(textOf(next.tree)).toBe("initial one two three");
  });

  it("unknown key resyncs once, then ignores until a snapshot reveals it", () => {
    const state = createStreamSyncState();
    const tree: UITree = { type: "page", children: [] };
    const first = applyStreamFrame(
      tree,
      { key: "answer", seq: 1, chunk: "one" },
      state,
    );
    expect(first.action).toBe("resync");
    const second = applyStreamFrame(
      tree,
      { key: "answer", seq: 2, chunk: " two" },
      state,
    );
    expect(second.action).toBe("ignored");
    // Snapshot still has no such node: stay quiet, no fetch storm.
    reconcileStreamTree(tree, tree, state);
    expect(
      applyStreamFrame(tree, { key: "answer", seq: 3, chunk: " three" }, state)
        .action,
    ).toBe("ignored");
    // Snapshot reveals the node at seq 3: deltas continue from there.
    const revealed = reconcileStreamTree(
      tree,
      streamTree("one two three", 3),
      state,
    );
    const next = applyStreamFrame(
      revealed,
      { key: "answer", seq: 4, chunk: " four" },
      state,
    );
    expect(next.action).toBe("applied");
    expect(textOf(next.tree)).toBe("one two three four");
  });

  it("legacy full-text frames set text; sequenced legacy sets the baseline", () => {
    const state = createStreamSyncState();
    // Old-server frame: no seq at all.
    const legacy = parseStreamFrame({
      key: "answer",
      chunk: "x",
      text: "full",
    });
    expect(legacy).toEqual({ key: "answer", chunk: "x", text: "full" });
    const applied = applyStreamFrame(streamTree("", 0), legacy!, state);
    expect(applied.action).toBe("applied");
    expect(textOf(applied.tree)).toBe("full");
    expect(
      findNodeById(applied.tree, "el-0")?.props.stream_seq,
    ).toBeUndefined();
    // A delta after legacy mode is not guessed at.
    expect(
      applyStreamFrame(
        applied.tree,
        { key: "answer", seq: 1, chunk: " more" },
        state,
      ).action,
    ).toBe("ignored");

    // New-server legacy frame (protocol 1/2): seq included, so a
    // later delta continues exactly.
    const state2 = createStreamSyncState();
    const sequenced = applyStreamFrame(
      streamTree("initial", 0),
      { key: "answer", seq: 1, chunk: " one", text: "initial one" },
      state2,
    );
    expect(sequenced.action).toBe("applied");
    const delta = applyStreamFrame(
      sequenced.tree,
      { key: "answer", seq: 2, chunk: " two" },
      state2,
    );
    expect(delta.action).toBe("applied");
    expect(textOf(delta.tree)).toBe("initial one two");
    // Stale legacy frame older than the baseline is ignored.
    expect(
      applyStreamFrame(
        delta.tree,
        { key: "answer", seq: 1, chunk: " one", text: "initial one" },
        state2,
      ).action,
    ).toBe("ignored");
  });

  it("snapshot reconciliation never regresses locally applied deltas", () => {
    const state = createStreamSyncState();
    const local = streamTree("initial one", 1);
    // Snapshot rendered before seq 1 flushed: keep local text/seq.
    const merged = reconcileStreamTree(local, streamTree("initial", 0), state);
    expect(textOf(merged)).toBe("initial one");
    expect(findNodeById(merged, "el-0")?.props.stream_seq).toBe(1);
    // Snapshot ahead of local: authoritative.
    const ahead = reconcileStreamTree(
      local,
      streamTree("initial one two", 2),
      state,
    );
    expect(textOf(ahead)).toBe("initial one two");
  });

  it("duplicate stream_output nodes for one key stay in sync", () => {
    const state = createStreamSyncState();
    const tree: UITree = {
      type: "page",
      children: [
        {
          type: "stream_output",
          id: "el-0",
          props: { stream_key: "a", text: "x", stream_seq: 1 },
        },
        {
          type: "stream_output",
          id: "el-1",
          props: { stream_key: "a", text: "x", stream_seq: 1 },
        },
      ],
    };
    const result = applyStreamFrame(
      tree,
      { key: "a", seq: 2, chunk: "y" },
      state,
    );
    expect(result.action).toBe("applied");
    expect(findNodeById(result.tree, "el-0")?.props.text).toBe("xy");
    expect(findNodeById(result.tree, "el-1")?.props.text).toBe("xy");
  });

  it("malformed frames parse to null; terminal metadata detects lag", () => {
    expect(parseStreamFrame(null)).toBeNull();
    expect(parseStreamFrame({ key: "a" })).toBeNull();
    expect(parseStreamFrame({ key: "a", seq: 0, chunk: "x" })).toBeNull();
    expect(parseStreamFrame({ key: "a", seq: 1.5, chunk: "x" })).toBeNull();
    expect(parseStreamFrame({ key: "a", seq: 1, chunk: "x" })).toEqual({
      key: "a",
      seq: 1,
      chunk: "x",
    });
    const state = createStreamSyncState();
    const tree = streamTree("hello", 2);
    expect(noteStreamTerminal(tree, state, "answer", 2, 5)).toBe(false);
    expect(noteStreamTerminal(tree, state, "answer", 3, 11)).toBe(true);
    expect(isStreamDesynced(state, "answer")).toBe(true);
    const state2 = createStreamSyncState();
    expect(noteStreamTerminal(tree, state2, "answer", 2, 99)).toBe(true);
  });
});
