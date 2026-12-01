// @vitest-environment jsdom
/**
 * Phase 3 renderer tests: recursive containers, the new node types with
 * their classes/ARIA contracts, keyed element dispatch, immediate-commit
 * inputs, the theme toggle, and the toast region.
 */
import { useEffect, useState } from "react";
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, describe, expect, it, vi } from "vitest";
import { TreeView } from "./renderer";
import { ToastRegion } from "./toasts";
import { applyTheme, nextTheme, ThemeToggle, type Theme } from "./theme";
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

function setValue(element: HTMLInputElement | HTMLSelectElement, value: string) {
  const proto =
    element instanceof HTMLSelectElement
      ? HTMLSelectElement.prototype
      : HTMLInputElement.prototype;
  const setter = Object.getOwnPropertyDescriptor(proto, "value")?.set;
  act(() => {
    setter?.call(element, value);
    element.dispatchEvent(new Event("input", { bubbles: true }));
    element.dispatchEvent(new Event("change", { bubbles: true }));
  });
}

describe("recursive containers", () => {
  it("renders nested row > card > button and grid columns class", () => {
    const tree: UITree = {
      type: "page",
      children: [
        {
          type: "grid",
          id: "el-0",
          props: { columns: 3 },
          children: [
            {
              type: "card",
              id: "el-1",
              props: { title: "Inner" },
              children: [
                { type: "button", id: "key-act", props: { label: "Act" } },
              ],
            },
          ],
        },
        {
          type: "row",
          id: "el-2",
          props: {},
          children: [{ type: "text", id: "el-3", props: { text: "in a row" } }],
        },
      ],
    };
    const dom = renderTree(tree, vi.fn());
    const grid = dom.querySelector(".zv-grid");
    expect(grid?.classList.contains("zv-grid-cols-3")).toBe(true);
    const card = grid?.querySelector(".zv-card");
    expect(card?.querySelector(".zv-card-title")?.textContent).toBe("Inner");
    expect(card?.querySelector("button")?.textContent).toBe("Act");
    expect(dom.querySelector(".zv-row")?.textContent).toContain("in a row");
  });

  it("keyed button dispatches its event with the key-derived id", () => {
    const send = vi.fn();
    const tree: UITree = {
      type: "page",
      children: [{ type: "button", id: "key-save", props: { label: "Save" } }],
    };
    const dom = renderTree(tree, send);
    act(() => {
      dom.querySelector("button")?.click();
    });
    expect(send).toHaveBeenCalledWith({
      type: "event",
      element_id: "key-save",
      event: "click",
    });
  });
});

describe("new node types", () => {
  const nodes: UINode[] = [
    { type: "heading", id: "el-0", props: { text: "Section", level: 2 } },
    { type: "badge", id: "el-1", props: { text: "ok", variant: "success" } },
    { type: "divider", id: "el-2", props: {} },
    { type: "metric", id: "el-3", props: { label: "Users", value: 42, delta: "+3" } },
    {
      type: "table",
      id: "el-4",
      props: { columns: ["Name", "Age"], rows: [["Ada", 36]] },
    },
    { type: "image", id: "el-5", props: { src: "/logo.png", alt: "Logo" } },
    { type: "progress", id: "el-6", props: { value: 25, max: 50 } },
    { type: "spinner", id: "el-7", props: { label: "Loading…" } },
    {
      type: "button",
      id: "el-8",
      props: { label: "Delete", variant: "danger", classes: "extra", style: { "margin-top": "2rem" } },
    },
  ];

  it("renders each with its classes, semantics and ARIA", () => {
    const dom = renderTree({ type: "page", children: nodes }, vi.fn());
    expect(dom.querySelector("h2")?.textContent).toBe("Section");
    const badge = dom.querySelector(".zv-badge");
    expect(badge?.classList.contains("zv-badge-success")).toBe(true);
    expect(dom.querySelector("hr.zv-divider")).not.toBeNull();
    expect(dom.querySelector(".zv-metric-value")?.textContent).toBe("42");
    expect(dom.querySelector(".zv-metric-delta")?.textContent).toBe("+3");
    const table = dom.querySelector("table.zv-table");
    expect(table?.querySelector("thead th")?.textContent).toBe("Name");
    expect(table?.querySelector("tbody td")?.textContent).toBe("Ada");
    const img = dom.querySelector("img.zv-image");
    expect(img?.getAttribute("alt")).toBe("Logo");
    const progress = dom.querySelector('[role="progressbar"]');
    expect(progress?.getAttribute("aria-valuenow")).toBe("25");
    expect(progress?.getAttribute("aria-valuemax")).toBe("50");
    expect(dom.querySelector('[role="status"]')?.textContent).toContain("Loading…");
    const button = dom.querySelector<HTMLButtonElement>(".zv-button-danger");
    expect(button?.classList.contains("extra")).toBe(true);
    expect(button?.style.marginTop).toBe("2rem");
  });

  it("every input renders a label wired with htmlFor", () => {
    const inputNodes: UINode[] = [
      { type: "text_input", id: "key-name", props: { label: "Name", value: "" } },
      { type: "textarea", id: "key-bio", props: { label: "Bio", value: "" } },
      { type: "number_input", id: "key-age", props: { label: "Age", value: 36 } },
      {
        type: "select",
        id: "key-planet",
        props: { label: "Planet", value: "Earth", options: ["Earth", "Mars"] },
      },
      { type: "checkbox", id: "key-sub", props: { label: "Subscribe", value: true } },
      { type: "slider", id: "key-level", props: { label: "Level", value: 4, min: 0, max: 10 } },
    ];
    const dom = renderTree({ type: "page", children: inputNodes }, vi.fn());
    for (const node of inputNodes) {
      const label = dom.querySelector(`label[for="${node.id}"]`);
      expect(label, `${node.type} label`).not.toBeNull();
      expect(document.getElementById(node.id)).not.toBeNull();
    }
    const checkbox = dom.querySelector<HTMLInputElement>('input[type="checkbox"]');
    expect(checkbox?.checked).toBe(true);
    const slider = dom.querySelector<HTMLInputElement>('input[type="range"]');
    expect(slider?.value).toBe("4");
    expect(dom.textContent).toContain("Level");
  });

  it("select and checkbox commit change events immediately", () => {
    const send = vi.fn();
    const tree: UITree = {
      type: "page",
      children: [
        {
          type: "select",
          id: "key-planet",
          props: { label: "Planet", value: "Earth", options: ["Earth", "Mars"] },
        },
        { type: "checkbox", id: "key-sub", props: { label: "Sub", value: false } },
      ],
    };
    const dom = renderTree(tree, send);
    const select = dom.querySelector("select");
    if (!select) throw new Error("select not rendered");
    setValue(select, "Mars");
    expect(send).toHaveBeenCalledWith({
      type: "event",
      element_id: "key-planet",
      event: "change",
      value: "Mars",
    });
    const checkbox = dom.querySelector<HTMLInputElement>('input[type="checkbox"]');
    act(() => {
      checkbox?.click();
    });
    expect(send).toHaveBeenCalledWith({
      type: "event",
      element_id: "key-sub",
      event: "change",
      value: "true",
    });
  });
});

describe("modal", () => {
  const modalTree: UITree = {
    type: "page",
    children: [
      {
        type: "modal",
        id: "el-1",
        props: { title: "Settings", modal_id: "settings" },
        children: [{ type: "text", id: "el-2", props: { text: "inside" } }],
      },
    ],
  };

  it("renders a labelled dialog and closes via the close button", () => {
    const send = vi.fn();
    const dom = renderTree(modalTree, send);
    const dialog = dom.querySelector('[role="dialog"]');
    expect(dialog?.getAttribute("aria-modal")).toBe("true");
    const titleId = dialog?.getAttribute("aria-labelledby");
    expect(titleId).toBeTruthy();
    expect(document.getElementById(titleId ?? "")?.textContent).toBe("Settings");
    expect(dialog?.textContent).toContain("inside");
    act(() => {
      dom.querySelector<HTMLButtonElement>(".zv-modal-close")?.click();
    });
    expect(send).toHaveBeenCalledWith({
      type: "event",
      element_id: "el-1",
      event: "close",
    });
  });

  it("moves focus into the dialog on open and restores it on close", () => {
    // An element outside the tree that holds focus before the modal opens.
    const opener = document.createElement("button");
    opener.textContent = "Open settings";
    document.body.appendChild(opener);
    opener.focus();
    expect(document.activeElement).toBe(opener);

    // Render the modal in its own root so it can be unmounted mid-test.
    const modalContainer = document.createElement("div");
    document.body.appendChild(modalContainer);
    const modalRoot = createRoot(modalContainer);
    act(() => {
      modalRoot.render(<TreeView tree={modalTree} send={vi.fn()} />);
    });
    const dialog = modalContainer.querySelector('[role="dialog"]');
    expect(dialog).not.toBeNull();
    // Focus moved into the dialog (the dialog container itself).
    expect(dialog?.contains(document.activeElement)).toBe(true);

    // Closing (unmount) restores focus to the previously focused element.
    act(() => {
      modalRoot.unmount();
    });
    expect(document.activeElement).toBe(opener);
    modalContainer.remove();
    opener.remove();
  });

  it("closes via backdrop click and via Escape", () => {
    const send = vi.fn();
    const dom = renderTree(modalTree, send);
    const backdrop = dom.querySelector(".zv-modal-backdrop");
    act(() => {
      backdrop?.dispatchEvent(new MouseEvent("click", { bubbles: true }));
    });
    expect(send).toHaveBeenCalledWith({
      type: "event",
      element_id: "el-1",
      event: "close",
    });
    act(() => {
      window.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape" }));
    });
    expect(send).toHaveBeenCalledTimes(2);
  });
});

describe("theme toggle", () => {
  function ThemeHarness() {
    const [theme, setTheme] = useState<Theme>("light");
    useEffect(() => {
      applyTheme(theme);
    }, [theme]);
    return (
      <ThemeToggle
        theme={theme}
        onToggle={() => setTheme((current) => nextTheme(current))}
      />
    );
  }

  it("flips data-theme on the document root", () => {
    const dom = render(<ThemeHarness />);
    expect(document.documentElement.dataset.theme).toBe("light");
    act(() => {
      dom.querySelector("button")?.click();
    });
    expect(document.documentElement.dataset.theme).toBe("dark");
    expect(dom.querySelector("button")?.getAttribute("aria-label")).toBe(
      "Switch to light theme",
    );
  });
});

describe("toast region", () => {
  it("renders toasts into the aria-live region and dismisses", () => {
    const dismiss = vi.fn();
    const dom = render(
      <ToastRegion
        toasts={[{ id: 7, type: "toast", message: "Saved.", variant: "success" }]}
        dismiss={dismiss}
      />,
    );
    const region = dom.querySelector(".zv-toast-region");
    expect(region?.getAttribute("aria-live")).toBe("polite");
    const toast = region?.querySelector(".zv-toast-success");
    expect(toast?.textContent).toContain("Saved.");
    act(() => {
      toast?.querySelector<HTMLButtonElement>(".zv-toast-dismiss")?.click();
    });
    expect(dismiss).toHaveBeenCalledWith(7);
  });
});
