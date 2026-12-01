/**
 * Wire types shared by the Zolvane frontend.
 *
 * These mirror the Python runtime's protocol (see src/zolvane/server.py):
 * the server sends UI trees plus one-shot effects; the client sends event
 * messages back. Change-event values are always strings on the wire — the
 * server coerces them to each input's Python type.
 */

export interface UINode {
  type: string;
  id: string;
  props: Record<string, unknown>;
  children?: UINode[];
}

export interface UITree {
  type: string;
  /** The app's initial theme ("system" | "light" | "dark"), set by the server. */
  theme?: string;
  children: UINode[];
}

export interface ClientEventMessage {
  type: "event";
  element_id: string;
  event: "click" | "change" | "close" | "submit";
  value?: string;
  /** For "submit" events: form input element id -> current string value. */
  values?: Record<string, string>;
}

/** A one-shot effect delivered with a tree reply (Phase 3: toasts). */
export interface ToastEffect {
  type: "toast";
  message: string;
  variant: "info" | "success" | "error";
}

export type Effect = ToastEffect;

/**
 * One patch operation (protocol 2, Phase 4). Ops are matched by element
 * id and applied in order; see src/zolvane/differ.py for the contract.
 * The page root's pseudo-id in `insert` ops is "root".
 */
export type PatchOp =
  | { op: "update_props"; id: string; props: Record<string, unknown> }
  | { op: "replace"; id: string; node: UINode }
  | { op: "insert"; parent_id: string; index: number; node: UINode }
  | { op: "remove"; id: string };

export type ServerMessage =
  | { type: "tree"; tree: UITree; effects?: Effect[] }
  | { type: "patch"; ops: PatchOp[]; effects?: Effect[] }
  | { type: "error"; message: string };

/** Sends one event message to the server (over the WebSocket). */
export type SendEvent = (message: ClientEventMessage) => void;
