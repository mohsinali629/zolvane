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
  /**
   * Typed design-token overrides (M4, `App(design=ui.Design(...))`):
   * per-theme `--zv-*` CSS variable values derived and
   * contrast-checked server-side. Absent when the app uses defaults.
   */
  design?: Partial<Record<"light" | "dark", Record<string, string>>>;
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

/**
 * A screen-reader-only announcement effect (M1c, `page.announce`):
 * no visual presence, delivered once with the reply.
 */
export interface AnnounceEffect {
  type: "announce";
  message: string;
  politeness: "polite" | "assertive";
}

export type Effect = ToastEffect | AnnounceEffect;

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
  | { type: "tree"; tree: UITree; effects?: Effect[]; session_id?: string }
  | { type: "patch"; ops: PatchOp[]; effects?: Effect[]; session_id?: string }
  | { type: "error"; message: string; session_id?: string };
// session_id (M3b): replies carry the session's current id so the
// client adopts it transparently when the server rotates ids.
// Older servers omit it; error replies only carry it once the
// caller was verified as the session's owner.

/** Sends one event message to the server (over the WebSocket). */
export type SendEvent = (message: ClientEventMessage) => void;

/**
 * One SSE "stream" frame (M2b step 2, ADR 0012). Protocol-3 sessions
 * receive sequenced deltas `{key, seq, chunk}` — `seq` numbers frames
 * per stream key from 1 for the session's life. Protocol-1/2 sessions
 * (and older servers) send the legacy full-text frame
 * `{key, seq?, chunk?, text}` instead.
 */
export type StreamFrame =
  | { key: string; seq: number; chunk: string; text?: undefined }
  | { key: string; seq?: number; chunk?: string; text: string };
