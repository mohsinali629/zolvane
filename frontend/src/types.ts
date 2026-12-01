/**
 * Wire types shared by the Zolvane frontend.
 *
 * These mirror the Python runtime's protocol (see src/zolvane/server.py):
 * the server sends UI trees; the client sends event messages back.
 */

export interface UINode {
  type: string;
  id: string;
  props: Record<string, unknown>;
}

export interface UITree {
  type: string;
  children: UINode[];
}

export interface ClientEventMessage {
  type: "event";
  element_id: string;
  event: "click" | "change";
  value?: string;
}

export type ServerMessage =
  | { type: "tree"; tree: UITree }
  | { type: "error"; message: string };

/** Sends one event message to the server (over the WebSocket). */
export type SendEvent = (message: ClientEventMessage) => void;
