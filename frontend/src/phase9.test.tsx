// @vitest-environment jsdom
/**
 * Phase 9 frontend tests: path-aware session restore and the
 * concurrent-send busy set (App shell, driven through a fake
 * WebSocket and fetch), slider change coalescing, and modal stack
 * stability across re-renders (renderer).
 *
 * Written before the fixes:
 * - restore ignored the path entirely: a session id stored on "/"
 *   was restored on "/other" (no fresh session was created);
 * - one reply cleared the single busyId, so with two sends in flight
 *   the second button stopped looking busy after the first reply;
 * - the slider sent one WebSocket event per drag movement;
 * - the modal trap effect depended on the node object, so any
 *   re-render popped and re-pushed every open modal's stack entry —
 *   when the tree order differed from the open order, the stack (and
 *   therefore which modal Escape closes) shuffled.
 */
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import App from "./App";
import { TreeView } from "./renderer";
import type { UINode, UITree } from "./types";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT =
  true;

// -- App shell harness -----------------------------------------------------------

class FakeWebSocket {
  static instances: FakeWebSocket[] = [];
  static OPEN = 1;
  url: string;
  readyState = 1;
  sent: string[] = [];
  onopen: (() => void) | null = null;
  onmessage: ((event: { data: string }) => void) | null = null;
  onclose: (() => void) | null = null;

  constructor(url: string) {
    this.url = url;
    FakeWebSocket.instances.push(this);
  }

  send(data: string) {
    this.sent.push(data);
  }

  close() {
    this.readyState = 3;
  }

  deliver(payload: unknown) {
    this.onmessage?.({ data: JSON.stringify(payload) });
  }
}

interface FetchCall {
  url: string;
  method: string;
}

const fetchCalls: FetchCall[] = [];
let createdTree: UITree = { type: "page", children: [] };
let restoredTree: UITree | null = null;

const fetchMock = vi.fn(async (input: unknown, init?: { method?: string }) => {
  const url = String(input);
  const method = init?.method ?? "GET";
  fetchCalls.push({ url, method });
  if (url === "/api/sessions" && method === "POST") {
    return {
      ok: true,
      status: 200,
      json: async () => ({ session_id: "created-1", tree: createdTree, effects: [] }),
    };
  }
  if (url.endsWith("/tree")) {
    if (restoredTree === null) {
      return { ok: false, status: 404, json: async () => ({}) };
    }
    return { ok: true, status: 200, json: async () => ({ tree: restoredTree }) };
  }
  throw new Error(`unexpected fetch: ${method} ${url}`);
});

let container: HTMLDivElement | null = null;
let root: Root | null = null;

async function flushAsync() {
  await act(async () => {
    await new Promise((resolve) => setTimeout(resolve, 0));
  });
}

async function mountApp() {
  container = document.createElement("div");
  document.body.appendChild(container);
  root = createRoot(container);
  await act(async () => {
    root?.render(<App />);
  });
  await flushAsync();
  await flushAsync();
  return container;
}

function buttonByLabel(dom: HTMLElement, label: string): HTMLButtonElement {
  const button = Array.from(dom.querySelectorAll("button")).find(
    (candidate) => candidate.textContent?.trim() === label,
  );
  if (!button) throw new Error(`button "${label}" not rendered`);
  return button;
}

function click(button: HTMLButtonElement) {
  act(() => {
    button.dispatchEvent(new MouseEvent("click", { bubbles: true }));
  });
}

beforeEach(() => {
  FakeWebSocket.instances = [];
  fetchCalls.length = 0;
  createdTree = { type: "page", children: [] };
  restoredTree = null;
  window.sessionStorage.clear();
  window.history.pushState({}, "", "/");
  vi.stubGlobal("WebSocket", FakeWebSocket);
  vi.stubGlobal("fetch", fetchMock);
  fetchMock.mockClear();
});

afterEach(() => {
  if (root) {
    act(() => {
      root?.unmount();
    });
  }
  root = null;
  container?.remove();
  container = null;
  vi.unstubAllGlobals();
  vi.useRealTimers();
});

describe("path-aware session restore (Phase 9)", () => {
  it("creates a fresh session when the stored id belongs to another path", async () => {
    window.sessionStorage.setItem("zv-session-id", "old-session");
    window.sessionStorage.setItem("zv-session-path", "/");
    restoredTree = { type: "page", children: [] }; // the old session is still live
    window.history.pushState({}, "", "/other");
    await mountApp();
    // The old session's tree was NOT fetched for reuse...
    expect(fetchCalls).not.toContainEqual({
      url: "/api/sessions/old-session/tree",
      method: "GET",
    });
    // ...a fresh session was created for the current path...
    expect(fetchCalls).toContainEqual({ url: "/api/sessions", method: "POST" });
    // ...and both stored keys now describe the new session + path.
    expect(window.sessionStorage.getItem("zv-session-id")).toBe("created-1");
    expect(window.sessionStorage.getItem("zv-session-path")).toBe("/other");
  });

  it("restores the stored session when the path matches", async () => {
    window.sessionStorage.setItem("zv-session-id", "old-session");
    window.sessionStorage.setItem("zv-session-path", "/");
    restoredTree = {
      type: "page",
      children: [{ type: "text", id: "el-0", props: { text: "restored!" } }],
    };
    const dom = await mountApp();
    expect(fetchCalls).toContainEqual({
      url: "/api/sessions/old-session/tree",
      method: "GET",
    });
    expect(fetchCalls).not.toContainEqual({ url: "/api/sessions", method: "POST" });
    expect(dom.textContent).toContain("restored!");
  });
});

describe("concurrent-send busy state (Phase 9)", () => {
  it("a reply clears only the oldest outstanding send's busy state", async () => {
    createdTree = {
      type: "page",
      children: [
        { type: "button", id: "el-0", props: { label: "Alpha" } },
        { type: "button", id: "el-1", props: { label: "Beta" } },
      ],
    };
    const dom = await mountApp();
    const socket = FakeWebSocket.instances[0];
    if (!socket) throw new Error("no websocket was opened");
    const alpha = buttonByLabel(dom, "Alpha");
    const beta = buttonByLabel(dom, "Beta");
    click(alpha);
    click(beta);
    expect(socket.sent.length).toBe(2);
    expect(alpha.disabled).toBe(true);
    expect(beta.disabled).toBe(true);
    // The first reply ends only Alpha's busy state; Beta's send is
    // still outstanding. (Pre-fix, the single busyId was cleared and
    // Beta stopped looking busy here.)
    act(() => {
      socket.deliver({ type: "tree", tree: createdTree, effects: [] });
    });
    expect(alpha.disabled).toBe(false);
    expect(beta.disabled).toBe(true);
    act(() => {
      socket.deliver({ type: "tree", tree: createdTree, effects: [] });
    });
    expect(beta.disabled).toBe(false);
  });

  it("a blur-commit change reply does not clear a later submit's busy state (M1a race)", async () => {
    // Reviewer-reproduced race (Chromium): clear a required field,
    // Tab through, submit without pausing. The blur-commit `change`
    // and the `submit` are both in flight; replies arrive in send
    // order. Pre-fix only click/submit were queued, so the change
    // reply shifted the queue, cleared the submit's busy state
    // early, and form focus resolved against the pre-error tree —
    // landing on Save instead of the invalid field.
    const formTree = (nameValue: string, error?: string): UITree => ({
      type: "page",
      children: [
        {
          type: "form",
          id: "el-form",
          props: {},
          children: [
            {
              type: "text_input",
              id: "key-name",
              props: {
                label: "Name",
                value: nameValue,
                ...(error ? { error } : {}),
              },
            },
            { type: "submit_button", id: "key-go", props: { label: "Save" } },
          ],
        },
      ],
    });
    createdTree = formTree("Ada");
    const dom = await mountApp();
    const socket = FakeWebSocket.instances[0];
    if (!socket) throw new Error("no websocket was opened");
    const name = document.getElementById("key-name") as HTMLInputElement;
    const save = buttonByLabel(dom, "Save");
    // Clear the required name and blur: commits a `change` event.
    act(() => {
      name.focus();
    });
    const setter = Object.getOwnPropertyDescriptor(
      HTMLInputElement.prototype,
      "value",
    )?.set;
    act(() => {
      setter?.call(name, "");
      name.dispatchEvent(new Event("input", { bubbles: true }));
    });
    act(() => {
      name.blur();
    });
    // Immediately submit, before any reply lands.
    act(() => {
      save.focus();
    });
    click(save);
    const sent = socket.sent.map(
      (raw) => JSON.parse(raw) as { event: string; element_id: string },
    );
    expect(sent.map((message) => message.event)).toEqual(["change", "submit"]);
    expect(save.disabled).toBe(true);
    // The change reply lands first (no error yet): the submit is
    // still outstanding, so Save must stay busy/disabled.
    act(() => {
      socket.deliver({ type: "tree", tree: formTree(""), effects: [] });
    });
    expect(save.disabled).toBe(true);
    // The submit reply carries the validation error: focus moves to
    // the invalid field, and Save re-enables.
    act(() => {
      socket.deliver({
        type: "tree",
        tree: formTree("", "This field is required"),
        effects: [],
      });
    });
    const invalid = document.getElementById("key-name");
    expect(invalid?.getAttribute("aria-invalid")).toBe("true");
    expect(document.activeElement).toBe(invalid);
    expect(buttonByLabel(dom, "Save").disabled).toBe(false);
  });
});

// -- renderer harness --------------------------------------------------------------

function renderTree(tree: UITree, send: (message: unknown) => void) {
  container = document.createElement("div");
  document.body.appendChild(container);
  root = createRoot(container);
  act(() => {
    root?.render(<TreeView tree={tree} send={send} />);
  });
  return container;
}

function setRangeValue(input: HTMLInputElement, value: string) {
  const setter = Object.getOwnPropertyDescriptor(
    HTMLInputElement.prototype,
    "value",
  )?.set;
  act(() => {
    setter?.call(input, value);
    input.dispatchEvent(new Event("input", { bubbles: true }));
  });
}

describe("slider coalescing (Phase 9)", () => {
  it("a drag burst sends at most one event per window and the final value once", () => {
    vi.useFakeTimers();
    const send = vi.fn();
    const tree: UITree = {
      type: "page",
      children: [
        {
          type: "slider",
          id: "key-vol",
          props: { label: "Volume", value: 0, min: 0, max: 100 },
        },
      ],
    };
    const dom = renderTree(tree, send);
    const slider = dom.querySelector<HTMLInputElement>('input[type="range"]');
    if (!slider) throw new Error("slider not rendered");
    // A fast drag: ten movements inside one coalescing window.
    for (const value of ["5", "12", "18", "24", "31", "37", "44", "49", "55", "60"]) {
      setRangeValue(slider, value);
    }
    expect(send).not.toHaveBeenCalled(); // nothing sent yet — coalesced
    act(() => {
      vi.advanceTimersByTime(100);
    });
    expect(send).toHaveBeenCalledTimes(1);
    expect(send).toHaveBeenLastCalledWith({
      type: "event",
      element_id: "key-vol",
      event: "change",
      value: "60",
    });
    // Drag further and release: the final value is flushed on release,
    // exactly once.
    setRangeValue(slider, "75");
    setRangeValue(slider, "80");
    act(() => {
      slider.dispatchEvent(new Event("pointerup", { bubbles: true }));
    });
    expect(send).toHaveBeenCalledTimes(2);
    expect(send).toHaveBeenLastCalledWith({
      type: "event",
      element_id: "key-vol",
      event: "change",
      value: "80",
    });
    // No trailing duplicate of the final value afterwards.
    act(() => {
      vi.advanceTimersByTime(1000);
    });
    expect(send).toHaveBeenCalledTimes(2);
  });
});

describe("modal stack stability (Phase 9)", () => {
  function modalNode(id: string, title: string, text: string): UINode {
    return {
      type: "modal",
      id,
      props: { title, modal_id: id },
      children: [{ type: "text", id: `${id}-text`, props: { text } }],
    };
  }

  function keydown(key: string) {
    act(() => {
      window.dispatchEvent(new KeyboardEvent("keydown", { key }));
    });
  }

  it("a re-render does not reshuffle which modal is topmost", () => {
    const send = vi.fn();
    // Step 1: only modal A is open.
    const dom = renderTree(
      { type: "page", children: [modalNode("el-1", "A", "first")] },
      send,
    );
    expect(dom.querySelectorAll('[role="dialog"]').length).toBe(1);
    // Step 2: modal B opens. The new tree lists B BEFORE A (builder
    // order is not open order) and A's node is a fresh object, as on
    // every re-render. B was opened last, so Escape must close B.
    // (Pre-fix, A's trap effect re-ran on the fresh node object and
    // re-pushed A above B; Escape closed A instead.)
    act(() => {
      root?.render(
        <TreeView
          tree={{
            type: "page",
            children: [modalNode("el-3", "B", "second"), modalNode("el-1", "A", "first")],
          }}
          send={send}
        />,
      );
    });
    keydown("Escape");
    expect(send).toHaveBeenCalledTimes(1);
    expect(send).toHaveBeenCalledWith({
      type: "event",
      element_id: "el-3",
      event: "close",
    });
  });
});
