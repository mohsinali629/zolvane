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
 * the field with aria-invalid, aria-describedby pointing at the error
 * element, and role="alert" (M1a). Tabs follow the ARIA tabs pattern
 * with manual activation (M1a): one roving tab stop, ArrowLeft/Right
 * and Home/End move focus without dispatching, Enter/Space/click
 * activate through the button's native click. When a form submit's
 * reply lands, focus moves to the first invalid field, or back to the
 * submit button on success — never left on <body> (M1a). While an
 * event reply is
 * outstanding, the clicked button is busy (aria-busy, disabled,
 * spinner) — the app shell passes the set of busy element ids as
 * `busyIds` (Phase 9: a set, so concurrent sends each keep their own
 * button busy until their own reply arrives).
 *
 * M1c nodes: `alert` (inline status; error is role="alert", other
 * variants role="status", variant named for screen readers),
 * `empty_state` (role="status" no-results panel), `form_error_summary`
 * (server-prepended to opted-in forms; one focus-moving link per
 * failing field), button `selected` (selection styling +
 * aria-current), and the form dirty indicator (text-like drafts
 * report dirty state up to FormNode; no event traffic).
 *
 * M4 component nodes (ADR 0018): `radio_group` (APG radio pattern —
 * roving tab stop, arrows move and select), `switch`
 * (role="switch", Space/Enter toggles) and `menu`/`menu_item`
 * (APG menu button; items are real child nodes so dispatch's
 * rendered-tree check covers them; open state is frontend-local).
 * Radio/switch commit immediately like select/checkbox and expose
 * their value via `data-zv-value` for form-submit collection.
 */

import {
  useCallback,
  useEffect,
  useRef,
  useState,
  type CSSProperties,
  type ReactNode,
} from "react";
import {
  firstEnabledIndex,
  lastEnabledIndex,
  menuKeyAction,
  radioKeyAction,
  typeaheadIndex,
} from "./keyboard";
import { withBase } from "./base";
import type { ClientEventMessage, SendEvent, UINode, UITree } from "./types";

export function eventMessageFor(
  node: UINode,
  event: "click" | "change" | "close" | "submit",
  value?: string,
): ClientEventMessage {
  const message: ClientEventMessage = {
    type: "event",
    element_id: node.id,
    event,
  };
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
  return name.replace(/-([a-z])/g, (_match, letter: string) =>
    letter.toUpperCase(),
  );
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
  /**
   * Adopts a rotated session id reported by the upload response
   * (M3b): the server may rotate the id on activity, and every
   * response that can carry the current id does.
   */
  onSessionId?: (sessionId: string) => void;
  /**
   * Reports a text-like field's draft-dirty state to the enclosing
   * form (M1c dirty indicator). Installed by FormNode; fields
   * outside a form report to nobody.
   */
  onFieldDirty?: (elementId: string, dirty: boolean) => void;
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

/** DOM id of a field's error element (the aria-describedby target). */
function errorIdFor(node: UINode): string {
  return `${node.id}-error`;
}

function FieldError({ node, error }: { node: UINode; error: string }) {
  return (
    <p className="zv-field-error" role="alert" id={errorIdFor(node)}>
      {error}
    </p>
  );
}

/** A field's help text (M4 radio/switch), if the author gave one. */
function helpOf(node: UINode): string | undefined {
  const help = node.props.help;
  return typeof help === "string" && help ? help : undefined;
}

function FieldHelp({ node, help }: { node: UINode; help: string }) {
  return (
    <p className="zv-field-help" id={`${node.id}-help`}>
      {help}
    </p>
  );
}

/** aria-describedby value linking a field to its help and/or error. */
function describedByFor(
  node: UINode,
  error: string | undefined,
): string | undefined {
  const ids: string[] = [];
  if (helpOf(node)) {
    ids.push(`${node.id}-help`);
  }
  if (error) {
    ids.push(errorIdFor(node));
  }
  return ids.length > 0 ? ids.join(" ") : undefined;
}

/** A text-like input with a local draft; commits per the commit model. */
function DraftInputNode({
  node,
  send,
  kind,
  onFieldDirty,
}: {
  node: UINode;
  send: SendEvent;
  kind: "text" | "number" | "textarea";
  onFieldDirty?: (elementId: string, dirty: boolean) => void;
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

  // Dirty reporting (M1c): the enclosing form's unsaved-changes
  // indicator counts fields whose draft differs from the last
  // server-known value. Cleanup reports clean, so a field that
  // unmounts (record switch, conditional removal) never leaves a
  // stale dirty count behind.
  const dirty = draft !== serverValue;
  useEffect(() => {
    onFieldDirty?.(node.id, dirty);
    return () => onFieldDirty?.(node.id, false);
  }, [dirty, node.id, onFieldDirty]);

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
    className: classNameFor(
      node,
      kind === "textarea" ? "zv-textarea" : "zv-input",
    ),
    style: styleFor(node),
    disabled: boolProp(node, "disabled"),
    "aria-invalid": error ? true : undefined,
    "aria-describedby": error ? errorIdFor(node) : undefined,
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
      {error && <FieldError node={node} error={error} />}
    </div>
  );
}

function SelectNode({ node, send }: { node: UINode; send: SendEvent }) {
  const options = Array.isArray(node.props.options)
    ? node.props.options.filter(
        (option): option is string => typeof option === "string",
      )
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
        aria-describedby={error ? errorIdFor(node) : undefined}
        onChange={(event) =>
          send(eventMessageFor(node, "change", event.target.value))
        }
      >
        {options.map((option) => (
          <option key={option} value={option}>
            {option}
          </option>
        ))}
      </select>
      {error && <FieldError node={node} error={error} />}
    </div>
  );
}

function CheckboxNode({ node, send }: { node: UINode; send: SendEvent }) {
  const error = errorOf(node);
  return (
    <>
      <label
        className={classNameFor(node, "zv-checkbox")}
        style={styleFor(node)}
        htmlFor={node.id}
      >
        <input
          id={node.id}
          type="checkbox"
          checked={boolProp(node, "value")}
          aria-invalid={error ? true : undefined}
          aria-describedby={error ? errorIdFor(node) : undefined}
          onChange={(event) =>
            send(
              eventMessageFor(
                node,
                "change",
                event.target.checked ? "true" : "false",
              ),
            )
          }
        />
        <span>{stringProp(node, "label")}</span>
      </label>
      {error && <FieldError node={node} error={error} />}
    </>
  );
}

interface RadioOptionView {
  label: string;
  value: string;
  disabled: boolean;
}

function radioOptionsOf(node: UINode): RadioOptionView[] {
  if (!Array.isArray(node.props.options)) {
    return [];
  }
  const options: RadioOptionView[] = [];
  for (const raw of node.props.options) {
    if (typeof raw === "string") {
      options.push({ label: raw, value: raw, disabled: false });
    } else if (typeof raw === "object" && raw !== null) {
      const entry = raw as {
        label?: unknown;
        value?: unknown;
        disabled?: unknown;
      };
      if (typeof entry.value === "string") {
        options.push({
          label: typeof entry.label === "string" ? entry.label : entry.value,
          value: entry.value,
          disabled: entry.disabled === true,
        });
      }
    }
  }
  return options;
}

/**
 * Radio group (M4, ADR 0018): the APG radio pattern. The server
 * value is authoritative (aria-checked follows the tree); focus is
 * local. Exactly one enabled option is the tab stop — the checked
 * one, or the focused one while arrowing. Arrows move and select
 * in one gesture (the APG radio model, unlike manual-activation
 * tabs), wrapping and skipping disabled options; Home/End jump;
 * Space selects the focused option. A change is sent at most once
 * per target value until the server's reply lands, so the native
 * button activation that follows a handled Space cannot double-send.
 */
function RadioGroupNode({ node, send }: { node: UINode; send: SendEvent }) {
  const options = radioOptionsOf(node);
  const serverValue = stringProp(node, "value");
  const groupDisabled = boolProp(node, "disabled");
  const navigable = options.map((option) => ({
    disabled: groupDisabled || option.disabled,
  }));
  const checkedIndex = options.findIndex(
    (option) => option.value === serverValue,
  );
  const [focusedIndex, setFocusedIndex] = useState<number | null>(null);
  const optionRefs = useRef(new Map<number, HTMLButtonElement>());
  const lastSentRef = useRef<string | null>(null);
  useEffect(() => {
    lastSentRef.current = null;
  }, [serverValue]);

  const tabStopIndex =
    focusedIndex !== null && !navigable[focusedIndex]?.disabled
      ? focusedIndex
      : checkedIndex >= 0 && !navigable[checkedIndex]?.disabled
        ? checkedIndex
        : firstEnabledIndex(navigable);

  const select = (index: number) => {
    const option = options[index];
    if (!option || navigable[index]?.disabled) {
      return;
    }
    setFocusedIndex(index);
    optionRefs.current.get(index)?.focus();
    if (option.value !== serverValue && option.value !== lastSentRef.current) {
      lastSentRef.current = option.value;
      send(eventMessageFor(node, "change", option.value));
    }
  };

  const error = errorOf(node);
  const help = helpOf(node);
  return (
    <div className="zv-field">
      <span className="zv-field-label" id={`${node.id}-label`}>
        {stringProp(node, "label")}
      </span>
      <div
        id={node.id}
        role="radiogroup"
        aria-labelledby={`${node.id}-label`}
        aria-invalid={error ? true : undefined}
        aria-describedby={describedByFor(node, error)}
        aria-disabled={groupDisabled || undefined}
        tabIndex={-1}
        data-zv-value={serverValue}
        className={classNameFor(node, "zv-radio-group")}
        style={styleFor(node)}
        onBlur={(event) => {
          // Focus left the group: the roving stop resets to the
          // checked option so re-entry lands there (APG).
          if (
            !event.currentTarget.contains(event.relatedTarget as Node | null)
          ) {
            setFocusedIndex(null);
          }
        }}
      >
        {options.map((option, index) => (
          <button
            key={option.value}
            ref={(element) => {
              if (element) {
                optionRefs.current.set(index, element);
              } else {
                optionRefs.current.delete(index);
              }
            }}
            type="button"
            role="radio"
            aria-checked={index === checkedIndex}
            disabled={navigable[index]?.disabled}
            tabIndex={index === tabStopIndex ? 0 : -1}
            className={`zv-radio-option${
              index === checkedIndex ? " zv-radio-option-checked" : ""
            }`}
            onFocus={() => setFocusedIndex(index)}
            onClick={() => select(index)}
            onKeyDown={(event) => {
              const rtl =
                event.currentTarget.closest("[dir]")?.getAttribute("dir") ===
                  "rtl" ||
                window.getComputedStyle(event.currentTarget).direction ===
                  "rtl";
              const action = radioKeyAction(event.key, navigable, index, rtl);
              if (!action) {
                return;
              }
              event.preventDefault();
              select(action.index);
            }}
          >
            <span className="zv-radio-dot" aria-hidden="true" />
            <span>{option.label}</span>
          </button>
        ))}
      </div>
      {help && <FieldHelp node={node} help={help} />}
      {error && <FieldError node={node} error={error} />}
    </div>
  );
}

/**
 * Switch (M4, ADR 0018): role="switch" with aria-checked following
 * the server value. Space/Enter toggle explicitly (preventDefault
 * stops the native button activation from firing a second click),
 * click toggles too, and a per-target guard dedupes any activation
 * pair that still slips through before the reply lands.
 */
function SwitchNode({ node, send }: { node: UINode; send: SendEvent }) {
  const serverValue = boolProp(node, "value");
  const disabled = boolProp(node, "disabled");
  const lastSentRef = useRef<string | null>(null);
  useEffect(() => {
    lastSentRef.current = null;
  }, [serverValue]);

  const toggle = () => {
    if (disabled) {
      return;
    }
    const target = serverValue ? "false" : "true";
    if (lastSentRef.current === target) {
      return;
    }
    lastSentRef.current = target;
    send(eventMessageFor(node, "change", target));
  };

  const error = errorOf(node);
  const help = helpOf(node);
  return (
    <div className="zv-field">
      <button
        id={node.id}
        type="button"
        role="switch"
        aria-checked={serverValue}
        aria-invalid={error ? true : undefined}
        aria-describedby={describedByFor(node, error)}
        disabled={disabled}
        data-zv-value={serverValue ? "true" : "false"}
        className={classNameFor(node, "zv-switch")}
        style={styleFor(node)}
        onClick={toggle}
        onKeyDown={(event) => {
          if (event.key === " " || event.key === "Enter") {
            event.preventDefault();
            toggle();
          }
        }}
      >
        <span className="zv-switch-track" aria-hidden="true">
          <span className="zv-switch-thumb" />
        </span>
        <span>{stringProp(node, "label")}</span>
      </button>
      {help && <FieldHelp node={node} help={help} />}
      {error && <FieldError node={node} error={error} />}
    </div>
  );
}

/**
 * Menu button (M4, ADR 0018): the APG menu pattern. Items are the
 * menu node's children (real tree nodes with their own ids), so
 * activation is an ordinary `click` dispatch on the item node.
 * Open/closed and the active item are frontend-local state — a
 * server re-render never reopens a closed menu. The button opens
 * on click / Enter / Space (native click) focusing the first
 * enabled item, ArrowDown/ArrowUp open to first/last; inside the
 * menu arrows cycle skipping disabled items, Home/End jump,
 * printable keys typeahead, Escape closes and refocuses the
 * button, Tab closes and moves focus on from the button,
 * click-outside closes, and activation closes, dispatches, and
 * refocuses the button.
 */
function MenuNode({ node, env }: { node: UINode; env: ViewEnv }) {
  const items = node.children ?? [];
  const navigable = items.map((item) => ({
    disabled: boolProp(item, "disabled"),
  }));
  const disabled = boolProp(node, "disabled");
  const variant = stringProp(node, "variant") || "secondary";
  const busy = items.some((item) => env.busyIds?.has(item.id));
  const [open, setOpen] = useState(false);
  const [activeIndex, setActiveIndex] = useState(-1);
  const wrapRef = useRef<HTMLDivElement>(null);
  const buttonRef = useRef<HTMLButtonElement>(null);
  const itemRefs = useRef(new Map<number, HTMLButtonElement>());
  const pendingFocusRef = useRef<number | null>(null);
  const typeaheadRef = useRef<{ query: string; at: number }>({
    query: "",
    at: 0,
  });

  const focusItem = (index: number) => {
    setActiveIndex(index);
    itemRefs.current.get(index)?.focus();
  };

  const openMenu = (focusIndex: number) => {
    pendingFocusRef.current = focusIndex;
    setOpen(true);
  };

  const closeMenu = (refocusButton: boolean) => {
    setOpen(false);
    setActiveIndex(-1);
    pendingFocusRef.current = null;
    if (refocusButton) {
      buttonRef.current?.focus();
    }
  };

  // Focus the item the opening gesture asked for, once it renders.
  useEffect(() => {
    if (open && pendingFocusRef.current !== null) {
      const index = pendingFocusRef.current;
      pendingFocusRef.current = null;
      if (index >= 0) {
        focusItem(index);
      }
    }
  });

  // A menu disabled by a re-render while open closes quietly.
  useEffect(() => {
    if (disabled && open) {
      setOpen(false);
      setActiveIndex(-1);
    }
  }, [disabled, open]);

  // Click-outside closes without stealing focus.
  useEffect(() => {
    if (!open) {
      return;
    }
    const onPointerDown = (event: PointerEvent) => {
      if (
        event.target instanceof Node &&
        wrapRef.current &&
        !wrapRef.current.contains(event.target)
      ) {
        setOpen(false);
        setActiveIndex(-1);
      }
    };
    document.addEventListener("pointerdown", onPointerDown);
    return () => document.removeEventListener("pointerdown", onPointerDown);
  }, [open]);

  const activate = (item: UINode) => {
    if (boolProp(item, "disabled")) {
      return;
    }
    closeMenu(true);
    env.send(eventMessageFor(item, "click"));
  };

  return (
    <div ref={wrapRef} className="zv-menu-wrap">
      <button
        ref={buttonRef}
        id={node.id}
        type="button"
        aria-haspopup="menu"
        aria-expanded={open}
        aria-controls={`${node.id}-menu`}
        disabled={disabled || busy}
        aria-busy={busy || undefined}
        className={classNameFor(node, `zv-button zv-button-${variant}`)}
        style={styleFor(node)}
        onClick={() => {
          if (open) {
            closeMenu(false);
          } else {
            openMenu(firstEnabledIndex(navigable));
          }
        }}
        onKeyDown={(event) => {
          if (event.key === "ArrowDown") {
            event.preventDefault();
            openMenu(firstEnabledIndex(navigable));
          } else if (event.key === "ArrowUp") {
            event.preventDefault();
            openMenu(lastEnabledIndex(navigable));
          } else if (event.key === "Escape" && open) {
            event.preventDefault();
            closeMenu(false);
          }
        }}
      >
        {busy && (
          <span className="zv-spinner zv-button-spinner" aria-hidden="true" />
        )}
        {stringProp(node, "label")}
        <span className="zv-menu-chevron" aria-hidden="true">
          ▾
        </span>
      </button>
      {open && (
        <div
          id={`${node.id}-menu`}
          role="menu"
          aria-labelledby={node.id}
          className="zv-menu"
          onKeyDown={(event) => {
            if (event.ctrlKey || event.metaKey || event.altKey) {
              return;
            }
            const action = menuKeyAction(event.key, navigable, activeIndex);
            if (!action) {
              return;
            }
            if (action.type === "move") {
              event.preventDefault();
              focusItem(action.index);
            } else if (action.type === "close-refocus") {
              event.preventDefault();
              closeMenu(true);
            } else if (action.type === "close-tab") {
              // Close and put focus on the button, then let the
              // browser's default Tab move on from there.
              closeMenu(true);
            } else {
              event.preventDefault();
              const now = Date.now();
              const buffer =
                now - typeaheadRef.current.at > 500
                  ? action.query
                  : typeaheadRef.current.query + action.query;
              typeaheadRef.current = { query: buffer, at: now };
              const index = typeaheadIndex(
                items.map((item) => stringProp(item, "label")),
                navigable,
                activeIndex,
                buffer,
              );
              if (index >= 0) {
                focusItem(index);
              }
            }
          }}
        >
          {items.map((item, index) => (
            <button
              key={item.id}
              ref={(element) => {
                if (element) {
                  itemRefs.current.set(index, element);
                } else {
                  itemRefs.current.delete(index);
                }
              }}
              type="button"
              role="menuitem"
              tabIndex={-1}
              disabled={boolProp(item, "disabled")}
              className={`zv-menu-item${
                boolProp(item, "danger") ? " zv-menu-item-danger" : ""
              }`}
              onFocus={() => setActiveIndex(index)}
              onClick={() => activate(item)}
            >
              {stringProp(item, "label")}
            </button>
          ))}
        </div>
      )}
    </div>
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

  const error = errorOf(node);
  return (
    <div className="zv-field">
      <label className="zv-field-label" htmlFor={node.id}>
        {stringProp(node, "label")}
        <span className="zv-slider-value">{draft}</span>
      </label>
      <input
        id={node.id}
        type="range"
        aria-invalid={error ? true : undefined}
        aria-describedby={error ? errorIdFor(node) : undefined}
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
      {error && <FieldError node={node} error={error} />}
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
                <td key={cellIndex}>
                  {cell === null || cell === undefined ? "" : String(cell)}
                </td>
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
  "a[href], button:not([disabled]), input:not([disabled]), " +
  "select:not([disabled]), textarea:not([disabled]), " +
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
      document.activeElement instanceof HTMLElement
        ? document.activeElement
        : null;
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
      const focusable = Array.from(
        dialog.querySelectorAll<HTMLElement>(FOCUSABLE_SELECTOR),
      );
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
          <button
            type="button"
            className="zv-modal-close"
            aria-label="Close dialog"
            onClick={close}
          >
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
      {busy && (
        <span className="zv-spinner zv-button-spinner" aria-hidden="true" />
      )}
      {stringProp(node, "label")}
    </>
  );
}

function FormNode({ node, env }: { node: UINode; env: ViewEnv }) {
  const formRef = useRef<HTMLFormElement>(null);
  // Element id of a submit whose reply has not landed yet (M1a).
  // While the reply is outstanding the submit button is busy and
  // disabled, which drops keyboard focus to <body>; when the reply
  // arrives focus must land somewhere deliberate instead: the first
  // invalid field after a validation failure (its label + linked
  // error are announced, and the user is where the fix happens —
  // chosen over an error summary, which would be new UI the server
  // knows nothing about), or back on the submit button after a
  // successful save (the toast announces the outcome).
  const pendingSubmitRef = useRef<string | null>(null);
  // Fields currently holding an unsaved draft (M1c dirty indicator).
  // Text-like inputs report through onFieldDirty; the callback
  // identity is stable so their reporting effects do not churn.
  const [dirtyIds, setDirtyIds] = useState<ReadonlySet<string>>(
    () => new Set(),
  );
  const onFieldDirty = useCallback((elementId: string, dirty: boolean) => {
    setDirtyIds((current) => {
      if (current.has(elementId) === dirty) {
        return current;
      }
      const next = new Set(current);
      if (dirty) {
        next.add(elementId);
      } else {
        next.delete(elementId);
      }
      return next;
    });
  }, []);
  const baseSend = env.send;
  // Stable wrapper identity (Phase 9 lesson): children such as modals
  // key effects on `send`, so a fresh closure per render would tear
  // those effects down on every tree.
  const send = useCallback(
    (message: ClientEventMessage) => {
      if (message.event === "submit") {
        pendingSubmitRef.current = message.element_id;
      }
      baseSend(message);
    },
    [baseSend],
  );

  // Runs after every render; resolves only once the submit's busy
  // state has cleared, which is how the app shell signals that the
  // reply (tree, patch or error) for this submit has landed.
  useEffect(() => {
    const pending = pendingSubmitRef.current;
    if (pending === null || env.busyIds?.has(pending)) {
      return;
    }
    pendingSubmitRef.current = null;
    const form = formRef.current;
    if (!form) {
      return;
    }
    // Do not steal focus the user has deliberately moved elsewhere
    // while a slow reply was outstanding. Focus on <body> (dropped
    // by the busy-disable) or still inside the form is ours to place.
    const active = document.activeElement;
    if (active && active !== document.body && !form.contains(active)) {
      return;
    }
    const invalid = form.querySelector<HTMLElement>(
      '[aria-invalid="true"]:not([disabled])',
    );
    const submit = Array.from(
      form.querySelectorAll<HTMLElement>("[data-zv-submit-id]"),
    ).find((element) => element.dataset.zvSubmitId === pending);
    const target =
      invalid ??
      (submit && !submit.hasAttribute("disabled") ? submit : undefined) ??
      form.querySelector<HTMLElement>(FOCUSABLE_SELECTOR) ??
      form;
    target.focus();
  });

  return (
    <form
      ref={formRef}
      tabIndex={-1}
      className={classNameFor(node, "zv-form")}
      style={styleFor(node)}
      data-zv-form-id={node.id}
      onSubmit={(event) => event.preventDefault()}
    >
      {childrenOf(node, { ...env, send, onFieldDirty })}
      {boolProp(node, "dirty_indicator") && dirtyIds.size > 0 && (
        <p className="zv-form-dirty" role="status">
          <span className="zv-form-dirty-dot" aria-hidden="true" />
          {dirtyIds.size === 1
            ? "1 unsaved change"
            : `${dirtyIds.size} unsaved changes`}
        </p>
      )}
    </form>
  );
}

/**
 * Form error summary (M1c): the server prepends this node to a form
 * that opted in with `error_summary=True` while fields have errors.
 * One link per failing field; activating a link moves focus to the
 * field (the href keeps it a real link for keyboard/AT, the click
 * handler does the focusing a bare fragment jump would not).
 * `role="alert"` announces the summary when it appears in a reply;
 * the M1a focus move to the first invalid field still happens.
 */
function FormErrorSummaryNode({ node }: { node: UINode }) {
  const raw = Array.isArray(node.props.errors) ? node.props.errors : [];
  const errors = raw.filter(
    (entry): entry is { field_id: string; label: string; message: string } =>
      typeof entry === "object" &&
      entry !== null &&
      typeof (entry as { field_id?: unknown }).field_id === "string" &&
      typeof (entry as { label?: unknown }).label === "string" &&
      typeof (entry as { message?: unknown }).message === "string",
  );
  if (errors.length === 0) {
    return null;
  }
  return (
    <div className="zv-form-error-summary" role="alert">
      <p className="zv-form-error-summary-title">
        {errors.length === 1
          ? "There is 1 error in this form"
          : `There are ${errors.length} errors in this form`}
      </p>
      <ul className="zv-form-error-summary-list">
        {errors.map((error) => (
          <li key={error.field_id}>
            <a
              href={`#${error.field_id}`}
              onClick={(event) => {
                event.preventDefault();
                document.getElementById(error.field_id)?.focus();
              }}
            >
              {error.label}: {error.message}
            </a>
          </li>
        ))}
      </ul>
    </div>
  );
}

function SubmitButtonNode({ node, env }: { node: UINode; env: ViewEnv }) {
  const busy = env.busyIds?.has(node.id) ?? false;
  const variant = stringProp(node, "variant") || "primary";
  const onClick = (event: React.MouseEvent<HTMLButtonElement>) => {
    // Collect the enclosing form subtree's current input values from
    // the DOM (drafts included) and send them with the submit event.
    const formElement =
      event.currentTarget.closest<HTMLElement>("[data-zv-form-id]");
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
      // Radio groups and switches are button-based (M4): they carry
      // their current value in data-zv-value under the field id.
      formElement
        .querySelectorAll<HTMLElement>("[data-zv-value]")
        .forEach((element) => {
          if (element.id && element.dataset.zvValue !== undefined) {
            values[element.id] = element.dataset.zvValue;
          }
        });
    }
    env.send({ type: "event", element_id: node.id, event: "submit", values });
  };
  return (
    <button
      type="button"
      data-zv-submit-id={node.id}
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
      env.onUploadError?.(
        "Not connected to the server — the upload was not sent.",
      );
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
          withBase(
            `/api/sessions/${env.sessionId}/upload?element_id=${encodeURIComponent(node.id)}`,
          ),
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
        // Adopt a rotated session id if the response carries one
        // (M3b) before the change event goes out.
        try {
          const payload = (await response.json()) as {
            session_id?: unknown;
          };
          if (typeof payload.session_id === "string" && payload.session_id) {
            env.onSessionId?.(payload.session_id);
          }
        } catch {
          // Older servers may not send a JSON body here; the
          // WebSocket reply to the change event also carries the
          // current id, so adoption still happens there.
        }
        // The file is stored server-side; the normal change event now
        // runs on_change and re-renders through the usual dispatch.
        env.send(eventMessageFor(node, "change", file.name));
      } catch {
        env.onUploadError?.("Upload failed — could not reach the server.");
      }
    })();
  };
  const error = errorOf(node);
  return (
    <div className="zv-field">
      <label className="zv-field-label" htmlFor={node.id}>
        {stringProp(node, "label")}
      </label>
      <input
        id={node.id}
        type="file"
        aria-invalid={error ? true : undefined}
        aria-describedby={error ? errorIdFor(node) : undefined}
        className={classNameFor(node, "zv-upload")}
        style={styleFor(node)}
        accept={stringProp(node, "accept") || undefined}
        onChange={onChange}
      />
      {error && <FieldError node={node} error={error} />}
      {metadata && typeof metadata.name === "string" && (
        <span className="zv-file-info">
          {metadata.name}
          {typeof metadata.size === "number" ? ` — ${metadata.size} bytes` : ""}
        </span>
      )}
    </div>
  );
}

/**
 * Whether a subtree renders any keyboard-focusable element (M1a fix
 * pass). Drives the tab panel's tab stop: APG guidance is that the
 * panel itself is a tab stop only when it contains no focusable
 * elements — otherwise header → panel is a dead stop before the
 * first real control. Judged from the UI tree (the renderer's
 * source of truth): interactive node kinds count, honouring the
 * `disabled` prop where the renderer honours it; containers recurse.
 * Transient busy-disabling is ignored — it clears with the reply.
 */
function hasFocusableDescendant(node: UINode): boolean {
  switch (node.type) {
    case "button":
    case "submit_button":
    case "text_input":
    case "textarea":
    case "number_input":
      return !boolProp(node, "disabled");
    case "select":
    case "checkbox":
    case "slider":
    case "file_upload":
    case "modal": // close button is always rendered
      return true;
    case "radio_group":
    case "switch":
    case "menu":
      return !boolProp(node, "disabled");
    case "tab_group":
      return (node.children ?? []).length > 0;
    case "form_error_summary":
      // Summary links are focusable (M1c).
      return true;
    default:
      return (node.children ?? []).some(hasFocusableDescendant);
  }
}

/**
 * Tab group (M1a): the ARIA tabs pattern with manual activation.
 *
 * Server selection stays authoritative — `props.active` decides which
 * panel has content, and activation is still a `click` event on the
 * tab node. Keyboard focus is a separate, purely local concern:
 * exactly one header is the tab stop (roving tabindex), ArrowLeft/
 * Right and Home/End move focus immediately without dispatching, and
 * Enter/Space/click activate. Enter and Space are deliberately NOT
 * handled in onKeyDown: a native <button> already turns them into a
 * click, so dispatching from both would send the activation twice.
 * Tab headers are never disabled while a reply is outstanding, so a
 * delayed reply cannot drop focus to <body>; if the server keeps the
 * old selection (failed selection), focus simply stays on the header
 * the user activated while aria-selected keeps telling the truth.
 * When focus leaves the tablist, the roving stop resets to the
 * selected tab, so re-entry lands on the active tab (APG) rather
 * than the last-focused inactive header (M1a fix pass). The panel
 * is a tab stop only when it has no focusable descendants.
 */
function TabGroupNode({ node, env }: { node: UINode; env: ViewEnv }) {
  const tabs = node.children ?? [];
  const active = tabs.find((tab) => tab.props.active === true) ?? tabs[0];
  // The header keyboard focus last landed on, if it still exists.
  // Distinct from server selection: arrowing to an inactive tab moves
  // the tab stop there without selecting it.
  const [focusedId, setFocusedId] = useState<string | null>(null);
  const tabRefs = useRef(new Map<string, HTMLButtonElement>());
  const hadFocusRef = useRef(false);
  const tabStopId = tabs.some((tab) => tab.id === focusedId)
    ? focusedId
    : active?.id;

  // A focused tab that disappears (conditional tabs) would leave
  // focus on <body>; hand it to the selected tab instead. Only when
  // focus is actually lost — never steal it from wherever the user
  // has since put it.
  useEffect(() => {
    if (focusedId === null || tabs.some((tab) => tab.id === focusedId)) {
      return;
    }
    setFocusedId(null);
    if (
      hadFocusRef.current &&
      (document.activeElement === document.body ||
        document.activeElement === null)
    ) {
      const target = active ? tabRefs.current.get(active.id) : undefined;
      target?.focus();
    }
  });

  const onKeyDown = (
    event: React.KeyboardEvent<HTMLButtonElement>,
    index: number,
  ) => {
    if (tabs.length === 0) {
      return;
    }
    // In RTL, ArrowRight points at the previous tab visually.
    const rtl =
      event.currentTarget.closest("[dir]")?.getAttribute("dir") === "rtl" ||
      window.getComputedStyle(event.currentTarget).direction === "rtl";
    let nextIndex: number;
    switch (event.key) {
      case "ArrowRight":
        nextIndex = index + (rtl ? -1 : 1);
        break;
      case "ArrowLeft":
        nextIndex = index + (rtl ? 1 : -1);
        break;
      case "Home":
        nextIndex = 0;
        break;
      case "End":
        nextIndex = tabs.length - 1;
        break;
      default:
        return;
    }
    event.preventDefault();
    const next = tabs[(nextIndex + tabs.length) % tabs.length];
    if (!next) {
      return;
    }
    setFocusedId(next.id);
    tabRefs.current.get(next.id)?.focus();
  };

  return (
    <div className={classNameFor(node, "zv-tabs")} style={styleFor(node)}>
      <div
        className="zv-tab-headers"
        role="tablist"
        aria-label={stringProp(node, "label") || "Tabs"}
        aria-orientation="horizontal"
        onBlur={(event) => {
          // Focus left the tablist (to the panel or elsewhere):
          // reset the roving stop to the selected tab so re-entry
          // lands on the active tab (APG manual activation), not
          // the last-focused inactive header. Moving between
          // headers keeps relatedTarget inside and does not reset.
          if (
            !event.currentTarget.contains(event.relatedTarget as Node | null)
          ) {
            setFocusedId(null);
          }
        }}
      >
        {tabs.map((tab, index) => (
          <button
            key={tab.id}
            ref={(element) => {
              if (element) {
                tabRefs.current.set(tab.id, element);
              } else {
                tabRefs.current.delete(tab.id);
              }
            }}
            type="button"
            role="tab"
            id={`${tab.id}-tab`}
            aria-selected={tab === active}
            aria-controls={`${tab.id}-panel`}
            tabIndex={tab.id === tabStopId ? 0 : -1}
            className="zv-tab-header"
            onFocus={() => {
              hadFocusRef.current = true;
              setFocusedId(tab.id);
            }}
            onKeyDown={(event) => onKeyDown(event, index)}
            onClick={() => {
              setFocusedId(tab.id);
              env.send(eventMessageFor(tab, "click"));
            }}
          >
            {stringProp(tab, "label")}
          </button>
        ))}
      </div>
      {tabs.map((tab) => {
        const selected = tab === active;
        return (
          <div
            key={tab.id}
            className="zv-tab-panel"
            role="tabpanel"
            id={`${tab.id}-panel`}
            aria-labelledby={`${tab.id}-tab`}
            hidden={!selected}
            tabIndex={
              selected && !(tab.children ?? []).some(hasFocusableDescendant)
                ? 0
                : -1
            }
          >
            {selected ? childrenOf(tab, env) : null}
          </div>
        );
      })}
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
                          : pad +
                            (index * (width - 2 * pad)) / (data.length - 1);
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
  onSessionId,
  onFieldDirty,
}: {
  node: UINode;
  send: SendEvent;
  busyIds?: ReadonlySet<string>;
  sessionId?: string | null;
  onUploadError?: (message: string) => void;
  onSessionId?: (sessionId: string) => void;
  onFieldDirty?: (elementId: string, dirty: boolean) => void;
}) {
  const env: ViewEnv = {
    send,
    busyIds,
    sessionId,
    onUploadError,
    onSessionId,
    onFieldDirty,
  };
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
        <span
          className={classNameFor(node, `zv-badge zv-badge-${variant}`)}
          style={styleFor(node)}
        >
          {stringProp(node, "text")}
        </span>
      );
    }
    case "divider":
      return (
        <hr
          className={classNameFor(node, "zv-divider")}
          style={styleFor(node)}
        />
      );
    case "alert": {
      // Inline status alert (M1c). Error interrupts (role="alert");
      // other variants are polite (role="status"). The variant is
      // named for screen readers, never conveyed by colour alone.
      const variant = stringProp(node, "variant") || "info";
      const title = stringProp(node, "title");
      const variantLabel =
        variant === "error"
          ? "Error: "
          : variant === "warning"
            ? "Warning: "
            : variant === "success"
              ? "Success: "
              : "Note: ";
      return (
        <div
          className={classNameFor(node, `zv-alert zv-alert-${variant}`)}
          style={styleFor(node)}
          role={variant === "error" ? "alert" : "status"}
        >
          <span className="zv-visually-hidden">{variantLabel}</span>
          {title && <p className="zv-alert-title">{title}</p>}
          <p className="zv-alert-message">{stringProp(node, "message")}</p>
        </div>
      );
    }
    case "empty_state": {
      // Designed "nothing here" panel (M1c); role="status" so its
      // appearance (e.g. a search matching nothing) is announced.
      const description = stringProp(node, "description");
      return (
        <div
          className={classNameFor(node, "zv-empty-state")}
          style={styleFor(node)}
          role="status"
        >
          <p className="zv-empty-state-title">{stringProp(node, "title")}</p>
          {description && (
            <p className="zv-empty-state-description">{description}</p>
          )}
        </div>
      );
    }
    case "metric": {
      const delta =
        typeof node.props.delta === "string" ? node.props.delta : null;
      return (
        <div className={classNameFor(node, "zv-metric")} style={styleFor(node)}>
          <span className="zv-metric-label">{stringProp(node, "label")}</span>
          <span className="zv-metric-value">
            {String(node.props.value ?? "")}
          </span>
          {delta !== null && (
            <span
              className={`zv-metric-delta zv-metric-delta-${deltaDirection(delta)}`}
            >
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
      const percent =
        max > 0 ? Math.min(100, Math.max(0, (value / max) * 100)) : 0;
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
        <div
          className={classNameFor(node, "zv-spinner-wrap")}
          style={styleFor(node)}
          role="status"
        >
          <span className="zv-spinner" aria-hidden="true" />
          <span>{stringProp(node, "label")}</span>
        </div>
      );
    case "button": {
      const variant = stringProp(node, "variant") || "primary";
      const busy = busyIds?.has(node.id) ?? false;
      // Selected list item (M1c): selection styling + aria-current.
      const selected = boolProp(node, "selected");
      return (
        <button
          type="button"
          className={classNameFor(
            node,
            `zv-button zv-button-${variant}${selected ? " zv-button-selected" : ""}`,
          )}
          style={styleFor(node)}
          disabled={boolProp(node, "disabled") || busy}
          aria-busy={busy || undefined}
          aria-current={selected ? "true" : undefined}
          onClick={() => send(eventMessageFor(node, "click"))}
        >
          <ButtonContent node={node} busy={busy} />
        </button>
      );
    }
    case "submit_button":
      return <SubmitButtonNode node={node} env={env} />;
    case "form_error_summary":
      return <FormErrorSummaryNode node={node} />;
    case "text_input":
      return (
        <DraftInputNode
          node={node}
          send={send}
          kind="text"
          onFieldDirty={onFieldDirty}
        />
      );
    case "textarea":
      return (
        <DraftInputNode
          node={node}
          send={send}
          kind="textarea"
          onFieldDirty={onFieldDirty}
        />
      );
    case "number_input":
      return (
        <DraftInputNode
          node={node}
          send={send}
          kind="number"
          onFieldDirty={onFieldDirty}
        />
      );
    case "select":
      return <SelectNode node={node} send={send} />;
    case "checkbox":
      return <CheckboxNode node={node} send={send} />;
    case "radio_group":
      return <RadioGroupNode node={node} send={send} />;
    case "switch":
      return <SwitchNode node={node} send={send} />;
    case "menu":
      return <MenuNode node={node} env={env} />;
    case "menu_item":
      // A menu item rendered outside its menu (should not happen):
      // show its label rather than dropping it.
      return <p className="zv-text">{stringProp(node, "label")}</p>;
    case "slider":
      return <SliderNode node={node} send={send} />;
    case "file_upload":
      return <FileUploadNode node={node} env={env} />;
    case "stream_output":
      return (
        <div
          className={classNameFor(node, "zv-stream-output")}
          style={styleFor(node)}
        >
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
        <aside
          className={classNameFor(node, "zv-sidebar")}
          style={styleFor(node)}
        >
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
        <section
          className={classNameFor(node, "zv-card")}
          style={styleFor(node)}
        >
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
      return (
        <p className="zv-text zv-unsupported">
          Unsupported element: {node.type}
        </p>
      );
  }
}

export function TreeView({
  tree,
  send,
  busyIds,
  sessionId,
  onUploadError,
  onSessionId,
}: {
  tree: UITree;
  send: SendEvent;
  busyIds?: ReadonlySet<string>;
  sessionId?: string | null;
  onUploadError?: (message: string) => void;
  onSessionId?: (sessionId: string) => void;
}) {
  const env: ViewEnv = { send, busyIds, sessionId, onUploadError, onSessionId };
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
