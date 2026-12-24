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
 * Stream events (M2b step 2, ADR 0012): applyStreamFrame applies
 * sequenced delta frames to stream_output nodes — in order only,
 * duplicates ignored, gaps/unknown keys reported as "resync" so the
 * app shell re-fetches the authoritative tree instead of guessing.
 * Legacy full-text frames (protocol 1/2, older servers) set the text
 * directly. reconcileStreamTree merges a tree snapshot with local
 * stream state so a snapshot rendered before a delta arrived cannot
 * regress text the delta already delivered.
 */

import type { PatchOp, StreamFrame, UINode, UITree } from "./types";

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

/**
 * Rewrite every node matching `match`, copying only changed paths.
 * Returns the original array reference when nothing matches.
 */
function rewriteAll(
  nodes: UINode[],
  match: (node: UINode) => boolean,
  rewrite: (node: UINode) => UINode,
): UINode[] {
  let next: UINode[] | null = null;
  for (let index = 0; index < nodes.length; index += 1) {
    const node = nodes[index] as UINode;
    let rewritten = node;
    if (match(node)) {
      rewritten = rewrite(node);
    } else if (node.children) {
      const children = rewriteAll(node.children, match, rewrite);
      if (children !== node.children) {
        rewritten = { ...node, children };
      }
    }
    if (rewritten !== node) {
      if (next === null) {
        next = nodes.slice();
      }
      next[index] = rewritten;
    }
  }
  return next ?? nodes;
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

/** Set the accumulated text of every stream_output node for `key`. */
export function applyStreamText(
  tree: UITree,
  key: string,
  text: string,
  seq?: number,
): UITree {
  const children = rewriteAll(
    tree.children,
    (node) => node.type === "stream_output" && node.props.stream_key === key,
    (node) => {
      const props: Record<string, unknown> = { ...node.props, text };
      if (seq === undefined) {
        // Legacy full-text frame with no sequence: the text is
        // authoritative, but no delta baseline can be derived.
        delete props.stream_seq;
      } else {
        props.stream_seq = seq;
      }
      return { ...node, props };
    },
  );
  return children === tree.children ? tree : { ...tree, children };
}

/**
 * Client-side stream synchronisation state (M2b step 2).
 *
 * The baseline sequence for a key lives in the tree itself (the
 * stream_output node's `stream_seq` prop, rendered by the server
 * snapshot and advanced by applied deltas). This state only tracks
 * what the tree cannot: keys known to be out of sync (with the
 * highest seq seen, so a snapshot can prove it caught up), keys a
 * resync already failed to reveal (so unknown-key frames do not
 * fetch-storm), and keys in legacy full-text mode (snapshots/frames
 * without seq — deltas for them are ignored until a sequenced
 * snapshot or refresh resyncs, never guessed at).
 */
export interface StreamSyncState {
  desynced: Map<string, number>;
  unknownKeys: Set<string>;
  legacyKeys: Set<string>;
}

export function createStreamSyncState(): StreamSyncState {
  return { desynced: new Map(), unknownKeys: new Set(), legacyKeys: new Set() };
}

export function isStreamDesynced(state: StreamSyncState, key: string): boolean {
  return state.desynced.has(key);
}

function validSeq(value: unknown): number | null {
  return typeof value === "number" && Number.isInteger(value) && value >= 0
    ? value
    : null;
}

function collectStreamNodes(nodes: UINode[], out: UINode[] = []): UINode[] {
  for (const node of nodes) {
    if (node.type === "stream_output") {
      out.push(node);
    }
    if (node.children) {
      collectStreamNodes(node.children, out);
    }
  }
  return out;
}

export function treeHasStreamOutput(tree: UITree): boolean {
  return collectStreamNodes(tree.children).length > 0;
}

interface StreamSnapshot {
  text: string;
  seq: number | null;
}

function snapshotOf(node: UINode): StreamSnapshot {
  return {
    text: typeof node.props.text === "string" ? node.props.text : "",
    seq: validSeq(node.props.stream_seq),
  };
}

/** Canonical snapshot per key: highest seq wins among duplicate nodes. */
function snapshotsByKey(tree: UITree | null): Map<string, StreamSnapshot> {
  const byKey = new Map<string, StreamSnapshot>();
  if (!tree) {
    return byKey;
  }
  for (const node of collectStreamNodes(tree.children)) {
    const key = node.props.stream_key;
    if (typeof key !== "string" || !key) {
      continue;
    }
    const snapshot = snapshotOf(node);
    const existing = byKey.get(key);
    if (
      !existing ||
      (snapshot.seq !== null &&
        (existing.seq === null || snapshot.seq > existing.seq))
    ) {
      byKey.set(key, snapshot);
    }
  }
  return byKey;
}

/**
 * Merge an incoming tree snapshot with local stream state.
 *
 * A snapshot rendered before a delta frame arrived carries an older
 * `stream_seq` than the local tree; adopting it verbatim would lose
 * the delta's text until the next gap forced a resync. So per key:
 * a snapshot at a lower seq than local keeps the local text/seq, a
 * snapshot at the same or higher seq is authoritative, and a
 * snapshot without seq (older server) is authoritative full text in
 * legacy mode. Duplicate stream_output nodes for one key are
 * normalised to the canonical snapshot. Updates `state` (desync
 * cleared when the snapshot proves it caught up, unknown/legacy
 * bookkeeping) and returns the tree to render.
 */
export function reconcileStreamTree(
  previous: UITree | null,
  next: UITree,
  state: StreamSyncState,
): UITree {
  const prevByKey = snapshotsByKey(previous);
  const nextByKey = snapshotsByKey(next);
  for (const [key, snapshot] of nextByKey) {
    state.unknownKeys.delete(key);
    const prev = prevByKey.get(key);
    const effectiveSeq =
      snapshot.seq !== null && prev?.seq != null
        ? Math.max(snapshot.seq, prev.seq)
        : snapshot.seq;
    if (snapshot.seq !== null) {
      state.legacyKeys.delete(key);
      const highest = state.desynced.get(key);
      if (
        highest !== undefined &&
        effectiveSeq !== null &&
        effectiveSeq >= highest
      ) {
        state.desynced.delete(key);
      }
    } else {
      state.legacyKeys.add(key);
    }
  }
  for (const key of [...state.desynced.keys()]) {
    if (!nextByKey.has(key)) {
      // The node is gone from the authoritative tree: nothing to
      // resync for; later frames for the key are unknown-key frames.
      state.desynced.delete(key);
      state.unknownKeys.add(key);
    }
  }
  for (const key of [...state.legacyKeys]) {
    if (!nextByKey.has(key)) {
      state.legacyKeys.delete(key);
    }
  }
  const children = rewriteAll(
    next.children,
    (node) => node.type === "stream_output",
    (node) => {
      const key = node.props.stream_key;
      if (typeof key !== "string") {
        return node;
      }
      const snapshot = nextByKey.get(key);
      if (!snapshot) {
        return node;
      }
      const prev = prevByKey.get(key);
      if (
        prev?.seq != null &&
        snapshot.seq !== null &&
        snapshot.seq < prev.seq
      ) {
        // Local deltas are ahead of this snapshot: keep them.
        if (
          node.props.text === prev.text &&
          node.props.stream_seq === prev.seq
        ) {
          return node;
        }
        return {
          ...node,
          props: { ...node.props, text: prev.text, stream_seq: prev.seq },
        };
      }
      const props: Record<string, unknown> = {
        ...node.props,
        text: snapshot.text,
      };
      if (snapshot.seq === null) {
        delete props.stream_seq;
      } else {
        props.stream_seq = snapshot.seq;
      }
      if (
        node.props.text === props.text &&
        node.props.stream_seq === props.stream_seq
      ) {
        return node;
      }
      return { ...node, props };
    },
  );
  return children === next.children ? next : { ...next, children };
}

/** Parse an SSE stream payload; null when malformed (never throws). */
export function parseStreamFrame(data: unknown): StreamFrame | null {
  if (typeof data !== "object" || data === null) {
    return null;
  }
  const frame = data as Record<string, unknown>;
  if (typeof frame.key !== "string" || !frame.key) {
    return null;
  }
  const seq = validSeq(frame.seq);
  if (typeof frame.text === "string") {
    return {
      key: frame.key,
      ...(seq !== null ? { seq } : {}),
      ...(typeof frame.chunk === "string" ? { chunk: frame.chunk } : {}),
      text: frame.text,
    };
  }
  if (seq !== null && seq >= 1 && typeof frame.chunk === "string") {
    return { key: frame.key, seq, chunk: frame.chunk };
  }
  return null;
}

export type StreamFrameAction = "applied" | "ignored" | "resync";

function noteDesynced(state: StreamSyncState, key: string, seq: number): void {
  const highest = state.desynced.get(key);
  if (highest === undefined || seq > highest) {
    state.desynced.set(key, seq);
  }
}

function unknownKeyAction(
  state: StreamSyncState,
  key: string,
  seq: number,
): StreamFrameAction {
  if (state.unknownKeys.has(key)) {
    return "ignored";
  }
  state.unknownKeys.add(key);
  noteDesynced(state, key, seq);
  return "resync";
}

/**
 * Apply one stream frame to the tree.
 *
 * Delta frames apply only in exact sequence (seq = baseline + 1,
 * baseline from the node's `stream_seq`): duplicates/old frames are
 * ignored, a gap or unknown key applies nothing and reports
 * "resync" — the caller re-fetches the authoritative tree, whose
 * snapshot (published prefix + seq) proves recovery. Text is never
 * guessed: no silent corruption, no appending across a gap. Legacy
 * full-text frames set the text directly (a stale sequenced legacy
 * frame older than the local baseline is ignored).
 */
export function applyStreamFrame(
  tree: UITree,
  frame: StreamFrame,
  state: StreamSyncState,
): { tree: UITree; action: StreamFrameAction } {
  const nodes = collectStreamNodes(tree.children).filter(
    (node) => node.props.stream_key === frame.key,
  );
  if (frame.text !== undefined) {
    const seq = frame.seq ?? 0;
    if (nodes.length === 0) {
      return { tree, action: unknownKeyAction(state, frame.key, seq) };
    }
    const baselines = nodes.map((node) => validSeq(node.props.stream_seq));
    if (
      frame.seq !== undefined &&
      baselines.every(
        (baseline) =>
          baseline !== null && frame.seq !== undefined && frame.seq < baseline,
      )
    ) {
      return { tree, action: "ignored" }; // stale legacy frame
    }
    state.unknownKeys.delete(frame.key);
    if (frame.seq !== undefined) {
      state.legacyKeys.delete(frame.key);
      const highest = state.desynced.get(frame.key);
      if (highest !== undefined && frame.seq >= highest) {
        state.desynced.delete(frame.key);
      }
    } else {
      state.legacyKeys.add(frame.key);
      state.desynced.delete(frame.key);
    }
    return {
      tree: applyStreamText(tree, frame.key, frame.text, frame.seq),
      action: "applied",
    };
  }
  // Sequenced delta frame.
  if (state.legacyKeys.has(frame.key)) {
    // Format switched mid-session (bounded mixed-version case): do
    // not guess a baseline; the terminal refresh resyncs.
    return { tree, action: "ignored" };
  }
  if (nodes.length === 0) {
    return { tree, action: unknownKeyAction(state, frame.key, frame.seq) };
  }
  const baselines = nodes.map((node) => validSeq(node.props.stream_seq));
  const baseline = baselines[0] ?? null;
  if (baseline === null || baselines.some((value) => value !== baseline)) {
    noteDesynced(state, frame.key, frame.seq);
    return { tree, action: "resync" };
  }
  if (frame.seq <= baseline) {
    return { tree, action: "ignored" }; // duplicate / already in snapshot
  }
  if (frame.seq > baseline + 1) {
    noteDesynced(state, frame.key, frame.seq);
    return { tree, action: "resync" }; // gap: never append across it
  }
  const children = rewriteAll(
    tree.children,
    (node) =>
      node.type === "stream_output" && node.props.stream_key === frame.key,
    (node) => ({
      ...node,
      props: {
        ...node.props,
        text:
          (typeof node.props.text === "string" ? node.props.text : "") +
          frame.chunk,
        stream_seq: frame.seq,
      },
    }),
  );
  const highest = state.desynced.get(frame.key);
  if (highest !== undefined && frame.seq >= highest) {
    state.desynced.delete(frame.key);
  }
  return {
    tree: children === tree.children ? tree : { ...tree, children },
    action: "applied",
  };
}

/**
 * Record a terminal refresh/error's published seq/length.
 *
 * Returns true when the local tree is behind (or its text length
 * disagrees at the same seq) and a tree resync must prove recovery.
 * Length is in Unicode code points, matching the server's count.
 */
export function noteStreamTerminal(
  tree: UITree | null,
  state: StreamSyncState,
  key: string,
  seq: number,
  length?: number,
): boolean {
  const snapshot = tree ? snapshotsByKey(tree).get(key) : undefined;
  if (!snapshot || snapshot.seq === null) {
    if (!state.unknownKeys.has(key)) {
      state.unknownKeys.add(key);
      noteDesynced(state, key, seq);
      return true;
    }
    return false;
  }
  if (snapshot.seq < seq) {
    noteDesynced(state, key, seq);
    return true;
  }
  if (
    snapshot.seq === seq &&
    length !== undefined &&
    [...snapshot.text].length !== length
  ) {
    noteDesynced(state, key, seq);
    return true;
  }
  return false;
}
