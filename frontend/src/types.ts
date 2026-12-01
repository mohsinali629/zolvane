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
  event: "click" | "change" | "close";
  value?: string;
}

/** A one-shot effect delivered with a tree reply (Phase 3: toasts). */
export interface ToastEffect {
  type: "toast";
  message: string;
  variant: "info" | "success" | "error";
}

export type Effect = ToastEffect;

export type ServerMessage =
  | { type: "tree"; tree: UITree; effects?: Effect[] }
  | { type: "error"; message: string };

/** Sends one event message to the server (over the WebSocket). */
export type SendEvent = (message: ClientEventMessage) => void;
