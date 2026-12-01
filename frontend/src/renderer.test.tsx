// @vitest-environment jsdom
/**
 * Renderer tests with a mocked transport: render a sample tree into a real
 * (jsdom) DOM, click the button, commit a text input, and assert the exact
 * event messages the send function receives.
 */
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, describe, expect, it, vi } from "vitest";
import { TreeView } from "./renderer";
import type { UITree } from "./types";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT =
  true;

const sampleTree: UITree = {
  type: "page",
  children: [
    { type: "heading", id: "el-0", props: { text: "Counter" } },
    { type: "text", id: "el-1", props: { text: "Count: 0" } },
    { type: "button", id: "el-2", props: { label: "Increment" } },
    { type: "text_input", id: "el-3", props: { label: "Your name", value: "" } },
  ],
};

let container: HTMLDivElement | null = null;
let root: Root | null = null;

function renderTree(tree: UITree, send: (message: unknown) => void) {
  container = document.createElement("div");
  document.body.appendChild(container);
  root = createRoot(container);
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

describe("TreeView renderer", () => {
  it("renders every node type from a sample tree", () => {
    const send = vi.fn();
    const dom = renderTree(sampleTree, send);
    expect(dom.querySelector("h1")?.textContent).toBe("Counter");
    expect(dom.textContent).toContain("Count: 0");
    expect(dom.querySelector("button")?.textContent).toBe("Increment");
    const input = dom.querySelector("input");
    expect(input).not.toBeNull();
    expect(dom.textContent).toContain("Your name");
    expect(send).not.toHaveBeenCalled();
  });

  it("button click calls send with the click event message", () => {
    const send = vi.fn();
    const dom = renderTree(sampleTree, send);
    const button = dom.querySelector("button");
    act(() => {
      button?.click();
    });
    expect(send).toHaveBeenCalledTimes(1);
    expect(send).toHaveBeenCalledWith({
      type: "event",
      element_id: "el-2",
      event: "click",
    });
  });

  it("text input commits a change event with the new value on Enter", () => {
    const send = vi.fn();
    const dom = renderTree(sampleTree, send);
    const input = dom.querySelector("input");
    if (!input) {
      throw new Error("input not rendered");
    }
    const valueSetter = Object.getOwnPropertyDescriptor(
      HTMLInputElement.prototype,
      "value",
    )?.set;
    act(() => {
      valueSetter?.call(input, "Ada");
      input.dispatchEvent(new Event("input", { bubbles: true }));
    });
    act(() => {
      input.dispatchEvent(
        new KeyboardEvent("keydown", { key: "Enter", bubbles: true }),
      );
    });
    expect(send).toHaveBeenCalledWith({
      type: "event",
      element_id: "el-3",
      event: "change",
      value: "Ada",
    });
  });

  it("unknown node types render a visible fallback, not a crash", () => {
    const send = vi.fn();
    const weird: UITree = {
      type: "page",
      children: [{ type: "hologram", id: "el-0", props: {} }],
    };
    const dom = renderTree(weird, send);
    expect(dom.textContent).toContain("Unsupported element: hologram");
  });
});
