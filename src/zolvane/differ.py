"""Tree differ for protocol-2 patch replies (Phase 4).

Protocol-1 sessions always receive the complete new UI tree after an
event. A session created with ``{"protocol": 2}`` may instead receive a
**patch**: a list of ops describing how to turn the previous tree into
the new one. Ops are matched by element id, recursively:

* ``{"op": "update_props", "id": ..., "props": {...}}`` — only the props
  whose values changed (the node's prop *key set* is unchanged).
* ``{"op": "replace", "id": ..., "node": {...}}`` — the node with this
  id is swapped for a whole new node (type change, prop keys added or
  removed, children appearing/disappearing, ...).
* ``{"op": "insert", "parent_id": ..., "index": ..., "node": {...}}`` —
  insert a new child under the parent at ``index`` (the position in the
  parent's *final* children list). The page root's pseudo-id is
  ``"root"``.
* ``{"op": "remove", "id": ...}`` — remove the node with this id.

:func:`diff_trees` returns ``None`` for structural cases the differ
does not handle — a changed root type/theme, duplicate or missing ids,
siblings being *reordered*, or an element *moving to a different
parent* — and the server then falls back to a full-tree reply. The
caller also falls back when the patch would not be smaller than the
tree. Ops are ordered so a client can apply them sequentially: within
each children list, removals come first, then insertions (ascending
final index), then per-node updates.

Two global checks run before any op is produced (Phase 4 review fixes):
ids must be unique across the *whole* tree, not just within one sibling
list — a duplicate anywhere makes id-matched ops ambiguous — and an id
present in both trees must have the *same parent* in both. A
cross-parent move cannot be expressed: ops are matched by id wherever
the node sits, so diffing a moved node in place would silently corrupt
the client's tree (the node would be updated where it used to live
instead of where it lives now). Both cases fall back to a full tree.
"""

from __future__ import annotations

from typing import Any

Node = dict[str, Any]
Tree = dict[str, Any]
Op = dict[str, Any]

# Pseudo-id of the page root in insert ops (the root itself has no id).
ROOT_ID = "root"


class _Bail(Exception):
    """Internal: a structural case the differ does not handle."""


def _id_parents(tree: Tree) -> dict[str, str] | None:
    """Map every element id in ``tree`` to its parent's id.

    Top-level elements get the root pseudo-id. Returns ``None`` when
    any node has a missing/empty/non-string id or when an id appears
    more than once anywhere in the tree.
    """
    parents: dict[str, str] = {}
    stack: list[tuple[Node, str]] = [(child, ROOT_ID) for child in tree.get("children", [])]
    while stack:
        node, parent_id = stack.pop()
        node_id = node.get("id")
        if not isinstance(node_id, str) or not node_id or node_id in parents:
            return None
        parents[node_id] = parent_id
        stack.extend((child, node_id) for child in node.get("children", []))
    return parents


def diff_trees(old: Tree, new: Tree) -> list[Op] | None:
    """Diff two UI trees; ``None`` means "fall back to the full tree"."""
    if (
        old.get("type") != new.get("type")
        or old.get("theme") != new.get("theme")
        or old.get("design") != new.get("design")
    ):
        return None
    old_parents = _id_parents(old)
    new_parents = _id_parents(new)
    if old_parents is None or new_parents is None:
        return None  # duplicate or missing ids somewhere in a tree
    for node_id, parent_id in old_parents.items():
        new_parent = new_parents.get(node_id)
        if new_parent is not None and new_parent != parent_id:
            return None  # cross-parent move: not expressible, fall back
    ops: list[Op] = []
    try:
        _diff_children(old.get("children", []), new.get("children", []), ROOT_ID, ops)
    except _Bail:
        return None
    return ops


def _diff_children(
    old_list: list[Node], new_list: list[Node], parent_id: str, ops: list[Op]
) -> None:
    old_ids = [node.get("id") for node in old_list]
    new_ids = [node.get("id") for node in new_list]
    if any(not isinstance(node_id, str) or not node_id for node_id in old_ids + new_ids):
        raise _Bail
    if len(set(old_ids)) != len(old_ids) or len(set(new_ids)) != len(new_ids):
        raise _Bail
    old_by_id = {str(node["id"]): node for node in old_list}
    new_by_id = {str(node["id"]): node for node in new_list}
    common_in_old_order = [node_id for node_id in old_ids if node_id in new_by_id]
    common_in_new_order = [node_id for node_id in new_ids if node_id in old_by_id]
    if common_in_old_order != common_in_new_order:
        raise _Bail  # sibling reorder: not handled, fall back to a tree reply

    for node_id in old_ids:
        if node_id not in new_by_id:
            ops.append({"op": "remove", "id": node_id})
    for index, node in enumerate(new_list):
        if node["id"] not in old_by_id:
            ops.append({"op": "insert", "parent_id": parent_id, "index": index, "node": node})
    for node_id in common_in_old_order:
        _diff_node(old_by_id[str(node_id)], new_by_id[str(node_id)], ops)


def _diff_node(old: Node, new: Node, ops: list[Op]) -> None:
    node_id = str(old["id"])
    old_children = old.get("children")
    new_children = new.get("children")
    if old.get("type") != new.get("type") or (old_children is None) != (new_children is None):
        ops.append({"op": "replace", "id": node_id, "node": new})
        return
    old_props: dict[str, Any] = old.get("props", {})
    new_props: dict[str, Any] = new.get("props", {})
    if old_props != new_props:
        if set(old_props) != set(new_props):
            # Props appearing or disappearing can't be expressed as an
            # update (there is no "unset" op), so replace the node.
            ops.append({"op": "replace", "id": node_id, "node": new})
            return
        changed = {key: value for key, value in new_props.items() if old_props.get(key) != value}
        ops.append({"op": "update_props", "id": node_id, "props": changed})
    if old_children is not None and new_children is not None:
        _diff_children(old_children, new_children, node_id, ops)
