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
 * textarea commits on blur; select and checkbox commit immediately on
 * change; the slider coalesces during a drag (Phase 9: at most one
 * event per 100 ms, with the final value flushed on release).
 *
 * Phase 4 nodes: `form` (collects its subtree's input values when its
 * submit_button is clicked and sends one `submit` event), `file_upload`
 * (POSTs the file to the session's upload endpoint, then sends the
 * usual `change` event), `stream_output` (text driven by SSE stream
 * events), `tab_group`/`tab` (header buttons fire `click` on the tab
 * node; only the active tab's children render), `sidebar` (split out
 * by TreeView into an <aside>), `dataframe` (header-button children
 * render into the table header; the rest into the footer) and `chart`
 * (inline SVG bar/line). Inputs with an `error` prop render it under
 * the field with aria-invalid + role="alert". While an event reply is
 * outstanding, the clicked button is busy (aria-busy, disabled,
 * spinner) — the app shell passes the set of busy element ids as
 * `busyIds` (Phase 9: a set, so concurrent sends each keep their own
 * button busy until their own reply arrives).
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
  event: "click" | "change" | "close" | "submit",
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

/**
 * The node's optional inline `style` prop, converted to React style form.
 *
 * Only string values are applied: the Python side serialises every
 * style value to a string before it reaches the tree, so a non-string
 * value here means a hand-crafted tree — it is ignored, never coerced
 * (documented in docs/ARCHITECTURE.md, "Styling hooks"). CSS custom
 * properties (names starting with `--`) keep their exact name: React
 * applies them verbatim, and kebab-to-camel conversion would corrupt
 * them (``--zv-accent`` would become ``zvAccent``).
 */
function styleFor(node: UINode): CSSProperties | undefined {
  const raw = node.props.style;
  if (typeof raw !== "object" || raw === null) {
    return undefined;
  }
  const style: Record<string, string> = {};
  for (const [name, value] of Object.entries(raw as Record<string, unknown>)) {
    if (typeof value !== "string") {
      continue;
    }
    style[name.startsWith("--") ? name : kebabToCamel(name)] = value;
  }
  return Object.keys(style).length > 0 ? (style as CSSProperties) : undefined;
}

/** Direction of a metric delta string, for its colour (Phase 6). */
function deltaDirection(delta: string): "up" | "down" | "flat" {
  const trimmed = delta.trim();
  if (trimmed.startsWith("+")) {
    return "up";
  }
  if (trimmed.startsWith("-") || trimmed.startsWith("−")) {
    return "down";
  }
  const numeric = Number.parseFloat(trimmed);
  if (!Number.isNaN(numeric)) {
    if (numeric > 0) {
      return "up";
    }
    if (numeric < 0) {
      return "down";
    }
  }
  return "flat";
}

/** Rendering context threaded through the tree (Phase 4). */
export interface ViewEnv {
  send: SendEvent;
  /**
   * Ids of the buttons whose event replies are outstanding (Phase
   * 9: a set, not a single id — two sends can be in flight at once,
   * and each button stays busy until its own reply arrives).
   */
  busyIds?: ReadonlySet<string>;
  /** Current session id (needed by the file-upload endpoint). */
  sessionId?: string | null;
  /** Reports an upload failure to the app shell's error banner. */
  onUploadError?: (message: string) => void;
}

function childrenOf(node: UINode, env: ViewEnv): ReactNode {
  return (node.children ?? []).map((child) => (
    <NodeView key={child.id} node={child} {...env} />
  ));
}

/** A field's validation error text, if the server attached one. */
function errorOf(node: UINode): string | undefined {
  const error = node.props.error;
  return typeof error === "string" && error ? error : undefined;
}

function FieldError({ error }: { error: string }) {
  return (
    <p className="zv-field-error" role="alert">
      {error}
    </p>
  );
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
  // The last draft this component actually sent (Phase 6 dedupe): an
  // Enter commit is usually followed immediately by a blur (Enter
  // moves on, the field loses focus), and until the server's reply
  // lands, `serverValue` is still the old value — so the blur would
  // send the very same change a second time and run on_change twice.
  const lastSentRef = useRef<string | null>(null);

  // The tree is the source of truth: whenever the server sends a new value
  // for this input, adopt it.
  useEffect(() => {
    setDraft(serverValue);
    lastSentRef.current = null;
  }, [serverValue]);

  // A "change" event is committed on blur (and on Enter for single-line
  // inputs) — not per keystroke, and never twice for the same draft.
  const commit = () => {
    if (draft !== serverValue && draft !== lastSentRef.current) {
      lastSentRef.current = draft;
      send(eventMessageFor(node, "change", draft));
    }
  };

  const error = errorOf(node);
  const shared = {
    id: node.id,
    className: classNameFor(node, kind === "textarea" ? "zv-textarea" : "zv-input"),
    style: styleFor(node),
    disabled: boolProp(node, "disabled"),
    "aria-invalid": error ? true : undefined,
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
      {error && <FieldError error={error} />}
    </div>
  );
}

function SelectNode({ node, send }: { node: UINode; send: SendEvent }) {
  const options = Array.isArray(node.props.options)
    ? node.props.options.filter((option): option is string => typeof option === "string")
    : [];
  const error = errorOf(node);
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
        aria-invalid={error ? true : undefined}
        onChange={(event) => send(eventMessageFor(node, "change", event.target.value))}
      >
        {options.map((option) => (
          <option key={option} value={option}>
            {option}
          </option>
        ))}
      </select>
      {error && <FieldError error={error} />}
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

/** Milliseconds between coalesced slider sends during a drag. */
const SLIDER_SEND_INTERVAL_MS = 100;

function SliderNode({ node, send }: { node: UINode; send: SendEvent }) {
  const min = numberProp(node, "min", 0);
  const max = numberProp(node, "max", 100);
  const serverValue = numberProp(node, "value", min);
  const elementId = node.id;
  // Coalesced commits (Phase 9). A drag fires `change` per pointer
  // movement, and every event costs a full server round-trip +
  // re-render — before Phase 9 a single drag could send dozens. The
  // slider now keeps a local draft so the thumb and readout track
  // the pointer immediately, and coalesces the wire traffic:
  //
  // - during a drag, at most one send per SLIDER_SEND_INTERVAL_MS,
  //   carrying the latest value at that moment;
  // - on release (pointer up, blur, key up) the pending value is
  //   flushed immediately — so the value the user lands on is always
  //   delivered, exactly once (a flush with nothing new to send is a
  //   no-op, and the flush cancels the trailing timer);
  // - the wire semantics are unchanged: one string `change` event,
  //   exactly like any other input.
  const [draft, setDraft] = useState(serverValue);
  const lastSentRef = useRef<string | null>(null);
  const pendingRef = useRef<string | null>(null);
  const timerRef = useRef<number | undefined>(undefined);

  // The tree stays the source of truth — except mid-drag: while a
  // newer value is still pending, the server's echo of our own last
  // coalesced send must not drag the thumb backwards.
  useEffect(() => {
    if (pendingRef.current === null) {
      setDraft(serverValue);
    }
  }, [serverValue]);

  const flush = () => {
    if (timerRef.current !== undefined) {
      window.clearTimeout(timerRef.current);
      timerRef.current = undefined;
    }
    const pending = pendingRef.current;
    pendingRef.current = null;
    if (pending !== null && pending !== lastSentRef.current) {
      lastSentRef.current = pending;
      send({
        type: "event",
        element_id: elementId,
        event: "change",
        value: pending,
      });
    }
  };

  // Never leave a coalescing timer behind on unmount. (Nothing is
  // sent from here: an unmounted slider's element no longer exists
  // server-side, so a late send would only draw an error reply.)
  useEffect(() => {
    return () => {
      if (timerRef.current !== undefined) {
        window.clearTimeout(timerRef.current);
        timerRef.current = undefined;
      }
    };
  }, []);

  const onChange = (event: React.ChangeEvent<HTMLInputElement>) => {
    const value = event.target.value;
    setDraft(Number(value));
    pendingRef.current = value;
    if (timerRef.current === undefined) {
      timerRef.current = window.setTimeout(flush, SLIDER_SEND_INTERVAL_MS);
    }
  };

  return (
    <div className="zv-field">
      <label className="zv-field-label" htmlFor={node.id}>
        {stringProp(node, "label")}
        <span className="zv-slider-value">{draft}</span>
      </label>
      <input
        id={node.id}
        type="range"
        className={classNameFor(node, "zv-slider")}
        style={styleFor(node)}
        min={min}
        max={max}
        value={draft}
        onChange={onChange}
        onPointerUp={flush}
        onBlur={flush}
        onKeyUp={flush}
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

/**
 * Stack of currently open modals, in mount order (Phase 6). Only the
 * topmost (last) modal answers keyboard events: with several modals
 * open, Escape must close just the top one — before Phase 6 every
 * open modal had its own window-level Escape listener, so one press
 * closed them all.
 */
const openModalStack: object[] = [];

/** Elements that can take keyboard focus inside a dialog. */
const FOCUSABLE_SELECTOR =
  'a[href], button:not([disabled]), input:not([disabled]), ' +
  'select:not([disabled]), textarea:not([disabled]), ' +
  '[tabindex]:not([tabindex="-1"])';

function ModalNode({ node, env }: { node: UINode; env: ViewEnv }) {
  const send = env.send;
  const nodeId = node.id;
  const titleId = `${node.id}-title`;
  const close = () => send(eventMessageFor(node, "close"));
  const dialogRef = useRef<HTMLDivElement>(null);

  // Focus management: on open, move focus into the dialog; on close
  // (unmount), restore focus to whatever had it before the dialog opened.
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

  // Focus trap + Escape (Phase 6): while this modal is the topmost
  // open one, Tab/Shift+Tab cycle through its focusable elements and
  // Escape closes only it. Non-topmost modals ignore both keys.
  //
  // The effect is keyed on the modal's stable element id, NOT on the
  // node object (Phase 9): the server sends a fresh tree — fresh node
  // objects — on every render, so depending on `node` tore this
  // effect down and re-registered it on EVERY render, popping and
  // re-pushing the stack entry. When the tree's order differed from
  // the order the modals were opened in, that reshuffled the stack
  // and Escape closed the wrong modal. The id is stable across
  // renders, so the entry now stays where the modal's opening put
  // it; the close message is built from the id directly (it is all
  // the effect needs from the node).
  useEffect(() => {
    const entry = {};
    openModalStack.push(entry);
    const onKeyDown = (event: KeyboardEvent) => {
      if (openModalStack[openModalStack.length - 1] !== entry) {
        return; // another modal is on top of this one
      }
      if (event.key === "Escape") {
        send({ type: "event", element_id: nodeId, event: "close" });
        return;
      }
      if (event.key !== "Tab") {
        return;
      }
      const dialog = dialogRef.current;
      if (!dialog) {
        return;
      }
      const focusable = Array.from(dialog.querySelectorAll<HTMLElement>(FOCUSABLE_SELECTOR));
      const first = focusable[0];
      const last = focusable[focusable.length - 1];
      if (!first || !last) {
        event.preventDefault();
        return;
      }
      const index =
        document.activeElement instanceof HTMLElement
          ? focusable.indexOf(document.activeElement)
          : -1;
      if (event.shiftKey) {
        if (index <= 0) {
          event.preventDefault();
          last.focus();
        }
      } else if (index === -1 || index === focusable.length - 1) {
        event.preventDefault();
        first.focus();
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => {
      const position = openModalStack.indexOf(entry);
      if (position >= 0) {
        openModalStack.splice(position, 1);
      }
      window.removeEventListener("keydown", onKeyDown);
    };
  }, [nodeId, send]);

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
        <div className="zv-modal-body">{childrenOf(node, env)}</div>
      </div>
    </div>
  );
}

/** A button's inner content, with a spinner while its reply is pending. */
function ButtonContent({ node, busy }: { node: UINode; busy: boolean }) {
  return (
    <>
      {busy && <span className="zv-spinner zv-button-spinner" aria-hidden="true" />}
      {stringProp(node, "label")}
    </>
  );
}

function FormNode({ node, env }: { node: UINode; env: ViewEnv }) {
  return (
    <form
      className={classNameFor(node, "zv-form")}
      style={styleFor(node)}
      data-zv-form-id={node.id}
      onSubmit={(event) => event.preventDefault()}
    >
      {childrenOf(node, env)}
    </form>
  );
}

function SubmitButtonNode({ node, env }: { node: UINode; env: ViewEnv }) {
  const busy = env.busyIds?.has(node.id) ?? false;
  const variant = stringProp(node, "variant") || "primary";
  const onClick = (event: React.MouseEvent<HTMLButtonElement>) => {
    // Collect the enclosing form subtree's current input values from
    // the DOM (drafts included) and send them with the submit event.
    const formElement = event.currentTarget.closest<HTMLElement>("[data-zv-form-id]");
    const values: Record<string, string> = {};
    if (formElement) {
      formElement
        .querySelectorAll("input, select, textarea")
        .forEach((element) => {
          if (!element.id) {
            return;
          }
          if (element instanceof HTMLInputElement) {
            if (element.type === "checkbox") {
              values[element.id] = element.checked ? "true" : "false";
            } else if (element.type !== "file") {
              // Files travel via the upload endpoint, never as values.
              values[element.id] = element.value;
            }
          } else if (
            element instanceof HTMLSelectElement ||
            element instanceof HTMLTextAreaElement
          ) {
            values[element.id] = element.value;
          }
        });
    }
    env.send({ type: "event", element_id: node.id, event: "submit", values });
  };
  return (
    <button
      type="button"
      className={classNameFor(node, `zv-button zv-button-${variant}`)}
      style={styleFor(node)}
      disabled={boolProp(node, "disabled") || busy}
      aria-busy={busy || undefined}
      onClick={onClick}
    >
      <ButtonContent node={node} busy={busy} />
    </button>
  );
}

function FileUploadNode({ node, env }: { node: UINode; env: ViewEnv }) {
  const metadata =
    typeof node.props.value === "object" && node.props.value !== null
      ? (node.props.value as { name?: unknown; size?: unknown })
      : null;
  const onChange = (event: React.ChangeEvent<HTMLInputElement>) => {
    const file = event.target.files?.[0];
    if (!file) {
      return;
    }
    if (!env.sessionId) {
      env.onUploadError?.("Not connected to the server — the upload was not sent.");
      return;
    }
    const body = new FormData();
    body.append("file", file);
    body.append("element_id", node.id);
    void (async () => {
      try {
        // The element id also travels as a query parameter so the
        // server can apply its Content-Length size pre-check to this
        // element's limit before parsing the multipart body.
        const response = await fetch(
          `/api/sessions/${env.sessionId}/upload?element_id=${encodeURIComponent(node.id)}`,
          {
            method: "POST",
            body,
          },
        );
        if (!response.ok) {
          let message = `Upload failed (HTTP ${response.status})`;
          try {
            const payload = (await response.json()) as { error?: unknown };
            if (typeof payload.error === "string") {
              message = payload.error;
            }
          } catch {
            // Keep the HTTP-status message.
          }
          env.onUploadError?.(message);
          return;
        }
        // The file is stored server-side; the normal change event now
        // runs on_change and re-renders through the usual dispatch.
        env.send(eventMessageFor(node, "change", file.name));
      } catch {
        env.onUploadError?.("Upload failed — could not reach the server.");
      }
    })();
  };
  return (
    <div className="zv-field">
      <label className="zv-field-label" htmlFor={node.id}>
        {stringProp(node, "label")}
      </label>
      <input
        id={node.id}
        type="file"
        className={classNameFor(node, "zv-upload")}
        style={styleFor(node)}
        accept={stringProp(node, "accept") || undefined}
        onChange={onChange}
      />
      {metadata && typeof metadata.name === "string" && (
        <span className="zv-file-info">
          {metadata.name}
          {typeof metadata.size === "number" ? ` — ${metadata.size} bytes` : ""}
        </span>
      )}
    </div>
  );
}

function TabGroupNode({ node, env }: { node: UINode; env: ViewEnv }) {
  const tabs = node.children ?? [];
  const active = tabs.find((tab) => tab.props.active === true) ?? tabs[0];
  return (
    <div className={classNameFor(node, "zv-tabs")} style={styleFor(node)}>
      <div className="zv-tab-headers" role="tablist">
        {tabs.map((tab) => (
          <button
            key={tab.id}
            type="button"
            role="tab"
            aria-selected={tab === active}
            className="zv-tab-header"
            onClick={() => env.send(eventMessageFor(tab, "click"))}
          >
            {stringProp(tab, "label")}
          </button>
        ))}
      </div>
      <div className="zv-tab-panel" role="tabpanel">
        {active ? childrenOf(active, env) : null}
      </div>
    </div>
  );
}

function DataframeNode({ node, env }: { node: UINode; env: ViewEnv }) {
  const columns = Array.isArray(node.props.columns)
    ? node.props.columns.map((column) => String(column))
    : [];
  const rows = Array.isArray(node.props.rows) ? node.props.rows : [];
  const kids = node.children ?? [];
  // Wire contract (see Page.dataframe): the first `columns.length`
  // children are the header buttons; the rest form the footer.
  const headerButtons = kids.slice(0, columns.length);
  const footer = kids.slice(columns.length);
  return (
    <div className={classNameFor(node, "zv-dataframe")} style={styleFor(node)}>
      <div className="zv-table-wrap">
        <table className="zv-table">
          <thead>
            <tr>
              {columns.map((column, index) => (
                <th key={`${column}-${index}`} scope="col">
                  {headerButtons[index] ? (
                    <NodeView node={headerButtons[index]} {...env} />
                  ) : (
                    column
                  )}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {rows.map((row, rowIndex) => (
              <tr key={rowIndex}>
                {(Array.isArray(row) ? row : []).map((cell, cellIndex) => (
                  <td key={cellIndex}>
                    {cell === null || cell === undefined ? "" : String(cell)}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {footer.length > 0 && (
        <div className="zv-dataframe-footer">
          {footer.map((child) => (
            <NodeView key={child.id} node={child} {...env} />
          ))}
        </div>
      )}
    </div>
  );
}

interface ChartPoint {
  label: string;
  value: number;
}

function ChartNode({ node }: { node: UINode }) {
  const rawData = Array.isArray(node.props.data) ? node.props.data : [];
  const data: ChartPoint[] = rawData
    .filter(
      (point): point is ChartPoint =>
        typeof point === "object" &&
        point !== null &&
        typeof (point as ChartPoint).label === "string" &&
        typeof (point as ChartPoint).value === "number",
    )
    .map((point) => ({ label: point.label, value: point.value }));
  const kind = stringProp(node, "kind") || "bar";
  const title = stringProp(node, "title");
  const width = 320;
  const height = 180;
  const pad = 24;
  const values = data.map((point) => point.value);
  const minValue = Math.min(0, ...values);
  const maxValue = Math.max(0, ...values);
  const range = maxValue - minValue || 1;
  const y = (value: number) =>
    height - pad - ((value - minValue) / range) * (height - 2 * pad);
  const summary = `${title || (kind === "bar" ? "Bar chart" : "Line chart")}: ${data
    .map((point) => `${point.label} ${point.value}`)
    .join(", ")}`;
  return (
    <figure className={classNameFor(node, "zv-chart")} style={styleFor(node)}>
      {title && <figcaption className="zv-chart-title">{title}</figcaption>}
      <svg viewBox={`0 0 ${width} ${height}`} role="img" aria-label={summary}>
        <title>{summary}</title>
        <line
          className="zv-chart-axis"
          x1={pad}
          y1={y(0)}
          x2={width - pad}
          y2={y(0)}
        />
        {kind === "bar"
          ? data.map((point, index) => {
              const band = (width - 2 * pad) / Math.max(1, data.length);
              const barWidth = band * 0.6;
              const top = y(Math.max(point.value, 0));
              const barHeight = Math.abs(y(point.value) - y(0));
              return (
                <rect
                  key={`${point.label}-${index}`}
                  className="zv-chart-bar"
                  x={pad + band * index + (band - barWidth) / 2}
                  y={top}
                  width={barWidth}
                  height={barHeight}
                />
              );
            })
          : data.length > 0 && (
              <>
                <polyline
                  className="zv-chart-line"
                  points={data
                    .map((point, index) => {
                      const x =
                        data.length === 1
                          ? width / 2
                          : pad + (index * (width - 2 * pad)) / (data.length - 1);
                      return `${x},${y(point.value)}`;
                    })
                    .join(" ")}
                />
                {data.map((point, index) => {
                  const x =
                    data.length === 1
                      ? width / 2
                      : pad + (index * (width - 2 * pad)) / (data.length - 1);
                  return (
                    <circle
                      key={`${point.label}-${index}`}
                      className="zv-chart-point"
                      cx={x}
                      cy={y(point.value)}
                      r={3}
                    />
                  );
                })}
              </>
            )}
      </svg>
      <table className="zv-visually-hidden">
        <tbody>
          {data.map((point, index) => (
            <tr key={`${point.label}-${index}`}>
              <th scope="row">{point.label}</th>
              <td>{point.value}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </figure>
  );
}

export function NodeView({
  node,
  send,
  busyIds,
  sessionId,
  onUploadError,
}: {
  node: UINode;
  send: SendEvent;
  busyIds?: ReadonlySet<string>;
  sessionId?: string | null;
  onUploadError?: (message: string) => void;
}) {
  const env: ViewEnv = { send, busyIds, sessionId, onUploadError };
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
    case "metric": {
      const delta = typeof node.props.delta === "string" ? node.props.delta : null;
      return (
        <div className={classNameFor(node, "zv-metric")} style={styleFor(node)}>
          <span className="zv-metric-label">{stringProp(node, "label")}</span>
          <span className="zv-metric-value">{String(node.props.value ?? "")}</span>
          {delta !== null && (
            <span className={`zv-metric-delta zv-metric-delta-${deltaDirection(delta)}`}>
              {delta}
            </span>
          )}
        </div>
      );
    }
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
      const busy = busyIds?.has(node.id) ?? false;
      return (
        <button
          type="button"
          className={classNameFor(node, `zv-button zv-button-${variant}`)}
          style={styleFor(node)}
          disabled={boolProp(node, "disabled") || busy}
          aria-busy={busy || undefined}
          onClick={() => send(eventMessageFor(node, "click"))}
        >
          <ButtonContent node={node} busy={busy} />
        </button>
      );
    }
    case "submit_button":
      return <SubmitButtonNode node={node} env={env} />;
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
    case "file_upload":
      return <FileUploadNode node={node} env={env} />;
    case "stream_output":
      return (
        <div className={classNameFor(node, "zv-stream-output")} style={styleFor(node)}>
          {stringProp(node, "text")}
        </div>
      );
    case "form":
      return <FormNode node={node} env={env} />;
    case "tab_group":
      return <TabGroupNode node={node} env={env} />;
    case "tab":
      // A tab rendered outside its group (should not happen): show its
      // children directly rather than dropping them.
      return <div className="zv-tab-panel">{childrenOf(node, env)}</div>;
    case "sidebar":
      return (
        <aside className={classNameFor(node, "zv-sidebar")} style={styleFor(node)}>
          {childrenOf(node, env)}
        </aside>
      );
    case "dataframe":
      return <DataframeNode node={node} env={env} />;
    case "chart":
      return <ChartNode node={node} />;
    case "row":
      return (
        <div className={classNameFor(node, "zv-row")} style={styleFor(node)}>
          {childrenOf(node, env)}
        </div>
      );
    case "column":
      return (
        <div className={classNameFor(node, "zv-column")} style={styleFor(node)}>
          {childrenOf(node, env)}
        </div>
      );
    case "card":
      return (
        <section className={classNameFor(node, "zv-card")} style={styleFor(node)}>
          {typeof node.props.title === "string" && (
            <h3 className="zv-card-title">{node.props.title}</h3>
          )}
          {childrenOf(node, env)}
        </section>
      );
    case "grid": {
      const columns = Math.min(6, Math.max(1, numberProp(node, "columns", 2)));
      return (
        <div
          className={classNameFor(node, `zv-grid zv-grid-cols-${columns}`)}
          style={styleFor(node)}
        >
          {childrenOf(node, env)}
        </div>
      );
    }
    case "modal":
      return <ModalNode node={node} env={env} />;
    default:
      return <p className="zv-text zv-unsupported">Unsupported element: {node.type}</p>;
  }
}

export function TreeView({
  tree,
  send,
  busyIds,
  sessionId,
  onUploadError,
}: {
  tree: UITree;
  send: SendEvent;
  busyIds?: ReadonlySet<string>;
  sessionId?: string | null;
  onUploadError?: (message: string) => void;
}) {
  const env: ViewEnv = { send, busyIds, sessionId, onUploadError };
  const sidebars = tree.children.filter((node) => node.type === "sidebar");
  if (sidebars.length === 0) {
    return (
      <div className="zv-page">
        {tree.children.map((node) => (
          <NodeView key={node.id} node={node} {...env} />
        ))}
      </div>
    );
  }
  // App-shell layout: top-level sidebar nodes become the aside column;
  // everything else is the main column (see Page.sidebar).
  const main = tree.children.filter((node) => node.type !== "sidebar");
  return (
    <div className="zv-layout">
      {sidebars.map((node) => (
        <NodeView key={node.id} node={node} {...env} />
      ))}
      <div className="zv-page zv-main">
        {main.map((node) => (
          <NodeView key={node.id} node={node} {...env} />
        ))}
      </div>
    </div>
  );
}
