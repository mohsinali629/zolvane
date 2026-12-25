// @vitest-environment jsdom
/**
 * M4 components (ADR 0018): radio group, switch, menu.
 *
 * Pure keyboard arithmetic is proven against keyboard.ts directly;
 * rendering, ARIA wiring, focus movement and dispatch are proven
 * in jsdom. No real browser is available in this environment, so
 * native activation timing (Space keyup click), real tab order and
 * visual layout remain for independent browser review.
 */
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, describe, expect, it, vi } from "vitest";
import {
  firstEnabledIndex,
  lastEnabledIndex,
  menuKeyAction,
  nextEnabledIndex,
  radioKeyAction,
  typeaheadIndex,
} from "./keyboard";
import { TreeView } from "./renderer";
import type { UINode, UITree } from "./types";

(
  globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }
).IS_REACT_ACT_ENVIRONMENT = true;

let container: HTMLDivElement | null = null;
let root: Root | null = null;

function renderTree(tree: UITree, send: (message: unknown) => void) {
  if (!container) {
    container = document.createElement("div");
    document.body.appendChild(container);
    root = createRoot(container);
  }
  act(() => {
    root?.render(<TreeView tree={tree} send={send} />);
  });
  return container;
}

afterEach(() => {
  if (root) {
    act(() => {
      root?.unmount();
    });
  }
  root = null;
  container?.remove();
  container = null;
});

function keydown(element: HTMLElement, key: string) {
  act(() => {
    element.dispatchEvent(
      new KeyboardEvent("keydown", { key, bubbles: true, cancelable: true }),
    );
  });
}

function click(element: HTMLElement) {
  act(() => {
    element.dispatchEvent(
      new MouseEvent("click", { bubbles: true, cancelable: true }),
    );
  });
}

function focus(element: HTMLElement) {
  act(() => {
    element.focus();
  });
}

// -- pure keyboard helpers -----------------------------------------------------

describe("keyboard helpers", () => {
  const items = [{}, { disabled: true }, {}, {}];

  it("finds first/last enabled and wraps skipping disabled", () => {
    expect(firstEnabledIndex(items)).toBe(0);
    expect(lastEnabledIndex(items)).toBe(3);
    expect(nextEnabledIndex(items, 0, 1)).toBe(2);
    expect(nextEnabledIndex(items, 3, 1)).toBe(0);
    expect(nextEnabledIndex(items, 0, -1)).toBe(3);
    expect(nextEnabledIndex([{ disabled: true }], 0, 1)).toBe(-1);
    expect(nextEnabledIndex([], -1, 1)).toBe(-1);
  });

  it("radio keys move-and-select, RTL flips horizontal, Space selects", () => {
    expect(radioKeyAction("ArrowDown", items, 0)).toEqual({
      type: "move-select",
      index: 2,
    });
    expect(radioKeyAction("ArrowRight", items, 2)).toEqual({
      type: "move-select",
      index: 3,
    });
    expect(radioKeyAction("ArrowRight", items, 2, true)).toEqual({
      type: "move-select",
      index: 0,
    });
    expect(radioKeyAction("Home", items, 3)).toEqual({
      type: "move-select",
      index: 0,
    });
    expect(radioKeyAction("End", items, 0)).toEqual({
      type: "move-select",
      index: 3,
    });
    expect(radioKeyAction(" ", items, 2)).toEqual({ type: "select", index: 2 });
    expect(radioKeyAction(" ", items, 1)).toBeNull(); // disabled
    expect(radioKeyAction("Enter", items, 0)).toBeNull();
  });

  it("menu keys navigate, close, and typeahead", () => {
    expect(menuKeyAction("ArrowDown", items, 3)).toEqual({
      type: "move",
      index: 0,
    });
    expect(menuKeyAction("ArrowUp", items, 0)).toEqual({
      type: "move",
      index: 3,
    });
    expect(menuKeyAction("Escape", items, 0)).toEqual({
      type: "close-refocus",
    });
    expect(menuKeyAction("Tab", items, 0)).toEqual({ type: "close-tab" });
    expect(menuKeyAction("r", items, 0)).toEqual({
      type: "typeahead",
      query: "r",
    });
    expect(menuKeyAction("Enter", items, 0)).toBeNull();
    expect(menuKeyAction(" ", items, 0)).toBeNull(); // Space activates
  });

  it("typeahead matches prefixes, skips disabled, cycles repeats", () => {
    const labels = ["Rename", "Archive", "Remove", "Delete"];
    const nav = [{}, { disabled: true }, {}, {}];
    expect(typeaheadIndex(labels, nav, -1, "re")).toBe(0);
    expect(typeaheadIndex(labels, nav, 0, "re")).toBe(2);
    expect(typeaheadIndex(labels, nav, 2, "r")).toBe(0); // wraps
    expect(typeaheadIndex(labels, nav, 0, "rr")).toBe(2); // repeated char cycles
    expect(typeaheadIndex(labels, nav, -1, "a")).toBe(-1); // Archive disabled
    expect(typeaheadIndex(labels, nav, -1, "z")).toBe(-1);
  });
});

// -- radio group -----------------------------------------------------------------

function radioNode(props: Record<string, unknown> = {}): UINode {
  return {
    type: "radio_group",
    id: "key-plan",
    props: {
      label: "Plan",
      value: "Free",
      options: [
        { label: "Free", value: "Free" },
        { label: "Pro", value: "pro" },
        { label: "Enterprise", value: "ent", disabled: true },
        { label: "Team", value: "team" },
      ],
      ...props,
    },
  };
}

describe("radio group", () => {
  it("wires radiogroup name, checked state, roving tab stop, help/error", () => {
    const dom = renderTree(
      {
        type: "page",
        children: [
          radioNode({ help: "Change anytime.", error: "Pick a paid plan" }),
        ],
      },
      vi.fn(),
    );
    const group = dom.querySelector('[role="radiogroup"]');
    expect(group?.id).toBe("key-plan");
    expect(group?.getAttribute("aria-labelledby")).toBe("key-plan-label");
    expect(document.getElementById("key-plan-label")?.textContent).toBe("Plan");
    expect(group?.getAttribute("aria-invalid")).toBe("true");
    expect(group?.getAttribute("aria-describedby")).toBe(
      "key-plan-help key-plan-error",
    );
    expect(document.getElementById("key-plan-help")?.textContent).toBe(
      "Change anytime.",
    );
    expect(document.getElementById("key-plan-error")?.textContent).toBe(
      "Pick a paid plan",
    );
    const radios = [
      ...dom.querySelectorAll<HTMLButtonElement>('[role="radio"]'),
    ];
    expect(radios.map((radio) => radio.getAttribute("aria-checked"))).toEqual([
      "true",
      "false",
      "false",
      "false",
    ]);
    expect(radios.map((radio) => radio.tabIndex)).toEqual([0, -1, -1, -1]);
    expect(radios[2]?.disabled).toBe(true);
    expect(group?.getAttribute("data-zv-value")).toBe("Free");
  });

  it("arrows move focus and select, skipping disabled and wrapping", () => {
    const send = vi.fn();
    const dom = renderTree({ type: "page", children: [radioNode()] }, send);
    const radios = [
      ...dom.querySelectorAll<HTMLButtonElement>('[role="radio"]'),
    ];
    focus(radios[0] as HTMLButtonElement);
    keydown(radios[0] as HTMLButtonElement, "ArrowDown");
    expect(document.activeElement).toBe(radios[1]);
    expect(send).toHaveBeenLastCalledWith({
      type: "event",
      element_id: "key-plan",
      event: "change",
      value: "pro",
    });
    keydown(radios[1] as HTMLButtonElement, "ArrowDown"); // skips Enterprise
    expect(document.activeElement).toBe(radios[3]);
    expect(send).toHaveBeenLastCalledWith(
      expect.objectContaining({ value: "team" }),
    );
    keydown(radios[3] as HTMLButtonElement, "ArrowDown"); // wraps
    expect(document.activeElement).toBe(radios[0]);
    keydown(radios[0] as HTMLButtonElement, "ArrowUp"); // wraps back
    expect(document.activeElement).toBe(radios[3]);
    keydown(radios[3] as HTMLButtonElement, "Home");
    expect(document.activeElement).toBe(radios[0]);
    keydown(radios[0] as HTMLButtonElement, "End");
    expect(document.activeElement).toBe(radios[3]);
  });

  it("Space selects focused once; clicking checked sends nothing", () => {
    const send = vi.fn();
    const dom = renderTree({ type: "page", children: [radioNode()] }, send);
    const radios = [
      ...dom.querySelectorAll<HTMLButtonElement>('[role="radio"]'),
    ];
    focus(radios[1] as HTMLButtonElement);
    keydown(radios[1] as HTMLButtonElement, " ");
    expect(send).toHaveBeenCalledTimes(1);
    // The native activation click that can follow Space must not resend.
    click(radios[1] as HTMLButtonElement);
    expect(send).toHaveBeenCalledTimes(1);
    click(radios[0] as HTMLButtonElement); // already checked server-side
    expect(send).toHaveBeenCalledTimes(1);
  });

  it("disabled group disables every option", () => {
    const dom = renderTree(
      { type: "page", children: [radioNode({ disabled: true })] },
      vi.fn(),
    );
    const radios = [
      ...dom.querySelectorAll<HTMLButtonElement>('[role="radio"]'),
    ];
    expect(radios.every((radio) => radio.disabled)).toBe(true);
    expect(radios.map((radio) => radio.tabIndex)).toEqual([-1, -1, -1, -1]);
  });
});

// -- switch ------------------------------------------------------------------------

function switchNode(props: Record<string, unknown> = {}): UINode {
  return {
    type: "switch",
    id: "key-notify",
    props: { label: "Notifications", value: true, ...props },
  };
}

describe("switch", () => {
  it("renders role=switch with aria-checked and help linkage", () => {
    const dom = renderTree(
      { type: "page", children: [switchNode({ help: "Email only." })] },
      vi.fn(),
    );
    const control = dom.querySelector('[role="switch"]');
    expect(control?.id).toBe("key-notify");
    expect(control?.getAttribute("aria-checked")).toBe("true");
    expect(control?.getAttribute("aria-describedby")).toBe("key-notify-help");
    expect(control?.textContent).toContain("Notifications");
    expect(control?.getAttribute("data-zv-value")).toBe("true");
  });

  it("Space, Enter and click each toggle exactly once per gesture", () => {
    const send = vi.fn();
    const dom = renderTree({ type: "page", children: [switchNode()] }, send);
    const control = dom.querySelector('[role="switch"]') as HTMLButtonElement;
    keydown(control, " ");
    expect(send).toHaveBeenCalledTimes(1);
    expect(send).toHaveBeenLastCalledWith({
      type: "event",
      element_id: "key-notify",
      event: "change",
      value: "false",
    });
    click(control); // native activation following Space: deduped
    expect(send).toHaveBeenCalledTimes(1);
  });

  it("disabled switch cannot toggle", () => {
    const send = vi.fn();
    const dom = renderTree(
      { type: "page", children: [switchNode({ disabled: true })] },
      send,
    );
    const control = dom.querySelector('[role="switch"]') as HTMLButtonElement;
    expect(control.disabled).toBe(true);
    keydown(control, "Enter");
    click(control);
    expect(send).not.toHaveBeenCalled();
  });
});

// -- menu ----------------------------------------------------------------------------

function menuNode(props: Record<string, unknown> = {}): UINode {
  return {
    type: "menu",
    id: "key-actions",
    props: { label: "Actions", ...props },
    children: [
      {
        type: "menu_item",
        id: "key-actions-item-0",
        props: { label: "Rename" },
      },
      {
        type: "menu_item",
        id: "key-actions-item-1",
        props: { label: "Archive", disabled: true },
      },
      {
        type: "menu_item",
        id: "key-actions-item-2",
        props: { label: "Remove", danger: true },
      },
      {
        type: "menu_item",
        id: "key-actions-item-3",
        props: { label: "Delete" },
      },
    ],
  };
}

function menuButton(dom: HTMLElement): HTMLButtonElement {
  return dom.querySelector('[aria-haspopup="menu"]') as HTMLButtonElement;
}

function menuItems(dom: HTMLElement): HTMLButtonElement[] {
  return [...dom.querySelectorAll<HTMLButtonElement>('[role="menuitem"]')];
}

describe("menu", () => {
  it("button wires haspopup/expanded/controls; click opens to first item", () => {
    const dom = renderTree({ type: "page", children: [menuNode()] }, vi.fn());
    const button = menuButton(dom);
    expect(button.getAttribute("aria-expanded")).toBe("false");
    expect(button.getAttribute("aria-controls")).toBe("key-actions-menu");
    expect(dom.querySelector('[role="menu"]')).toBeNull();
    click(button);
    expect(button.getAttribute("aria-expanded")).toBe("true");
    const menu = dom.querySelector('[role="menu"]');
    expect(menu?.id).toBe("key-actions-menu");
    expect(menu?.getAttribute("aria-labelledby")).toBe("key-actions");
    const items = menuItems(dom);
    expect(items.map((item) => item.textContent)).toEqual([
      "Rename",
      "Archive",
      "Remove",
      "Delete",
    ]);
    expect(items[1]?.disabled).toBe(true);
    expect(items[2]?.className).toContain("zv-menu-item-danger");
    expect(document.activeElement).toBe(items[0]);
    click(button); // toggles closed
    expect(dom.querySelector('[role="menu"]')).toBeNull();
    expect(button.getAttribute("aria-expanded")).toBe("false");
  });

  it("ArrowDown/ArrowUp on the button open to first/last enabled", () => {
    const dom = renderTree({ type: "page", children: [menuNode()] }, vi.fn());
    const button = menuButton(dom);
    focus(button);
    keydown(button, "ArrowUp");
    expect(document.activeElement).toBe(menuItems(dom)[3]);
    keydown(menuItems(dom)[3] as HTMLButtonElement, "Escape");
    expect(dom.querySelector('[role="menu"]')).toBeNull();
    expect(document.activeElement).toBe(button);
    keydown(button, "ArrowDown");
    expect(document.activeElement).toBe(menuItems(dom)[0]);
  });

  it("arrows cycle skipping disabled; Home/End jump; typeahead matches", () => {
    const dom = renderTree({ type: "page", children: [menuNode()] }, vi.fn());
    click(menuButton(dom));
    const items = menuItems(dom);
    keydown(items[0] as HTMLButtonElement, "ArrowDown"); // skips Archive
    expect(document.activeElement).toBe(items[2]);
    keydown(items[2] as HTMLButtonElement, "ArrowDown");
    expect(document.activeElement).toBe(items[3]);
    keydown(items[3] as HTMLButtonElement, "ArrowDown"); // wraps
    expect(document.activeElement).toBe(items[0]);
    keydown(items[0] as HTMLButtonElement, "End");
    expect(document.activeElement).toBe(items[3]);
    keydown(items[3] as HTMLButtonElement, "Home");
    expect(document.activeElement).toBe(items[0]);
    keydown(items[0] as HTMLButtonElement, "r"); // Remove (after Rename)
    expect(document.activeElement).toBe(items[2]);
  });

  it("activation dispatches the item click, closes, refocuses button", () => {
    const send = vi.fn();
    const dom = renderTree({ type: "page", children: [menuNode()] }, send);
    const button = menuButton(dom);
    click(button);
    click(menuItems(dom)[2] as HTMLButtonElement);
    expect(send).toHaveBeenCalledWith({
      type: "event",
      element_id: "key-actions-item-2",
      event: "click",
    });
    expect(dom.querySelector('[role="menu"]')).toBeNull();
    expect(document.activeElement).toBe(button);
  });

  it("Tab closes and returns focus to the button for natural tabbing", () => {
    const dom = renderTree({ type: "page", children: [menuNode()] }, vi.fn());
    const button = menuButton(dom);
    click(button);
    keydown(menuItems(dom)[0] as HTMLButtonElement, "Tab");
    expect(dom.querySelector('[role="menu"]')).toBeNull();
    expect(document.activeElement).toBe(button);
  });

  it("click-outside closes without dispatching", () => {
    const send = vi.fn();
    const dom = renderTree({ type: "page", children: [menuNode()] }, send);
    click(menuButton(dom));
    expect(dom.querySelector('[role="menu"]')).not.toBeNull();
    act(() => {
      document.body.dispatchEvent(
        new MouseEvent("pointerdown", { bubbles: true, cancelable: true }),
      );
    });
    expect(dom.querySelector('[role="menu"]')).toBeNull();
    expect(send).not.toHaveBeenCalled();
  });

  it("disabled menu button cannot open", () => {
    const dom = renderTree(
      { type: "page", children: [menuNode({ disabled: true })] },
      vi.fn(),
    );
    const button = menuButton(dom);
    expect(button.disabled).toBe(true);
    click(button);
    expect(dom.querySelector('[role="menu"]')).toBeNull();
  });
});

// -- form collection -------------------------------------------------------------------

describe("form submit collection", () => {
  it("collects radio and switch values via data-zv-value", () => {
    const send = vi.fn();
    const form: UINode = {
      type: "form",
      id: "key-edit",
      props: {},
      children: [
        radioNode(),
        switchNode(),
        {
          type: "submit_button",
          id: "key-go",
          props: { label: "Save" },
        },
      ],
    };
    const dom = renderTree({ type: "page", children: [form] }, send);
    const submit = [...dom.querySelectorAll("button")].find(
      (button) => button.textContent === "Save",
    ) as HTMLButtonElement;
    click(submit);
    expect(send).toHaveBeenCalledWith({
      type: "event",
      element_id: "key-go",
      event: "submit",
      values: { "key-plan": "Free", "key-notify": "true" },
    });
  });
});
