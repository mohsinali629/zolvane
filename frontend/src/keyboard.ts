/**
 * Pure keyboard-navigation helpers for the M4 components (ADR 0018).
 *
 * The radio group and the menu share one shape of problem: move
 * through a list, wrapping, skipping disabled entries. Keeping the
 * arithmetic here — no DOM, no React — lets vitest prove the APG
 * keyboard models directly, and keeps the renderer components
 * focused on focus management and dispatch.
 */

/** One navigable entry: only its disabled state matters here. */
export interface NavigableItem {
  disabled?: boolean;
}

/** Index of the first enabled item, or -1 when there is none. */
export function firstEnabledIndex(items: readonly NavigableItem[]): number {
  return items.findIndex((item) => !item.disabled);
}

/** Index of the last enabled item, or -1 when there is none. */
export function lastEnabledIndex(items: readonly NavigableItem[]): number {
  for (let index = items.length - 1; index >= 0; index -= 1) {
    if (!items[index]?.disabled) {
      return index;
    }
  }
  return -1;
}

/**
 * The next enabled index moving `delta` (+1 / -1) from `current`,
 * wrapping around both ends and skipping disabled items. Returns
 * -1 when no item is enabled. A `current` of -1 (nothing focused
 * yet) enters from the edge the direction points away from.
 */
export function nextEnabledIndex(
  items: readonly NavigableItem[],
  current: number,
  delta: 1 | -1,
): number {
  const count = items.length;
  if (count === 0 || firstEnabledIndex(items) === -1) {
    return -1;
  }
  let index = current;
  for (let step = 0; step < count; step += 1) {
    index = (((index + delta) % count) + count) % count;
    if (!items[index]?.disabled) {
      return index;
    }
  }
  return -1; // unreachable: an enabled item exists
}

export type RadioKeyAction =
  { type: "move-select"; index: number } | { type: "select"; index: number };

/**
 * APG radio-group keyboard model: Arrow keys move focus **and**
 * select (wrapping, skipping disabled; horizontal arrows flip in
 * RTL), Home/End jump to the first/last enabled option and
 * select it, Space selects the focused option. Anything else is
 * not the group's key and returns null.
 */
export function radioKeyAction(
  key: string,
  items: readonly NavigableItem[],
  current: number,
  rtl = false,
): RadioKeyAction | null {
  switch (key) {
    case "ArrowDown":
      return moveSelect(items, current, 1);
    case "ArrowUp":
      return moveSelect(items, current, -1);
    case "ArrowRight":
      return moveSelect(items, current, rtl ? -1 : 1);
    case "ArrowLeft":
      return moveSelect(items, current, rtl ? 1 : -1);
    case "Home": {
      const index = firstEnabledIndex(items);
      return index === -1 ? null : { type: "move-select", index };
    }
    case "End": {
      const index = lastEnabledIndex(items);
      return index === -1 ? null : { type: "move-select", index };
    }
    case " ":
    case "Spacebar": // pre-standard key value, still seen in the wild
      return current >= 0 && !items[current]?.disabled
        ? { type: "select", index: current }
        : null;
    default:
      return null;
  }
}

function moveSelect(
  items: readonly NavigableItem[],
  current: number,
  delta: 1 | -1,
): RadioKeyAction | null {
  const index = nextEnabledIndex(items, current, delta);
  return index === -1 ? null : { type: "move-select", index };
}

export type MenuKeyAction =
  | { type: "move"; index: number }
  | { type: "close-refocus" }
  | { type: "close-tab" }
  | { type: "typeahead"; query: string };

/**
 * APG menu keyboard model (navigation keys only; activation is the
 * item button's native click, and typeahead matching lives in
 * {@link typeaheadIndex}): ArrowDown/ArrowUp cycle through enabled
 * items, Home/End jump, Escape closes and refocuses the menu
 * button, Tab closes and lets focus move on, and a printable
 * character starts/continues typeahead.
 */
export function menuKeyAction(
  key: string,
  items: readonly NavigableItem[],
  current: number,
): MenuKeyAction | null {
  switch (key) {
    case "ArrowDown": {
      const index = nextEnabledIndex(items, current, 1);
      return index === -1 ? null : { type: "move", index };
    }
    case "ArrowUp": {
      const index = nextEnabledIndex(items, current, -1);
      return index === -1 ? null : { type: "move", index };
    }
    case "Home": {
      const index = firstEnabledIndex(items);
      return index === -1 ? null : { type: "move", index };
    }
    case "End": {
      const index = lastEnabledIndex(items);
      return index === -1 ? null : { type: "move", index };
    }
    case "Escape":
      return { type: "close-refocus" };
    case "Tab":
      return { type: "close-tab" };
    default:
      // Space is activation (the item button's native click), never
      // typeahead — swallowing it here would break Space-to-activate.
      return key.length === 1 && key !== " "
        ? { type: "typeahead", query: key }
        : null;
  }
}

/**
 * Typeahead match: the next enabled item after `current` (wrapping)
 * whose label starts with `query`, case-insensitively. A query made
 * of one repeated character ("aaa") cycles through items starting
 * with that character, per APG. Returns -1 on no match.
 */
export function typeaheadIndex(
  labels: readonly string[],
  items: readonly NavigableItem[],
  current: number,
  query: string,
): number {
  const lowered = query.toLowerCase();
  const repeated =
    lowered.length > 1 && [...lowered].every((char) => char === lowered[0]);
  const prefix = repeated ? (lowered[0] as string) : lowered;
  const count = labels.length;
  for (let step = 1; step <= count; step += 1) {
    const index = (((current + step) % count) + count) % count;
    if (
      !items[index]?.disabled &&
      (labels[index] ?? "").toLowerCase().startsWith(prefix)
    ) {
      return index;
    }
  }
  return -1;
}
