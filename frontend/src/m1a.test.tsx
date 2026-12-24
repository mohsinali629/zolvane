// @vitest-environment jsdom
/**
 * M1a renderer tests: accessible tabs (ARIA pattern, manual
 * activation, roving tab stop, focus vs selection) and
 * focus/error-linkage for forms. Keyboard behaviour is proven in
 * jsdom only — no real browser is available in this environment.
 */
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, describe, expect, it, vi } from "vitest";
import { TreeView } from "./renderer";
import type { UINode, UITree } from "./types";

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
  if (!container) {
    container = document.createElement("div");
    document.body.appendChild(container);
    root = createRoot(container);
  }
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

function tabGroup(
  id: string,
  labels: string[],
  activeIndex: number,
  props: Record<string, unknown> = {},
): UINode {
  return {
    type: "tab_group",
    id,
    props,
    children: labels.map((label, index) => ({
      type: "tab",
      id: `${id}-t${index}`,
      props: { label, active: index === activeIndex },
      children:
        index === activeIndex
          ? [
              {
                type: "text",
                id: `${id}-body${index}`,
                props: { text: `${label} body` },
              },
            ]
          : [],
    })),
  };
}

function headers(dom: HTMLElement): HTMLButtonElement[] {
  return [...dom.querySelectorAll<HTMLButtonElement>('[role="tab"]')];
}

function keydown(element: HTMLElement, key: string) {
  act(() => {
    element.dispatchEvent(
      new KeyboardEvent("keydown", { key, bubbles: true, cancelable: true }),
    );
  });
}

function focus(element: HTMLElement) {
  act(() => {
    element.focus();
  });
}

describe("M1a tabs", () => {
  it("wires tablist name, tab/panel ids and hidden shells; one tab stop", () => {
    const send = vi.fn();
    const dom = renderTree(
      {
        type: "page",
        children: [tabGroup("g", ["First", "Second"], 0, { label: "Sections" })],
      },
      send,
    );
    const tablist = dom.querySelector('[role="tablist"]');
    expect(tablist?.getAttribute("aria-label")).toBe("Sections");
    const tabs = headers(dom);
    const panels = [...dom.querySelectorAll<HTMLElement>('[role="tabpanel"]')];
    expect(panels).toHaveLength(2);
    tabs.forEach((tab, index) => {
      expect(tab.id).toBe(`g-t${index}-tab`);
      expect(tab.getAttribute("aria-controls")).toBe(`g-t${index}-panel`);
      expect(panels[index]?.id).toBe(`g-t${index}-panel`);
      expect(panels[index]?.getAttribute("aria-labelledby")).toBe(tab.id);
      // The referenced panel exists in the document for every tab.
      expect(document.getElementById(`g-t${index}-panel`)).toBe(panels[index]);
    });
    expect(panels[0]?.hidden).toBe(false);
    expect(panels[0]?.textContent).toContain("First body");
    expect(panels[1]?.hidden).toBe(true);
    expect(panels[1]?.textContent).toBe("");
    // Roving tab stop starts on the selected tab.
    expect(tabs.map((tab) => tab.tabIndex)).toEqual([0, -1]);
  });

  it("defaults the tablist name to Tabs without a label prop", () => {
    const dom = renderTree(
      { type: "page", children: [tabGroup("g", ["Only"], 0)] },
      vi.fn(),
    );
    expect(dom.querySelector('[role="tablist"]')?.getAttribute("aria-label")).toBe(
      "Tabs",
    );
  });

  it("arrows/Home/End move focus without dispatching or selecting", () => {
    const send = vi.fn();
    const dom = renderTree(
      { type: "page", children: [tabGroup("g", ["A", "B", "C"], 0)] },
      send,
    );
    const tabs = headers(dom);
    focus(tabs[0] as HTMLButtonElement);
    keydown(tabs[0] as HTMLButtonElement, "ArrowRight");
    expect(document.activeElement).toBe(tabs[1]);
    keydown(tabs[1] as HTMLButtonElement, "ArrowRight");
    expect(document.activeElement).toBe(tabs[2]);
    keydown(tabs[2] as HTMLButtonElement, "ArrowRight"); // wraps
    expect(document.activeElement).toBe(tabs[0]);
    keydown(tabs[0] as HTMLButtonElement, "ArrowLeft"); // wraps back
    expect(document.activeElement).toBe(tabs[2]);
    keydown(tabs[2] as HTMLButtonElement, "Home");
    expect(document.activeElement).toBe(tabs[0]);
    keydown(tabs[0] as HTMLButtonElement, "End");
    expect(document.activeElement).toBe(tabs[2]);
    // No dispatch, selection untouched, tab stop followed focus.
    expect(send).not.toHaveBeenCalled();
    expect(tabs.map((tab) => tab.getAttribute("aria-selected"))).toEqual([
      "true",
      "false",
      "false",
    ]);
    expect(tabs.map((tab) => tab.tabIndex)).toEqual([-1, -1, 0]);
  });

  it("Enter/Space activate once via native click, never twice", () => {
    const send = vi.fn();
    const dom = renderTree(
      { type: "page", children: [tabGroup("g", ["A", "B"], 0)] },
      send,
    );
    const tabs = headers(dom);
    focus(tabs[0] as HTMLButtonElement);
    keydown(tabs[0] as HTMLButtonElement, "ArrowRight");
    // jsdom does not synthesize the button activation click for
    // Enter/Space; a real browser fires exactly one click. The
    // keydown itself must dispatch nothing, the click exactly once.
    keydown(tabs[1] as HTMLButtonElement, "Enter");
    expect(send).not.toHaveBeenCalled();
    act(() => {
      tabs[1]?.click();
    });
    expect(send).toHaveBeenCalledTimes(1);
    expect(send).toHaveBeenCalledWith({
      type: "event",
      element_id: "g-t1",
      event: "click",
    });
    keydown(tabs[1] as HTMLButtonElement, " ");
    act(() => {
      tabs[1]?.dispatchEvent(
        new KeyboardEvent("keyup", { key: " ", bubbles: true }),
      );
    });
    expect(send).toHaveBeenCalledTimes(1);
  });

  it("keeps focus across a delayed reply; failed selection keeps truth", () => {
    const send = vi.fn();
    const before: UITree = {
      type: "page",
      children: [tabGroup("g", ["A", "B"], 0)],
    };
    const dom = renderTree(before, send);
    let tabs = headers(dom);
    focus(tabs[0] as HTMLButtonElement);
    keydown(tabs[0] as HTMLButtonElement, "ArrowRight");
    act(() => {
      tabs[1]?.click();
    });
    expect(send).toHaveBeenCalledTimes(1);
    // Delayed reply: an unrelated re-render with the old selection.
    renderTree(
      { type: "page", children: [tabGroup("g", ["A", "B"], 0)] },
      send,
    );
    tabs = headers(dom);
    expect(document.activeElement).toBe(tabs[1]);
    expect(tabs[1]?.getAttribute("aria-selected")).toBe("false");
    expect(tabs[0]?.getAttribute("aria-selected")).toBe("true");
    // Reply lands with the new selection: focus stays put.
    renderTree(
      { type: "page", children: [tabGroup("g", ["A", "B"], 1)] },
      send,
    );
    tabs = headers(dom);
    expect(document.activeElement).toBe(tabs[1]);
    expect(tabs[1]?.getAttribute("aria-selected")).toBe("true");
    expect(dom.textContent).toContain("B body");
  });

  it("two groups on one page stay independent", () => {
    const send = vi.fn();
    const dom = renderTree(
      {
        type: "page",
        children: [
          tabGroup("g1", ["A", "B"], 0, { label: "One" }),
          tabGroup("g2", ["C", "D", "E"], 2, { label: "Two" }),
        ],
      },
      send,
    );
    const lists = [...dom.querySelectorAll('[role="tablist"]')];
    expect(lists.map((list) => list.getAttribute("aria-label"))).toEqual([
      "One",
      "Two",
    ]);
    const tabs = headers(dom);
    expect(new Set(tabs.map((tab) => tab.id)).size).toBe(5);
    // Each group has exactly one tab stop, on its selected tab.
    expect(tabs.map((tab) => tab.tabIndex)).toEqual([0, -1, -1, -1, 0]);
    focus(tabs[4] as HTMLButtonElement);
    keydown(tabs[4] as HTMLButtonElement, "ArrowLeft");
    expect(document.activeElement).toBe(tabs[3]);
    expect(tabs.map((tab) => tab.tabIndex)).toEqual([0, -1, -1, 0, -1]);
    expect(send).not.toHaveBeenCalled();
  });

  it("nested tab group inside the active panel works", () => {
    const send = vi.fn();
    const outer = tabGroup("outer", ["Outer A", "Outer B"], 0);
    (outer.children?.[0] as UINode).children = [
      tabGroup("inner", ["Inner A", "Inner B"], 1, { label: "Inner" }),
    ];
    const dom = renderTree({ type: "page", children: [outer] }, send);
    const tabs = headers(dom);
    expect(tabs.map((tab) => tab.textContent)).toEqual([
      "Outer A",
      "Outer B",
      "Inner A",
      "Inner B",
    ]);
    focus(tabs[3] as HTMLButtonElement);
    keydown(tabs[3] as HTMLButtonElement, "ArrowLeft");
    expect(document.activeElement).toBe(tabs[2]);
    act(() => {
      tabs[2]?.click();
    });
    expect(send).toHaveBeenCalledWith({
      type: "event",
      element_id: "inner-t0",
      event: "click",
    });
  });

  it("a disappearing focused tab hands focus to the selected tab", () => {
    const send = vi.fn();
    const dom = renderTree(
      { type: "page", children: [tabGroup("g", ["A", "B", "C"], 0)] },
      send,
    );
    let tabs = headers(dom);
    focus(tabs[0] as HTMLButtonElement);
    keydown(tabs[0] as HTMLButtonElement, "End");
    expect(document.activeElement).toBe(tabs[2]);
    // Tab C vanishes (conditional tabs); selection stays on A.
    renderTree(
      { type: "page", children: [tabGroup("g", ["A", "B"], 0)] },
      send,
    );
    tabs = headers(dom);
    expect(document.activeElement).toBe(tabs[0]);
    expect(tabs.map((tab) => tab.tabIndex)).toEqual([0, -1]);
  });

  it("RTL reverses arrow direction", () => {
    const send = vi.fn();
    const dom = renderTree(
      { type: "page", children: [tabGroup("g", ["A", "B", "C"], 0)] },
      send,
    );
    dom.setAttribute("dir", "rtl");
    const tabs = headers(dom);
    focus(tabs[0] as HTMLButtonElement);
    keydown(tabs[0] as HTMLButtonElement, "ArrowRight");
    expect(document.activeElement).toBe(tabs[2]); // previous, wrapped
    keydown(tabs[2] as HTMLButtonElement, "ArrowLeft");
    expect(document.activeElement).toBe(tabs[0]); // next in RTL
    expect(send).not.toHaveBeenCalled();
  });

  it("fresh mount (reconnect) puts the tab stop on the selected tab", () => {
    const send = vi.fn();
    const dom = renderTree(
      { type: "page", children: [tabGroup("g", ["A", "B"], 1)] },
      send,
    );
    const tabs = headers(dom);
    expect(tabs.map((tab) => tab.tabIndex)).toEqual([-1, 0]);
    expect(document.activeElement).toBe(document.body);
  });

  it("panel is a tab stop only when it has no focusable descendants", () => {
    const send = vi.fn();
    // Text-only active panel: the panel itself is the tab stop.
    let dom = renderTree(
      { type: "page", children: [tabGroup("g", ["A", "B"], 0)] },
      send,
    );
    let panels = [...dom.querySelectorAll<HTMLElement>('[role="tabpanel"]')];
    expect(panels.map((panel) => panel.tabIndex)).toEqual([0, -1]);
    // Active panel containing a form: no dead header → panel stop;
    // Tab goes straight to the first field.
    const withForm = tabGroup("g", ["A", "B"], 0);
    (withForm.children?.[0] as UINode).children = [
      {
        type: "form",
        id: "el-form",
        props: {},
        children: [
          {
            type: "text_input",
            id: "key-name",
            props: { label: "Name", value: "" },
          },
          { type: "submit_button", id: "key-go", props: { label: "Save" } },
        ],
      },
    ];
    dom = renderTree({ type: "page", children: [withForm] }, send);
    panels = [...dom.querySelectorAll<HTMLElement>('[role="tabpanel"]')];
    expect(panels.map((panel) => panel.tabIndex)).toEqual([-1, -1]);
    // A panel whose only control is disabled has no focusable
    // descendant either, so it keeps its tab stop.
    const disabledOnly = tabGroup("g", ["A", "B"], 0);
    (disabledOnly.children?.[0] as UINode).children = [
      {
        type: "button",
        id: "key-off",
        props: { label: "Off", disabled: true },
      },
    ];
    dom = renderTree({ type: "page", children: [disabledOnly] }, send);
    panels = [...dom.querySelectorAll<HTMLElement>('[role="tabpanel"]')];
    expect(panels.map((panel) => panel.tabIndex)).toEqual([0, -1]);
  });

  it("re-entry after leaving the tablist lands on the selected tab", () => {
    const send = vi.fn();
    const dom = renderTree(
      {
        type: "page",
        children: [
          tabGroup("g", ["A", "B", "C"], 0),
          { type: "button", id: "key-out", props: { label: "Outside" } },
        ],
      },
      send,
    );
    const tabs = headers(dom);
    const outside = [...dom.querySelectorAll("button")].find(
      (candidate) => candidate.textContent === "Outside",
    ) as HTMLButtonElement;
    focus(tabs[0] as HTMLButtonElement);
    keydown(tabs[0] as HTMLButtonElement, "ArrowRight");
    expect(document.activeElement).toBe(tabs[1]);
    expect(tabs.map((tab) => tab.tabIndex)).toEqual([-1, 0, -1]);
    // Focus leaves the tablist without activating B: the roving
    // stop resets to the selected tab (APG re-entry), so tabbing
    // back in lands on A, not the last-focused inactive B.
    focus(outside);
    expect(tabs.map((tab) => tab.tabIndex)).toEqual([0, -1, -1]);
    expect(tabs[0]?.getAttribute("aria-selected")).toBe("true");
    expect(send).not.toHaveBeenCalled();
  });
});

function formTree(errors: Record<string, string> = {}): UITree {
  const field = (
    id: string,
    label: string,
  ): UINode => ({
    type: "text_input",
    id,
    props: { label, value: "", ...(errors[id] ? { error: errors[id] } : {}) },
  });
  return {
    type: "page",
    children: [
      {
        type: "form",
        id: "el-form",
        props: {},
        children: [
          field("key-name", "Name"),
          field("key-email", "Email"),
          { type: "submit_button", id: "key-go", props: { label: "Save" } },
        ],
      },
      {
        type: "text_input",
        id: "outside",
        props: { label: "Outside", value: "" },
      },
    ],
  };
}

function submitButton(dom: HTMLElement): HTMLButtonElement {
  const button = [...dom.querySelectorAll("button")].find(
    (candidate) => candidate.textContent === "Save",
  );
  if (!button) {
    throw new Error("submit button not rendered");
  }
  return button;
}

describe("M1a form focus and error linkage", () => {
  it("links errors via aria-describedby + aria-invalid on every field kind", () => {
    const dom = renderTree(
      {
        type: "page",
        children: [
          {
            type: "text_input",
            id: "key-name",
            props: { label: "Name", value: "", error: "Required" },
          },
          {
            type: "select",
            id: "key-kind",
            props: {
              label: "Kind",
              options: ["a", "b"],
              value: "a",
              error: "Pick again",
            },
          },
          {
            type: "checkbox",
            id: "key-agree",
            props: { label: "Agree", value: false, error: "Must agree" },
          },
        ],
      },
      vi.fn(),
    );
    for (const [id, message] of [
      ["key-name", "Required"],
      ["key-kind", "Pick again"],
      ["key-agree", "Must agree"],
    ] as const) {
      const field = document.getElementById(id);
      expect(field?.getAttribute("aria-invalid")).toBe("true");
      expect(field?.getAttribute("aria-describedby")).toBe(`${id}-error`);
      const error = document.getElementById(`${id}-error`);
      expect(error?.textContent).toBe(message);
      expect(error?.getAttribute("role")).toBe("alert");
    }
    expect(dom.querySelectorAll('[role="alert"]')).toHaveLength(3);
  });

  it("validation failure focuses the first invalid field", () => {
    const send = vi.fn();
    const dom = renderTree(formTree(), send);
    const submit = submitButton(dom);
    focus(submit);
    act(() => {
      submit.click();
    });
    expect(send).toHaveBeenCalledTimes(1);
    // Reply outstanding: submit busy/disabled (focus would drop).
    renderTree(formTree(), send, { busyIds: new Set(["key-go"]) });
    expect(submitButton(dom).disabled).toBe(true);
    // Reply lands with errors on both fields.
    renderTree(
      formTree({
        "key-name": "This field is required",
        "key-email": "Enter a valid email address",
      }),
      send,
      { busyIds: new Set<string>() },
    );
    expect(document.activeElement).toBe(document.getElementById("key-name"));
    expect(
      document.getElementById("key-name")?.getAttribute("aria-describedby"),
    ).toBe("key-name-error");
  });

  it("successful save returns focus to the submit button", () => {
    const send = vi.fn();
    const dom = renderTree(formTree(), send);
    const submit = submitButton(dom);
    focus(submit);
    act(() => {
      submit.click();
    });
    renderTree(formTree(), send, { busyIds: new Set(["key-go"]) });
    renderTree(formTree(), send, { busyIds: new Set<string>() });
    expect(document.activeElement).toBe(submitButton(dom));
    expect(document.activeElement).not.toBe(document.body);
  });

  it("re-submitting with the same errors focuses the field again", () => {
    const send = vi.fn();
    const errors = { "key-name": "This field is required" };
    const dom = renderTree(formTree(), send);
    const submit = submitButton(dom);
    focus(submit);
    act(() => {
      submit.click();
    });
    renderTree(formTree(), send, { busyIds: new Set(["key-go"]) });
    renderTree(formTree(errors), send, { busyIds: new Set<string>() });
    expect(document.activeElement).toBe(document.getElementById("key-name"));
    // User goes back to Save and submits again without fixing it.
    focus(submitButton(dom));
    act(() => {
      submitButton(dom).click();
    });
    renderTree(formTree(errors), send, { busyIds: new Set(["key-go"]) });
    renderTree(formTree(errors), send, { busyIds: new Set<string>() });
    expect(document.activeElement).toBe(document.getElementById("key-name"));
  });

  it("does not steal focus moved outside the form during a slow reply", () => {
    const send = vi.fn();
    const dom = renderTree(formTree(), send);
    const submit = submitButton(dom);
    focus(submit);
    act(() => {
      submit.click();
    });
    renderTree(formTree(), send, { busyIds: new Set(["key-go"]) });
    const outside = document.getElementById("outside") as HTMLElement;
    focus(outside);
    renderTree(
      formTree({ "key-name": "This field is required" }),
      send,
      { busyIds: new Set<string>() },
    );
    expect(document.activeElement).toBe(outside);
  });
});
