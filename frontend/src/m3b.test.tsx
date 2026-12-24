// @vitest-environment jsdom
/**
 * M3b frontend tests: session-id rotation adoption (WebSocket
 * reply, tree-fetch restore) and transparent fresh-session restart
 * when the server reports the session expired. Driven through a
 * fake WebSocket/EventSource/fetch, like phase9.test.tsx.
 */
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import App from "./App";
import type { UITree } from "./types";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT =
  true;

class FakeWebSocket {
  static instances: FakeWebSocket[] = [];
  static OPEN = 1;
  readyState = 1;
  sent: string[] = [];
  onopen: (() => void) | null = null;
  onmessage: ((event: { data: string }) => void) | null = null;
  onclose: (() => void) | null = null;

  constructor(public url: string) {
    FakeWebSocket.instances.push(this);
  }

  send(data: string) {
    this.sent.push(data);
  }

  close() {
    this.readyState = 3;
    this.onclose?.();
  }

  deliver(payload: unknown) {
    this.onmessage?.({ data: JSON.stringify(payload) });
  }
}

class FakeEventSource {
  static instances: FakeEventSource[] = [];
  onopen: (() => void) | null = null;
  closed = false;
  private listeners = new Map<string, ((event: { data: string }) => void)[]>();

  constructor(public url: string) {
    FakeEventSource.instances.push(this);
  }

  addEventListener(name: string, listener: (event: { data: string }) => void) {
    const existing = this.listeners.get(name) ?? [];
    existing.push(listener);
    this.listeners.set(name, existing);
  }

  close() {
    this.closed = true;
  }

  deliver(name: string, payload: unknown) {
    for (const listener of this.listeners.get(name) ?? []) {
      listener({ data: JSON.stringify(payload) });
    }
  }
}

const treeWith = (text: string): UITree => ({
  type: "page",
  children: [
    { type: "text", id: "el-0", props: { text } },
    { type: "button", id: "el-1", props: { label: "Go" } },
  ],
});

interface FetchCall {
  url: string;
  method: string;
}

const fetchCalls: FetchCall[] = [];
let createCount = 0;
let restoredPayload: { tree: UITree; session_id?: string } | null = null;

const fetchMock = vi.fn(async (input: unknown, init?: { method?: string }) => {
  const url = String(input);
  const method = init?.method ?? "GET";
  fetchCalls.push({ url, method });
  if (url === "/api/sessions" && method === "POST") {
    createCount += 1;
    return {
      ok: true,
      status: 200,
      json: async () => ({
        session_id: `created-${createCount}`,
        tree: treeWith(`fresh ${createCount}`),
        effects: [],
      }),
    };
  }
  if (url.endsWith("/tree")) {
    if (restoredPayload === null) {
      return { ok: false, status: 404, json: async () => ({}) };
    }
    return { ok: true, status: 200, json: async () => restoredPayload };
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

beforeEach(() => {
  FakeWebSocket.instances = [];
  FakeEventSource.instances = [];
  fetchCalls.length = 0;
  createCount = 0;
  restoredPayload = null;
  window.sessionStorage.clear();
  window.history.pushState({}, "", "/");
  vi.stubGlobal("WebSocket", FakeWebSocket);
  vi.stubGlobal("EventSource", FakeEventSource);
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
});

describe("session-id rotation adoption (M3b)", () => {
  it("adopts the id from a WebSocket reply and reopens SSE under it", async () => {
    const dom = await mountApp();
    expect(window.sessionStorage.getItem("zv-session-id")).toBe("created-1");
    expect(FakeEventSource.instances.map((s) => s.url)).toEqual([
      "/api/sessions/created-1/events",
    ]);
    const socket = FakeWebSocket.instances[0];
    if (!socket) throw new Error("no websocket was opened");
    act(() => {
      socket.deliver({
        type: "tree",
        tree: treeWith("rotated"),
        effects: [],
        session_id: "rotated-2",
      });
    });
    expect(dom.textContent).toContain("rotated");
    expect(window.sessionStorage.getItem("zv-session-id")).toBe("rotated-2");
    // SSE reopened under the new id; the WebSocket stays open.
    expect(FakeEventSource.instances.map((s) => s.url)).toEqual([
      "/api/sessions/created-1/events",
      "/api/sessions/rotated-2/events",
    ]);
    expect(FakeEventSource.instances[0]?.closed).toBe(true);
    expect(FakeWebSocket.instances).toHaveLength(1);
    // Same id again: no churn.
    act(() => {
      socket.deliver({
        type: "tree",
        tree: treeWith("rotated"),
        effects: [],
        session_id: "rotated-2",
      });
    });
    expect(FakeEventSource.instances).toHaveLength(2);
  });

  it("adopts the current id when restoring via a grace alias", async () => {
    window.sessionStorage.setItem("zv-session-id", "old-alias");
    window.sessionStorage.setItem("zv-session-path", "/");
    restoredPayload = { tree: treeWith("restored"), session_id: "current-9" };
    const dom = await mountApp();
    expect(dom.textContent).toContain("restored");
    expect(window.sessionStorage.getItem("zv-session-id")).toBe("current-9");
    expect(FakeWebSocket.instances[0]?.url).toContain("/ws/current-9");
    expect(FakeEventSource.instances[0]?.url).toBe(
      "/api/sessions/current-9/events",
    );
    expect(createCount).toBe(0);
  });

  it("adopts the id from an SSE session event", async () => {
    await mountApp();
    const source = FakeEventSource.instances[0];
    if (!source) throw new Error("no event source was opened");
    act(() => {
      source.deliver("session", { session_id: "via-sse-3" });
    });
    expect(window.sessionStorage.getItem("zv-session-id")).toBe("via-sse-3");
    expect(FakeEventSource.instances[1]?.url).toBe(
      "/api/sessions/via-sse-3/events",
    );
  });
});

describe("expiry restart (M3b)", () => {
  it("starts a fresh session when the server reports expiry", async () => {
    const dom = await mountApp();
    expect(dom.textContent).toContain("fresh 1");
    const socket = FakeWebSocket.instances[0];
    if (!socket) throw new Error("no websocket was opened");
    act(() => {
      socket.deliver({ type: "error", message: "session expired" });
    });
    await flushAsync();
    await flushAsync();
    expect(createCount).toBe(2);
    expect(window.sessionStorage.getItem("zv-session-id")).toBe("created-2");
    expect(dom.textContent).toContain("fresh 2");
    expect(dom.textContent).toContain("Your session expired");
    // New socket + SSE under the fresh id.
    expect(FakeWebSocket.instances[1]?.url).toContain("/ws/created-2");
    expect(FakeEventSource.instances.at(-1)?.url).toBe(
      "/api/sessions/created-2/events",
    );
  });
});
