/**
 * Client-side patch application for protocol-2 sessions (Phase 4).
 *
 * The server sends either a full tree or a patch: a list of ops (see
 * ./types.ts PatchOp and src/zolvane/differ.py) describing how to turn
 * the current tree into the new one. applyPatch returns a NEW tree —
 * the input is left untouched — with the ops applied in order.
 *
 * M2a: application is path-copying. Only ancestors of changed nodes
 * are copied; untouched subtrees keep reference identity (===), so a
 * small patch on a large tree costs O(changed paths), not a
 * whole-tree JSON clone, and future render memoization can bail out
 * on unchanged subtrees. If no op changes anything (empty patch,
 * every op targets an unknown id, or ops are of an unknown kind
 * from a newer server), the input tree itself is returned.
 *
 * applyStreamText handles the SSE "stream" events: it sets the text of
 * the stream_output node whose `stream_key` prop matches, again
 * returning a new tree (or the input when nothing matches).
 */

import type { PatchOp, UINode, UITree } from "./types";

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

/**
 * Rewrite the first node (depth-first) matching `match` with
 * `rewrite`, copying only the path to it. Returns the original array
 * reference when nothing matches, so callers can detect no-change.
 */
function rewriteFirst(
  nodes: UINode[],
  match: (node: UINode) => boolean,
  rewrite: (node: UINode) => UINode,
): UINode[] {
  for (let index = 0; index < nodes.length; index += 1) {
    const node = nodes[index] as UINode;
    if (match(node)) {
      const next = nodes.slice();
      next[index] = rewrite(node);
      return next;
    }
    if (node.children) {
      const children = rewriteFirst(node.children, match, rewrite);
      if (children !== node.children) {
        const next = nodes.slice();
        next[index] = { ...node, children };
        return next;
      }
    }
  }
  return nodes;
}

/** Remove the first node with `id`, copying only its ancestor path. */
function removeFirst(nodes: UINode[], id: string): UINode[] {
  for (let index = 0; index < nodes.length; index += 1) {
    const node = nodes[index] as UINode;
    if (node.id === id) {
      const next = nodes.slice();
      next.splice(index, 1);
      return next;
    }
    if (node.children) {
      const children = removeFirst(node.children, id);
      if (children !== node.children) {
        const next = nodes.slice();
        next[index] = { ...node, children };
        return next;
      }
    }
  }
  return nodes;
}

function applyOp(tree: UITree, op: PatchOp): UITree {
  switch (op.op) {
    case "update_props": {
      const children = rewriteFirst(
        tree.children,
        (node) => node.id === op.id,
        (node) => ({ ...node, props: { ...node.props, ...op.props } }),
      );
      return children === tree.children ? tree : { ...tree, children };
    }
    case "replace": {
      const children = rewriteFirst(
        tree.children,
        (node) => node.id === op.id,
        () => op.node,
      );
      return children === tree.children ? tree : { ...tree, children };
    }
    case "insert": {
      if (op.parent_id === "root") {
        const children = tree.children.slice();
        children.splice(op.index, 0, op.node);
        return { ...tree, children };
      }
      // A parent without a children array cannot take inserts (the
      // differ replaces such nodes instead); leave the tree untouched.
      const children = rewriteFirst(
        tree.children,
        (node) => node.id === op.parent_id && node.children !== undefined,
        (node) => {
          const next = (node.children as UINode[]).slice();
          next.splice(op.index, 0, op.node);
          return { ...node, children: next };
        },
      );
      return children === tree.children ? tree : { ...tree, children };
    }
    case "remove": {
      const children = removeFirst(tree.children, op.id);
      return children === tree.children ? tree : { ...tree, children };
    }
    default:
      // Unknown op kind — a newer server talking to an older cached
      // frontend. Ignore it and keep the tree, as the pre-M2a
      // clone-based implementation did, so mixed versions degrade
      // instead of crashing.
      return tree;
  }
}

export function applyPatch(tree: UITree, ops: PatchOp[]): UITree {
  let next = tree;
  for (const op of ops) {
    next = applyOp(next, op);
  }
  return next;
}

/** Set the accumulated text of the stream_output node for `key`. */
export function applyStreamText(
  tree: UITree,
  key: string,
  text: string,
): UITree {
  const children = rewriteFirst(
    tree.children,
    (node) => node.type === "stream_output" && node.props.stream_key === key,
    (node) => ({ ...node, props: { ...node.props, text } }),
  );
  return children === tree.children ? tree : { ...tree, children };
}
