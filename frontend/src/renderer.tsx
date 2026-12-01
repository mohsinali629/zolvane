/**
 * The generic UI-tree renderer.
 *
 * The server owns all state and logic; this module only turns the JSON UI
 * tree into React elements and translates user interactions back into
 * event messages. It contains no app-specific code.
 *
 * Rendering is recursive: container nodes (row, column, card, grid,
 * modal) carry `children`, rendered by the same NodeView. Every element
 * honours the optional styling hooks from Python — `props.classes`
 * (extra class names appended to the built-in ones) and `props.style`
 * (a kebab-case CSS property map) — but looks complete without them.
 *
 * Commit model (mirrors the Python docstrings): text-like inputs
 * (text_input, number_input) commit a `change` event on blur or Enter;
 * textarea commits on blur; select, checkbox and slider commit
 * immediately on change.
 */

import {
  useEffect,
  useRef,
  useState,
  type CSSProperties,
  type ReactNode,
} from "react";
import type { ClientEventMessage, SendEvent, UINode, UITree } from "./types";

export function eventMessageFor(
  node: UINode,
  event: "click" | "change" | "close",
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

/** An input's current value as draft text (numbers arrive as JSON numbers). */
function valueString(node: UINode): string {
  const value = node.props.value;
  if (typeof value === "string") {
    return value;
  }
  if (typeof value === "number") {
    return String(value);
  }
  return "";
}

function numberProp(node: UINode, key: string, fallback: number): number {
  const value = node.props[key];
  return typeof value === "number" ? value : fallback;
}

function boolProp(node: UINode, key: string): boolean {
  return node.props[key] === true;
}

/** Built-in class + any author-supplied `classes` appended. */
function classNameFor(node: UINode, base: string): string {
  const extra = node.props.classes;
  return typeof extra === "string" && extra ? `${base} ${extra}` : base;
}

function kebabToCamel(name: string): string {
  return name.replace(/-([a-z])/g, (_match, letter: string) => letter.toUpperCase());
}

/** The node's optional inline `style` prop, converted to React style form. */
function styleFor(node: UINode): CSSProperties | undefined {
  const raw = node.props.style;
  if (typeof raw !== "object" || raw === null) {
    return undefined;
  }
  const style: Record<string, string> = {};
  for (const [name, value] of Object.entries(raw as Record<string, unknown>)) {
    if (typeof value === "string") {
      style[kebabToCamel(name)] = value;
    }
  }
  return Object.keys(style).length > 0 ? (style as CSSProperties) : undefined;
}

function childrenOf(node: UINode, send: SendEvent): ReactNode {
  return (node.children ?? []).map((child) => (
    <NodeView key={child.id} node={child} send={send} />
  ));
}

/** A text-like input with a local draft; commits per the commit model. */
function DraftInputNode({
  node,
  send,
  kind,
}: {
  node: UINode;
  send: SendEvent;
  kind: "text" | "number" | "textarea";
}) {
  const serverValue = valueString(node);
  const [draft, setDraft] = useState(serverValue);

  // The tree is the source of truth: whenever the server sends a new value
  // for this input, adopt it.
  useEffect(() => {
    setDraft(serverValue);
  }, [serverValue]);

  // A "change" event is committed on blur (and on Enter for single-line
  // inputs) — not per keystroke.
  const commit = () => {
    if (draft !== serverValue) {
      send(eventMessageFor(node, "change", draft));
    }
  };

  const shared = {
    id: node.id,
    className: classNameFor(node, kind === "textarea" ? "zv-textarea" : "zv-input"),
    style: styleFor(node),
    disabled: boolProp(node, "disabled"),
    onBlur: commit,
  };

  return (
    <div className="zv-field">
      <label className="zv-field-label" htmlFor={node.id}>
        {stringProp(node, "label")}
      </label>
      {kind === "textarea" ? (
        <textarea
          {...shared}
          rows={4}
          value={draft}
          onChange={(event) => setDraft(event.target.value)}
        />
      ) : (
        <input
          {...shared}
          type={kind}
          placeholder={stringProp(node, "placeholder") || undefined}
          value={draft}
          onChange={(event) => setDraft(event.target.value)}
          onKeyDown={(event) => {
            if (event.key === "Enter") {
              commit();
            }
          }}
        />
      )}
    </div>
  );
}

function SelectNode({ node, send }: { node: UINode; send: SendEvent }) {
  const options = Array.isArray(node.props.options)
    ? node.props.options.filter((option): option is string => typeof option === "string")
    : [];
  return (
    <div className="zv-field">
      <label className="zv-field-label" htmlFor={node.id}>
        {stringProp(node, "label")}
      </label>
      <select
        id={node.id}
        className={classNameFor(node, "zv-select")}
        style={styleFor(node)}
        value={stringProp(node, "value")}
        onChange={(event) => send(eventMessageFor(node, "change", event.target.value))}
      >
        {options.map((option) => (
          <option key={option} value={option}>
            {option}
          </option>
        ))}
      </select>
    </div>
  );
}

function CheckboxNode({ node, send }: { node: UINode; send: SendEvent }) {
  return (
    <label
      className={classNameFor(node, "zv-checkbox")}
      style={styleFor(node)}
      htmlFor={node.id}
    >
      <input
        id={node.id}
        type="checkbox"
        checked={boolProp(node, "value")}
        onChange={(event) =>
          send(eventMessageFor(node, "change", event.target.checked ? "true" : "false"))
        }
      />
      <span>{stringProp(node, "label")}</span>
    </label>
  );
}

function SliderNode({ node, send }: { node: UINode; send: SendEvent }) {
  const min = numberProp(node, "min", 0);
  const max = numberProp(node, "max", 100);
  const value = numberProp(node, "value", min);
  return (
    <div className="zv-field">
      <label className="zv-field-label" htmlFor={node.id}>
        {stringProp(node, "label")}
        <span className="zv-slider-value">{value}</span>
      </label>
      <input
        id={node.id}
        type="range"
        className={classNameFor(node, "zv-slider")}
        style={styleFor(node)}
        min={min}
        max={max}
        value={value}
        onChange={(event) => send(eventMessageFor(node, "change", event.target.value))}
      />
    </div>
  );
}

function TableNode({ node }: { node: UINode }) {
  const columns = Array.isArray(node.props.columns)
    ? node.props.columns.map((column) => String(column))
    : [];
  const rows = Array.isArray(node.props.rows) ? node.props.rows : [];
  return (
    <div className={classNameFor(node, "zv-table-wrap")} style={styleFor(node)}>
      <table className="zv-table">
        {columns.length > 0 && (
          <thead>
            <tr>
              {columns.map((column, index) => (
                <th key={`${column}-${index}`} scope="col">
                  {column}
                </th>
              ))}
            </tr>
          </thead>
        )}
        <tbody>
          {rows.map((row, rowIndex) => (
            <tr key={rowIndex}>
              {(Array.isArray(row) ? row : []).map((cell, cellIndex) => (
                <td key={cellIndex}>{cell === null || cell === undefined ? "" : String(cell)}</td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function ModalNode({ node, send }: { node: UINode; send: SendEvent }) {
  const titleId = `${node.id}-title`;
  const close = () => send(eventMessageFor(node, "close"));
  const dialogRef = useRef<HTMLDivElement>(null);

  // Focus management: on open, move focus into the dialog; on close
  // (unmount), restore focus to whatever had it before the dialog opened.
  // A full focus trap is Phase 6 a11y scope — see PROJECT_STATUS.md.
  useEffect(() => {
    const previouslyFocused =
      document.activeElement instanceof HTMLElement ? document.activeElement : null;
    dialogRef.current?.focus();
    return () => {
      if (previouslyFocused && document.contains(previouslyFocused)) {
        previouslyFocused.focus();
      }
    };
  }, []);

  // Escape closes the dialog (client → server "close" event).
  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        send(eventMessageFor(node, "close"));
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [node, send]);

  return (
    <div
      className="zv-modal-backdrop"
      onClick={(event) => {
        if (event.target === event.currentTarget) {
          close();
        }
      }}
    >
      <div
        ref={dialogRef}
        tabIndex={-1}
        className={classNameFor(node, "zv-modal")}
        style={styleFor(node)}
        role="dialog"
        aria-modal="true"
        aria-labelledby={titleId}
      >
        <div className="zv-modal-header">
          <h2 className="zv-modal-title" id={titleId}>
            {stringProp(node, "title")}
          </h2>
          <button type="button" className="zv-modal-close" aria-label="Close dialog" onClick={close}>
            ×
          </button>
        </div>
        <div className="zv-modal-body">{childrenOf(node, send)}</div>
      </div>
    </div>
  );
}

export function NodeView({ node, send }: { node: UINode; send: SendEvent }) {
  switch (node.type) {
    case "heading": {
      const level = numberProp(node, "level", 1);
      const className = classNameFor(node, `zv-heading zv-heading-${level}`);
      const style = styleFor(node);
      const text = stringProp(node, "text");
      if (level === 2) {
        return (
          <h2 className={className} style={style}>
            {text}
          </h2>
        );
      }
      if (level === 3) {
        return (
          <h3 className={className} style={style}>
            {text}
          </h3>
        );
      }
      return (
        <h1 className={className} style={style}>
          {text}
        </h1>
      );
    }
    case "text":
      return (
        <p className={classNameFor(node, "zv-text")} style={styleFor(node)}>
          {stringProp(node, "text")}
        </p>
      );
    case "badge": {
      const variant = stringProp(node, "variant") || "info";
      return (
        <span className={classNameFor(node, `zv-badge zv-badge-${variant}`)} style={styleFor(node)}>
          {stringProp(node, "text")}
        </span>
      );
    }
    case "divider":
      return <hr className={classNameFor(node, "zv-divider")} style={styleFor(node)} />;
    case "metric":
      return (
        <div className={classNameFor(node, "zv-metric")} style={styleFor(node)}>
          <span className="zv-metric-label">{stringProp(node, "label")}</span>
          <span className="zv-metric-value">{String(node.props.value ?? "")}</span>
          {typeof node.props.delta === "string" && (
            <span className="zv-metric-delta">{node.props.delta}</span>
          )}
        </div>
      );
    case "table":
      return <TableNode node={node} />;
    case "image":
      return (
        <img
          className={classNameFor(node, "zv-image")}
          style={styleFor(node)}
          src={stringProp(node, "src")}
          alt={stringProp(node, "alt")}
        />
      );
    case "progress": {
      const max = numberProp(node, "max", 100);
      const value = numberProp(node, "value", 0);
      const percent = max > 0 ? Math.min(100, Math.max(0, (value / max) * 100)) : 0;
      return (
        <div
          className={classNameFor(node, "zv-progress")}
          style={styleFor(node)}
          role="progressbar"
          aria-valuenow={value}
          aria-valuemin={0}
          aria-valuemax={max}
        >
          <div className="zv-progress-bar" style={{ width: `${percent}%` }} />
        </div>
      );
    }
    case "spinner":
      return (
        <div className={classNameFor(node, "zv-spinner-wrap")} style={styleFor(node)} role="status">
          <span className="zv-spinner" aria-hidden="true" />
          <span>{stringProp(node, "label")}</span>
        </div>
      );
    case "button": {
      const variant = stringProp(node, "variant") || "primary";
      return (
        <button
          type="button"
          className={classNameFor(node, `zv-button zv-button-${variant}`)}
          style={styleFor(node)}
          disabled={boolProp(node, "disabled")}
          onClick={() => send(eventMessageFor(node, "click"))}
        >
          {stringProp(node, "label")}
        </button>
      );
    }
    case "text_input":
      return <DraftInputNode node={node} send={send} kind="text" />;
    case "textarea":
      return <DraftInputNode node={node} send={send} kind="textarea" />;
    case "number_input":
      return <DraftInputNode node={node} send={send} kind="number" />;
    case "select":
      return <SelectNode node={node} send={send} />;
    case "checkbox":
      return <CheckboxNode node={node} send={send} />;
    case "slider":
      return <SliderNode node={node} send={send} />;
    case "row":
      return (
        <div className={classNameFor(node, "zv-row")} style={styleFor(node)}>
          {childrenOf(node, send)}
        </div>
      );
    case "column":
      return (
        <div className={classNameFor(node, "zv-column")} style={styleFor(node)}>
          {childrenOf(node, send)}
        </div>
      );
    case "card":
      return (
        <section className={classNameFor(node, "zv-card")} style={styleFor(node)}>
          {typeof node.props.title === "string" && (
            <h3 className="zv-card-title">{node.props.title}</h3>
          )}
          {childrenOf(node, send)}
        </section>
      );
    case "grid": {
      const columns = Math.min(6, Math.max(1, numberProp(node, "columns", 2)));
      return (
        <div
          className={classNameFor(node, `zv-grid zv-grid-cols-${columns}`)}
          style={styleFor(node)}
        >
          {childrenOf(node, send)}
        </div>
      );
    }
    case "modal":
      return <ModalNode node={node} send={send} />;
    default:
      return <p className="zv-text zv-unsupported">Unsupported element: {node.type}</p>;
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
