// @vitest-environment jsdom
/**
 * M1c renderer tests: alert / empty_state roles, selected button
 * (aria-current), form error summary links, the dirty indicator,
 * and the announce live regions. jsdom only — live-region
 * announcement timing and visual motion need a real browser.
 */
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, describe, expect, it, vi } from "vitest";
import { AnnounceRegion } from "./announce";
import { TreeView } from "./renderer";
import type { UINode, UITree } from "./types";

(
  globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }
).IS_REACT_ACT_ENVIRONMENT = true;

let container: HTMLDivElement | null = null;
let root: Root | null = null;

function renderTree(tree: UITree, send: (message: unknown) => void = () => {}) {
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

function renderElement(element: React.ReactNode) {
  if (!container) {
    container = document.createElement("div");
    document.body.appendChild(container);
    root = createRoot(container);
  }
  act(() => {
    root?.render(element);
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

function node(
  type: string,
  id: string,
  props: Record<string, unknown> = {},
  children?: UINode[],
): UINode {
  return { type, id, props, children };
}

function treeOf(...children: UINode[]): UITree {
  return { type: "page", children };
}

describe("alert", () => {
  it("error alerts are assertive, other variants polite, variant named", () => {
    const el = renderTree(
      treeOf(
        node("alert", "a1", {
          message: "Saved.",
          variant: "success",
          title: "Done",
        }),
        node("alert", "a2", { message: "Broken.", variant: "error" }),
        node("alert", "a3", { message: "Plain note." }),
      ),
    );
    const alerts = el.querySelectorAll(".zv-alert");
    expect(alerts).toHaveLength(3);
    expect(alerts[0]?.getAttribute("role")).toBe("status");
    expect(alerts[0]?.className).toContain("zv-alert-success");
    expect(alerts[0]?.textContent).toContain("Success: ");
    expect(alerts[0]?.textContent).toContain("Done");
    expect(alerts[0]?.textContent).toContain("Saved.");
    expect(alerts[1]?.getAttribute("role")).toBe("alert");
    expect(alerts[1]?.textContent).toContain("Error: ");
    expect(alerts[2]?.getAttribute("role")).toBe("status");
    expect(alerts[2]?.className).toContain("zv-alert-info");
  });
});

describe("empty_state", () => {
  it("renders a status panel with title and description", () => {
    const el = renderTree(
      treeOf(
        node("empty_state", "e1", {
          title: "No projects match 'zzz'.",
          description: "Clear the search to see all projects.",
        }),
      ),
    );
    const panel = el.querySelector(".zv-empty-state");
    expect(panel?.getAttribute("role")).toBe("status");
    expect(panel?.textContent).toContain("No projects match 'zzz'.");
    expect(panel?.textContent).toContain("Clear the search");
  });
});

describe("selected button", () => {
  it("carries aria-current and selection styling only when selected", () => {
    const send = vi.fn();
    const el = renderTree(
      treeOf(
        node("button", "key-a", {
          label: "Current",
          variant: "secondary",
          selected: true,
        }),
        node("button", "key-b", { label: "Other", variant: "secondary" }),
      ),
      send,
    );
    const [current, other] = Array.from(el.querySelectorAll("button"));
    expect(current?.getAttribute("aria-current")).toBe("true");
    expect(current?.className).toContain("zv-button-selected");
    expect(other?.hasAttribute("aria-current")).toBe(false);
    expect(other?.className).not.toContain("zv-button-selected");
    // Clicking still dispatches the ordinary click event.
    act(() => {
      current?.click();
    });
    expect(send).toHaveBeenCalledWith({
      type: "event",
      element_id: "key-a",
      event: "click",
    });
  });
});

describe("form error summary", () => {
  function formTree(withSummary: boolean): UITree {
    const children: UINode[] = [];
    if (withSummary) {
      children.push(
        node("form_error_summary", "key-edit-error-summary", {
          errors: [
            {
              field_id: "key-name",
              label: "Project name",
              message: "This field is required",
            },
            {
              field_id: "key-team",
              label: "Team",
              message: "This field is required",
            },
          ],
        }),
      );
    }
    children.push(
      node("text_input", "key-name", {
        label: "Project name",
        value: "",
        error: "This field is required",
      }),
      node("text_input", "key-team", {
        label: "Team",
        value: "",
        error: "This field is required",
      }),
      node("submit_button", "key-save", { label: "Save" }),
    );
    return treeOf(node("form", "key-edit", {}, children));
  }

  it("lists errors with links that focus the field", () => {
    const el = renderTree(formTree(true));
    const summary = el.querySelector(".zv-form-error-summary");
    expect(summary?.getAttribute("role")).toBe("alert");
    expect(summary?.textContent).toContain("There are 2 errors in this form");
    const links = Array.from(summary?.querySelectorAll("a") ?? []);
    expect(links.map((link) => link.textContent)).toEqual([
      "Project name: This field is required",
      "Team: This field is required",
    ]);
    act(() => {
      links[1]?.click();
    });
    expect(document.activeElement?.id).toBe("key-team");
  });

  it("renders nothing for an empty error list", () => {
    const el = renderTree(
      treeOf(node("form_error_summary", "s1", { errors: [] })),
    );
    expect(el.querySelector(".zv-form-error-summary")).toBeNull();
  });
});

describe("dirty indicator", () => {
  function dirtyFormTree(nameValue: string, teamValue: string): UITree {
    return treeOf(
      node("form", "key-edit", { dirty_indicator: true }, [
        node("text_input", "key-name", {
          label: "Project name",
          value: nameValue,
        }),
        node("text_input", "key-team", { label: "Team", value: teamValue }),
        node("select", "key-status", {
          label: "Status",
          value: "Active",
          options: ["Active", "Draft"],
        }),
        node("submit_button", "key-save", { label: "Save" }),
      ]),
    );
  }

  function typeInto(el: HTMLElement, id: string, value: string) {
    const input = el.querySelector<HTMLInputElement>(`#${id}`);
    if (!input) {
      throw new Error(`input ${id} not found`);
    }
    const setter = Object.getOwnPropertyDescriptor(
      window.HTMLInputElement.prototype,
      "value",
    )?.set;
    act(() => {
      setter?.call(input, value);
      input.dispatchEvent(new Event("input", { bubbles: true }));
    });
  }

  it("counts unsaved drafts, ignores immediate-commit fields, clears on adopt", () => {
    const el = renderTree(dirtyFormTree("Revenue", "Analytics"));
    expect(el.querySelector(".zv-form-dirty")).toBeNull();

    typeInto(el, "key-name", "Revenue v2");
    expect(el.querySelector(".zv-form-dirty")?.textContent).toContain(
      "1 unsaved change",
    );
    expect(el.querySelector(".zv-form-dirty")?.getAttribute("role")).toBe(
      "status",
    );

    typeInto(el, "key-team", "Design");
    expect(el.querySelector(".zv-form-dirty")?.textContent).toContain(
      "2 unsaved changes",
    );

    // Typing back to the server value cleans that field.
    typeInto(el, "key-team", "Analytics");
    expect(el.querySelector(".zv-form-dirty")?.textContent).toContain(
      "1 unsaved change",
    );

    // Server adopts the draft (reply tree carries the new value):
    // the indicator clears without any event traffic of its own.
    renderTree(dirtyFormTree("Revenue v2", "Analytics"));
    expect(el.querySelector(".zv-form-dirty")).toBeNull();
  });

  it("stays hidden when the form did not opt in", () => {
    const tree = dirtyFormTree("Revenue", "Analytics");
    (tree.children[0]?.props as Record<string, unknown>).dirty_indicator =
      undefined;
    const el = renderTree(tree);
    typeInto(el, "key-name", "Changed");
    expect(el.querySelector(".zv-form-dirty")).toBeNull();
  });
});

describe("announce region", () => {
  it("renders polite and assertive live regions, replacing repeats", () => {
    const el = renderElement(
      <AnnounceRegion
        polite={{ id: 1, message: "3 projects found" }}
        assertive={null}
      />,
    );
    const status = el.querySelector('[role="status"]');
    const alert = el.querySelector('[role="alert"]');
    expect(status?.textContent).toBe("3 projects found");
    expect(status?.className).toContain("zv-visually-hidden");
    expect(alert?.textContent).toBe("");

    const firstSpan = status?.querySelector("span");
    renderElement(
      <AnnounceRegion
        polite={{ id: 2, message: "3 projects found" }}
        assertive={{ id: 3, message: "Save failed" }}
      />,
    );
    // Same text, new node: a live region announces the replacement.
    expect(el.querySelector('[role="status"] span')).not.toBe(firstSpan);
    expect(el.querySelector('[role="alert"]')?.textContent).toBe("Save failed");
  });
});
