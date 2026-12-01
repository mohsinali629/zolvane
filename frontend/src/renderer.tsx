/**
 * The generic UI-tree renderer.
 *
 * The server owns all state and logic; this module only turns the JSON UI
 * tree into React elements and translates user interactions back into
 * event messages. It contains no app-specific code.
 */

import { useEffect, useState } from "react";
import type { ClientEventMessage, SendEvent, UINode, UITree } from "./types";

export function eventMessageFor(
  node: UINode,
  event: "click" | "change",
  value?: string,
): ClientEventMessage {
  const message: ClientEventMessage = { type: "event", element_id: node.id, event };
  if (value !== undefined) {
    message.value = value;
  }
  return message;
}

function stringProp(node: UINode, key: string): string {
  const value = node.props[key];
  return typeof value === "string" ? value : "";
}

function TextInputNode({ node, send }: { node: UINode; send: SendEvent }) {
  const serverValue = stringProp(node, "value");
  const [draft, setDraft] = useState(serverValue);

  // The tree is the source of truth: whenever the server sends a new value
  // for this input, adopt it.
  useEffect(() => {
    setDraft(serverValue);
  }, [serverValue]);

  // A "change" event is committed on blur or on Enter — not per keystroke.
  const commit = () => {
    if (draft !== serverValue) {
      send(eventMessageFor(node, "change", draft));
    }
  };

  return (
    <label className="zv-field">
      <span className="zv-field-label">{stringProp(node, "label")}</span>
      <input
        className="zv-input"
        type="text"
        value={draft}
        onChange={(event) => setDraft(event.target.value)}
        onBlur={commit}
        onKeyDown={(event) => {
          if (event.key === "Enter") {
            commit();
          }
        }}
      />
    </label>
  );
}

export function NodeView({ node, send }: { node: UINode; send: SendEvent }) {
  switch (node.type) {
    case "heading":
      return <h1 className="zv-heading">{stringProp(node, "text")}</h1>;
    case "text":
      return <p className="zv-text">{stringProp(node, "text")}</p>;
    case "button":
      return (
        <button
          type="button"
          className="zv-button"
          onClick={() => send(eventMessageFor(node, "click"))}
        >
          {stringProp(node, "label")}
        </button>
      );
    case "text_input":
      return <TextInputNode node={node} send={send} />;
    default:
      return (
        <p className="zv-text zv-unsupported">Unsupported element: {node.type}</p>
      );
  }
}

export function TreeView({ tree, send }: { tree: UITree; send: SendEvent }) {
  return (
    <div className="zv-page">
      {tree.children.map((node) => (
        <NodeView key={node.id} node={node} send={send} />
      ))}
    </div>
  );
}
