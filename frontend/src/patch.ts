/**
 * Client-side patch application for protocol-2 sessions (Phase 4).
 *
 * The server sends either a full tree or a patch: a list of ops (see
 * ./types.ts PatchOp and src/zolvane/differ.py) describing how to turn
 * the current tree into the new one. applyPatch returns a NEW tree —
 * the input is left untouched — with the ops applied in order.
 *
 * applyStreamText handles the SSE "stream" events: it sets the text of
 * the stream_output node whose `stream_key` prop matches, again
 * returning a new tree.
 */

import type { PatchOp, UINode, UITree } from "./types";

function cloneTree(tree: UITree): UITree {
  return JSON.parse(JSON.stringify(tree)) as UITree;
}

function findIn(nodes: UINode[], id: string): UINode | null {
  for (const node of nodes) {
    if (node.id === id) {
      return node;
    }
    if (node.children) {
      const found = findIn(node.children, id);
      if (found) {
        return found;
      }
    }
  }
  return null;
}

/** Find a node by element id anywhere in the tree, or null. */
export function findNodeById(tree: UITree, id: string): UINode | null {
  return findIn(tree.children, id);
}

function findSlot(
  nodes: UINode[],
  id: string,
): { siblings: UINode[]; index: number } | null {
  for (let index = 0; index < nodes.length; index += 1) {
    const node = nodes[index];
    if (!node) {
      continue;
    }
    if (node.id === id) {
      return { siblings: nodes, index };
    }
    if (node.children) {
      const found = findSlot(node.children, id);
      if (found) {
        return found;
      }
    }
  }
  return null;
}

export function applyPatch(tree: UITree, ops: PatchOp[]): UITree {
  const next = cloneTree(tree);
  for (const op of ops) {
    switch (op.op) {
      case "update_props": {
        const node = findNodeById(next, op.id);
        if (node) {
          node.props = { ...node.props, ...op.props };
        }
        break;
      }
      case "replace": {
        const slot = findSlot(next.children, op.id);
        if (slot) {
          slot.siblings[slot.index] = op.node;
        }
        break;
      }
      case "insert": {
        const siblings =
          op.parent_id === "root"
            ? next.children
            : findNodeById(next, op.parent_id)?.children;
        if (siblings) {
          siblings.splice(op.index, 0, op.node);
        }
        break;
      }
      case "remove": {
        const slot = findSlot(next.children, op.id);
        if (slot) {
          slot.siblings.splice(slot.index, 1);
        }
        break;
      }
    }
  }
  return next;
}

/** Set the accumulated text of the stream_output node for `key`. */
export function applyStreamText(
  tree: UITree,
  key: string,
  text: string,
): UITree {
  const next = cloneTree(tree);
  const stack: UINode[] = [...next.children];
  while (stack.length > 0) {
    const node = stack.pop() as UINode;
    if (node.type === "stream_output" && node.props.stream_key === key) {
      node.props = { ...node.props, text };
      return next;
    }
    if (node.children) {
      stack.push(...node.children);
    }
  }
  return next;
}
