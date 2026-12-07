// @vitest-environment jsdom
/**
 * Phase 4 renderer tests: form submit value collection, field error
 * rendering, tabs, dataframe, charts, stream output, sidebar layout,
 * file upload, and the busy (loading) button state.
 */
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, describe, expect, it, vi } from "vitest";
import { TreeView } from "./renderer";
import type { UITree } from "./types";

(
  globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }
).IS_REACT_ACT_ENVIRONMENT = true;

let container: HTMLDivElement | null = null;
let root: Root | null = null;

function renderTree(
  tree: UITree,
  send: (message: unknown) => void,
  extra: Record<string, unknown> = {},
) {
  container = document.createElement("div");
  document.body.appendChild(container);
  root = createRoot(container);
  act(() => {
    root?.render(<TreeView tree={tree} send={send} {...extra} />);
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

function setInputValue(input: HTMLInputElement, value: string) {
  const setter = Object.getOwnPropertyDescriptor(
    HTMLInputElement.prototype,
    "value",
  )?.set;
  act(() => {
    setter?.call(input, value);
    input.dispatchEvent(new Event("input", { bubbles: true }));
  });
}

describe("Phase 4 renderer", () => {
  it("form submit collects the form subtree's current values", () => {
    const send = vi.fn();
    const tree: UITree = {
      type: "page",
      children: [
        {
          type: "form",
          id: "el-0",
          props: {},
          children: [
            {
              type: "text_input",
              id: "key-name",
              props: { label: "Name", value: "" },
            },
            {
              type: "text_input",
              id: "key-email",
              props: { label: "Email", value: "" },
            },
            {
              type: "submit_button",
              id: "key-go",
              props: { label: "Sign up" },
            },
          ],
        },
        {
          type: "text_input",
          id: "outside",
          props: { label: "Outside", value: "" },
        },
      ],
    };
    const dom = renderTree(tree, send);
    const nameInput = dom.querySelector<HTMLInputElement>("#key-name");
    const emailInput = dom.querySelector<HTMLInputElement>("#key-email");
    if (!nameInput || !emailInput) {
      throw new Error("form inputs not rendered");
    }
    setInputValue(nameInput, "Ada");
    setInputValue(emailInput, "ada@example.com");
    const submit = [...dom.querySelectorAll("button")].find(
      (button) => button.textContent === "Sign up",
    );
    act(() => {
      submit?.click();
    });
    expect(send).toHaveBeenCalledTimes(1);
    expect(send).toHaveBeenCalledWith({
      type: "event",
      element_id: "key-go",
      event: "submit",
      values: { "key-name": "Ada", "key-email": "ada@example.com" },
    });
  });

  it("renders a field error with role=alert and aria-invalid", () => {
    const send = vi.fn();
    const tree: UITree = {
      type: "page",
      children: [
        {
          type: "text_input",
          id: "key-name",
          props: { label: "Name", value: "", error: "This field is required" },
        },
      ],
    };
    const dom = renderTree(tree, send);
    const alert = dom.querySelector('[role="alert"]');
    expect(alert?.textContent).toBe("This field is required");
    const input = dom.querySelector("input");
    expect(input?.getAttribute("aria-invalid")).toBe("true");
  });

  it("tabs render headers and only the active tab's content; headers send clicks", () => {
    const send = vi.fn();
    const tree: UITree = {
      type: "page",
      children: [
        {
          type: "tab_group",
          id: "el-0",
          props: {},
          children: [
            {
              type: "tab",
              id: "el-1",
              props: { label: "First", active: true },
              children: [
                { type: "text", id: "el-2", props: { text: "First body" } },
              ],
            },
            {
              type: "tab",
              id: "el-3",
              props: { label: "Second", active: false },
              children: [
                { type: "text", id: "el-4", props: { text: "Second body" } },
              ],
            },
          ],
        },
      ],
    };
    const dom = renderTree(tree, send);
    const headers = [
      ...dom.querySelectorAll<HTMLButtonElement>('[role="tab"]'),
    ];
    expect(headers.map((header) => header.textContent)).toEqual([
      "First",
      "Second",
    ]);
    expect(headers[0]?.getAttribute("aria-selected")).toBe("true");
    expect(dom.textContent).toContain("First body");
    expect(dom.textContent).not.toContain("Second body");
    act(() => {
      headers[1]?.click();
    });
    expect(send).toHaveBeenCalledWith({
      type: "event",
      element_id: "el-3",
      event: "click",
    });
  });

  it("dataframe renders header buttons, page rows and the pager footer", () => {
    const send = vi.fn();
    const tree: UITree = {
      type: "page",
      children: [
        {
          type: "dataframe",
          id: "el-0",
          props: {
            columns: ["name", "age"],
            rows: [
              ["Ada", 25],
              ["Bob", 30],
            ],
            page: 1,
            pages: 2,
            total: 3,
            sort_index: null,
            sort_dir: "asc",
          },
          children: [
            {
              type: "button",
              id: "el-1",
              props: { label: "name", variant: "secondary" },
            },
            {
              type: "button",
              id: "el-2",
              props: { label: "age", variant: "secondary" },
            },
            { type: "text", id: "el-3", props: { text: "Page 1 of 2" } },
            {
              type: "button",
              id: "el-4",
              props: {
                label: "Previous",
                variant: "secondary",
                disabled: true,
              },
            },
            {
              type: "button",
              id: "el-5",
              props: { label: "Next", variant: "secondary" },
            },
          ],
        },
      ],
    };
    const dom = renderTree(tree, send);
    const headers = [...dom.querySelectorAll("th")];
    expect(headers.map((header) => header.textContent)).toEqual([
      "name",
      "age",
    ]);
    expect(dom.textContent).toContain("Ada");
    expect(dom.textContent).toContain("Page 1 of 2");
    const next = [...dom.querySelectorAll("button")].find(
      (button) => button.textContent === "Next",
    );
    act(() => {
      next?.click();
    });
    expect(send).toHaveBeenCalledWith({
      type: "event",
      element_id: "el-5",
      event: "click",
    });
  });

  it("chart renders an accessible SVG with a hidden data table", () => {
    const send = vi.fn();
    const tree: UITree = {
      type: "page",
      children: [
        {
          type: "chart",
          id: "el-0",
          props: {
            kind: "bar",
            title: "Sales",
            data: [
              { label: "Mon", value: 3 },
              { label: "Tue", value: 7 },
            ],
          },
        },
      ],
    };
    const dom = renderTree(tree, send);
    const svg = dom.querySelector("svg");
    expect(svg?.getAttribute("role")).toBe("img");
    expect(svg?.getAttribute("aria-label")).toContain("Mon 3");
    expect(svg?.querySelectorAll("rect")).toHaveLength(2);
    const hidden = dom.querySelector(".zv-visually-hidden");
    expect(hidden?.textContent).toContain("Tue");
    expect(hidden?.textContent).toContain("7");
    expect(dom.textContent).toContain("Sales");
  });

  it("stream_output renders its accumulated text", () => {
    const send = vi.fn();
    const tree: UITree = {
      type: "page",
      children: [
        {
          type: "stream_output",
          id: "el-0",
          props: { stream_key: "answer", text: "Hello streamed world" },
        },
      ],
    };
    const dom = renderTree(tree, send);
    expect(dom.querySelector(".zv-stream-output")?.textContent).toBe(
      "Hello streamed world",
    );
  });

  it("sidebar content is split into an aside next to the main column", () => {
    const send = vi.fn();
    const tree: UITree = {
      type: "page",
      children: [
        {
          type: "sidebar",
          id: "el-0",
          props: {},
          children: [
            { type: "text", id: "el-1", props: { text: "Nav stuff" } },
          ],
        },
        { type: "text", id: "el-2", props: { text: "Main stuff" } },
      ],
    };
    const dom = renderTree(tree, send);
    const aside = dom.querySelector("aside.zv-sidebar");
    expect(aside?.textContent).toContain("Nav stuff");
    const main = dom.querySelector(".zv-main");
    expect(main?.textContent).toContain("Main stuff");
    expect(main?.textContent).not.toContain("Nav stuff");
  });

  it("file_upload renders a file input and the stored file's metadata", () => {
    const send = vi.fn();
    const tree: UITree = {
      type: "page",
      children: [
        {
          type: "file_upload",
          id: "key-file",
          props: {
            label: "Pick a file",
            accept: ".txt",
            max_bytes: 100,
            value: { name: "hello.txt", size: 11, content_type: "text/plain" },
          },
        },
      ],
    };
    const dom = renderTree(tree, send, { sessionId: "session-1" });
    const input = dom.querySelector<HTMLInputElement>('input[type="file"]');
    expect(input).not.toBeNull();
    expect(input?.getAttribute("accept")).toBe(".txt");
    expect(dom.textContent).toContain("hello.txt — 11 bytes");
  });

  it("a busy button is disabled, aria-busy and shows a spinner", () => {
    const send = vi.fn();
    const tree: UITree = {
      type: "page",
      children: [{ type: "button", id: "el-0", props: { label: "Save" } }],
    };
    const dom = renderTree(tree, send, { busyIds: new Set(["el-0"]) });
    const button = dom.querySelector("button");
    expect(button?.disabled).toBe(true);
    expect(button?.getAttribute("aria-busy")).toBe("true");
    expect(button?.querySelector(".zv-spinner")).not.toBeNull();
  });
});
