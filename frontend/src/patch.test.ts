/**
 * applyPatch / applyStreamText tests (protocol 2, Phase 4): every op
 * kind, nested children, root-level inserts, and the guarantee that the
 * input tree is not mutated.
 */
import { describe, expect, it } from "vitest";
import { applyPatch, applyStreamText, findNodeById } from "./patch";
import type { PatchOp, UITree } from "./types";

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
