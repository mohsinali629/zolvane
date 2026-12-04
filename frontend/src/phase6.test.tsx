// @vitest-environment jsdom
/**
 * Phase 6 frontend tests: the modal focus trap and topmost-only
 * Escape, assertive error toasts, metric delta colouring, styleFor
 * custom properties / non-string handling, the DraftInput Enter+blur
 * double-fire dedupe, and the theme boot script.
 */
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, describe, expect, it, vi } from "vitest";
import { TreeView } from "./renderer";
import { ToastRegion } from "./toasts";
import type { UINode, UITree } from "./types";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT =
  true;

let container: HTMLDivElement | null = null;
let root: Root | null = null;

function render(element: React.ReactNode) {
  container = document.createElement("div");
  document.body.appendChild(container);
  root = createRoot(container);
  act(() => {
    root?.render(element);
  });
  return container;
}

function renderTree(tree: UITree, send: (message: unknown) => void) {
  return render(<TreeView tree={tree} send={send} />);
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
  document.documentElement.removeAttribute("data-theme");
  window.localStorage.clear();
});

function keydown(key: string, init: KeyboardEventInit = {}) {
  act(() => {
    window.dispatchEvent(new KeyboardEvent("keydown", { key, ...init }));
  });
}

function modalNode(id: string, title: string, children: UINode[]): UINode {
  return { type: "modal", id, props: { title, modal_id: id }, children };
}

describe("modal focus trap (Phase 6)", () => {
  const tree: UITree = {
    type: "page",
    children: [
      modalNode("el-1", "Dialog", [
        { type: "button", id: "el-2", props: { label: "First action" } },
        { type: "button", id: "el-3", props: { label: "Second action" } },
      ]),
    ],
  };

  it("Tab cycles from the last focusable element back to the first", () => {
    const dom = renderTree(tree, vi.fn());
    const dialog = dom.querySelector('[role="dialog"]');
    const buttons = Array.from(dialog?.querySelectorAll("button") ?? []);
    // Order: the dialog's close button, then the two action buttons.
    expect(buttons.length).toBe(3);
    const first = buttons[0];
    const last = buttons[2];
    if (!first || !last) throw new Error("dialog buttons not rendered");
    last.focus();
    expect(document.activeElement).toBe(last);
    keydown("Tab");
    expect(document.activeElement).toBe(first);
  });

  it("Shift+Tab cycles from the first focusable element to the last", () => {
    const dom = renderTree(tree, vi.fn());
    const dialog = dom.querySelector('[role="dialog"]');
    const buttons = Array.from(dialog?.querySelectorAll("button") ?? []);
    const first = buttons[0];
    const last = buttons[2];
    if (!first || !last) throw new Error("dialog buttons not rendered");
    first.focus();
    expect(document.activeElement).toBe(first);
    keydown("Tab", { shiftKey: true });
    expect(document.activeElement).toBe(last);
  });

  it("Tab from the dialog container moves into the focusable elements", () => {
    const dom = renderTree(tree, vi.fn());
    const dialog = dom.querySelector<HTMLElement>('[role="dialog"]');
    // On open, focus lands on the dialog container itself.
    expect(document.activeElement).toBe(dialog);
    keydown("Tab");
    const first = dialog?.querySelector("button");
    expect(document.activeElement).toBe(first);
  });
});

describe("stacked modals (Phase 6)", () => {
  it("Escape closes only the topmost modal", () => {
    const send = vi.fn();
    const bottom = modalNode("el-1", "Bottom", [
      { type: "text", id: "el-2", props: { text: "bottom" } },
    ]);
    const top = modalNode("el-3", "Top", [
      { type: "text", id: "el-4", props: { text: "top" } },
    ]);
    const dom = document.createElement("div");
    document.body.appendChild(dom);
    const stackedRoot = createRoot(dom);
    act(() => {
      stackedRoot.render(
        <TreeView tree={{ type: "page", children: [bottom, top] }} send={send} />,
      );
    });
    keydown("Escape");
    // Exactly one close event, for the topmost (second) modal.
    expect(send).toHaveBeenCalledTimes(1);
    expect(send).toHaveBeenCalledWith({
      type: "event",
      element_id: "el-3",
      event: "close",
    });

    // The server closes the top modal; the re-rendered tree has only
    // the bottom one, and Escape now reaches it.
    send.mockClear();
    act(() => {
      stackedRoot.render(
        <TreeView tree={{ type: "page", children: [bottom] }} send={send} />,
      );
    });
    keydown("Escape");
    expect(send).toHaveBeenCalledTimes(1);
    expect(send).toHaveBeenCalledWith({
      type: "event",
      element_id: "el-1",
      event: "close",
    });
    act(() => {
      stackedRoot.unmount();
    });
    dom.remove();
  });
});

describe("toast politeness (Phase 6)", () => {
  it("error toasts are assertive (role=alert), others stay polite", () => {
    const dom = render(
      <ToastRegion
        toasts={[
          { id: 1, type: "toast", message: "Saved.", variant: "success" },
          { id: 2, type: "toast", message: "It broke.", variant: "error" },
          { id: 3, type: "toast", message: "FYI.", variant: "info" },
        ]}
        dismiss={vi.fn()}
      />,
    );
    const error = dom.querySelector(".zv-toast-error");
    expect(error?.getAttribute("role")).toBe("alert");
    expect(dom.querySelector(".zv-toast-success")?.getAttribute("role")).toBe("status");
    expect(dom.querySelector(".zv-toast-info")?.getAttribute("role")).toBe("status");
  });
});

describe("metric delta colouring (Phase 6)", () => {
  it("positive is up, negative is down, zero is flat", () => {
    const tree: UITree = {
      type: "page",
      children: [
        { type: "metric", id: "el-0", props: { label: "A", value: 1, delta: "+5" } },
        { type: "metric", id: "el-1", props: { label: "B", value: 2, delta: "-3%" } },
        { type: "metric", id: "el-2", props: { label: "C", value: 3, delta: "0" } },
        { type: "metric", id: "el-3", props: { label: "D", value: 4, delta: "live" } },
      ],
    };
    const dom = renderTree(tree, vi.fn());
    const deltas = dom.querySelectorAll(".zv-metric-delta");
    expect(deltas.length).toBe(4);
    expect(deltas[0]?.classList.contains("zv-metric-delta-up")).toBe(true);
    expect(deltas[1]?.classList.contains("zv-metric-delta-down")).toBe(true);
    expect(deltas[2]?.classList.contains("zv-metric-delta-flat")).toBe(true);
    expect(deltas[3]?.classList.contains("zv-metric-delta-flat")).toBe(true);
  });
});

describe("styleFor (Phase 6)", () => {
  it("preserves CSS custom properties and ignores non-string values", () => {
    const tree: UITree = {
      type: "page",
      children: [
        {
          type: "button",
          id: "el-0",
          props: {
            label: "Styled",
            style: { "--brand-color": "rgb(1, 2, 3)", "margin-top": "2rem", opacity: 0.5 },
          },
        },
      ],
    };
    const dom = renderTree(tree, vi.fn());
    const button = dom.querySelector<HTMLButtonElement>("button");
    expect(button?.style.getPropertyValue("--brand-color")).toBe("rgb(1, 2, 3)");
    expect(button?.style.marginTop).toBe("2rem");
    // Non-string values are ignored, not coerced.
    expect(button?.style.opacity).toBe("");
  });
});

describe("DraftInput commit dedupe (Phase 6)", () => {
  it("Enter followed by blur sends the change only once", () => {
    const send = vi.fn();
    const tree: UITree = {
      type: "page",
      children: [
        { type: "text_input", id: "key-name", props: { label: "Name", value: "" } },
      ],
    };
    const dom = renderTree(tree, send);
    const input = dom.querySelector<HTMLInputElement>("input");
    if (!input) throw new Error("input not rendered");
    input.focus();
    const setter = Object.getOwnPropertyDescriptor(
      HTMLInputElement.prototype,
      "value",
    )?.set;
    act(() => {
      setter?.call(input, "Ada");
      input.dispatchEvent(new Event("input", { bubbles: true }));
    });
    // Enter commits...
    act(() => {
      input.dispatchEvent(
        new KeyboardEvent("keydown", { key: "Enter", bubbles: true }),
      );
    });
    expect(send).toHaveBeenCalledTimes(1);
    expect(send).toHaveBeenCalledWith({
      type: "event",
      element_id: "key-name",
      event: "change",
      value: "Ada",
    });
    // ...and the blur that follows Enter must not send it again,
    // even though the server's reply (new value) has not landed yet.
    act(() => {
      input.dispatchEvent(new Event("focusout", { bubbles: true }));
    });
    expect(send).toHaveBeenCalledTimes(1);
  });
});

describe("theme boot script (Phase 6)", () => {
  // vitest runs with the frontend/ directory as cwd (npm test / CI).
  const bootCode = readFileSync(resolve(process.cwd(), "public/theme-init.js"), "utf-8");

  function runBoot() {
    // The script is a plain IIFE over window/document/localStorage,
    // which jsdom provides as globals.
    new Function(bootCode)();
  }

  it("applies the stored theme before first paint", () => {
    window.localStorage.setItem("zv-theme", "dark");
    runBoot();
    expect(document.documentElement.getAttribute("data-theme")).toBe("dark");
  });

  function mockMatchMedia(matches: boolean) {
    const original = window.matchMedia;
    const stub = ((query: string) => ({
      matches,
      media: query,
      addEventListener: () => undefined,
      removeEventListener: () => undefined,
    })) as unknown as typeof window.matchMedia;
    window.matchMedia = stub;
    return () => {
      window.matchMedia = original;
    };
  }

  it("falls back to the OS preference when nothing is stored", () => {
    const restore = mockMatchMedia(true);
    try {
      runBoot();
      expect(document.documentElement.getAttribute("data-theme")).toBe("dark");
    } finally {
      restore();
    }
  });

  it("defaults to light with no stored choice and no dark preference", () => {
    const restore = mockMatchMedia(false);
    try {
      runBoot();
      expect(document.documentElement.getAttribute("data-theme")).toBe("light");
    } finally {
      restore();
    }
  });
});
