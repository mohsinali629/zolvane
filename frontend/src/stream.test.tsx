// @vitest-environment jsdom
/**
 * M2b step 2 app-shell stream tests: sequenced delta application,
 * gap-triggered tree resync, and protocol-3 -> 2 fallback against
 * an older server (legacy full-text frames). Driven through a fake
 * WebSocket/EventSource/fetch, like phase9.test.tsx.
 */
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import App from "./App";
import type { UITree } from "./types";

(
  globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }
).IS_REACT_ACT_ENVIRONMENT = true;

class FakeWebSocket {
  static instances: FakeWebSocket[] = [];
  static OPEN = 1;
  readyState = 1;
  onopen: (() => void) | null = null;
  onmessage: ((event: { data: string }) => void) | null = null;
  onclose: (() => void) | null = null;

  constructor(public url: string) {
    FakeWebSocket.instances.push(this);
  }

  send() {}
  close() {
    this.readyState = 3;
  }
}

class FakeEventSource {
  static instances: FakeEventSource[] = [];
  onopen: (() => void) | null = null;
  private listeners = new Map<string, ((event: { data: string }) => void)[]>();

  constructor(public url: string) {
    FakeEventSource.instances.push(this);
  }

  addEventListener(name: string, listener: (event: { data: string }) => void) {
    const existing = this.listeners.get(name) ?? [];
    existing.push(listener);
    this.listeners.set(name, existing);
  }

  close() {}

  deliver(name: string, payload: unknown) {
    for (const listener of this.listeners.get(name) ?? []) {
      listener({ data: JSON.stringify(payload) });
    }
  }
}

const streamTree = (text: string, seq: number): UITree => ({
  type: "page",
  children: [
    {
      type: "stream_output",
      id: "el-0",
      props: { stream_key: "answer", text, stream_seq: seq },
    },
  ],
});

interface FetchCall {
  url: string;
  method: string;
  body?: string;
}

const fetchCalls: FetchCall[] = [];
let createdTree: UITree = streamTree("initial", 0);
let snapshotTree: UITree = streamTree("initial", 0);
let rejectProtocol3 = false;

const fetchMock = vi.fn(
  async (input: unknown, init?: { method?: string; body?: string }) => {
    const url = String(input);
    const method = init?.method ?? "GET";
    fetchCalls.push({ url, method, body: init?.body });
    if (url === "/api/sessions" && method === "POST") {
      const protocol = JSON.parse(init?.body ?? "{}").protocol as number;
      if (rejectProtocol3 && protocol === 3) {
        return { ok: false, status: 400, json: async () => ({}) };
      }
      return {
        ok: true,
        status: 200,
        json: async () => ({
          session_id: "created-1",
          tree: createdTree,
          effects: [],
        }),
      };
    }
    if (url.endsWith("/tree")) {
      return {
        ok: true,
        status: 200,
        json: async () => ({ tree: snapshotTree }),
      };
    }
    throw new Error(`unexpected fetch: ${method} ${url}`);
  },
);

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

function treeFetches(): number {
  return fetchCalls.filter((call) => call.url.endsWith("/tree")).length;
}

beforeEach(() => {
  FakeWebSocket.instances = [];
  FakeEventSource.instances = [];
  fetchCalls.length = 0;
  createdTree = streamTree("initial", 0);
  snapshotTree = streamTree("initial", 0);
  rejectProtocol3 = false;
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

describe("sequenced stream deltas (M2b step 2)", () => {
  it("negotiates protocol 3, appends deltas, resyncs on a gap", async () => {
    const dom = await mountApp();
    const create = fetchCalls.find((call) => call.url === "/api/sessions");
    expect(JSON.parse(create?.body ?? "{}").protocol).toBe(3);
    const source = FakeEventSource.instances[0];
    if (!source) throw new Error("no EventSource was opened");
    // First open with a stream node present resyncs from the tree.
    act(() => {
      source.onopen?.();
    });
    await flushAsync();
    expect(treeFetches()).toBe(1);
    expect(dom.textContent).toContain("initial");

    act(() => {
      source.deliver("stream", { key: "answer", seq: 1, chunk: " one" });
    });
    expect(dom.textContent).toContain("initial one");

    // Gap (seq 3 without 2): nothing appended; tree resync recovers.
    snapshotTree = streamTree("initial one two three", 3);
    act(() => {
      source.deliver("stream", { key: "answer", seq: 3, chunk: " three" });
    });
    expect(dom.textContent).toContain("initial one");
    expect(dom.textContent).not.toContain("three");
    await flushAsync();
    await flushAsync();
    expect(dom.textContent).toContain("initial one two three");
    expect(treeFetches()).toBe(2);

    // Duplicate of an applied seq: ignored, no extra fetch.
    act(() => {
      source.deliver("stream", { key: "answer", seq: 3, chunk: " three" });
    });
    await flushAsync();
    expect(dom.textContent).toContain("initial one two three");
    expect(treeFetches()).toBe(2);
  });

  it("falls back to protocol 2 and legacy frames on an older server", async () => {
    rejectProtocol3 = true;
    const dom = await mountApp();
    const protocols = fetchCalls
      .filter((call) => call.url === "/api/sessions")
      .map((call) => JSON.parse(call.body ?? "{}").protocol as number);
    expect(protocols).toEqual([3, 2]);
    const source = FakeEventSource.instances[0];
    if (!source) throw new Error("no EventSource was opened");
    act(() => {
      source.deliver("stream", {
        key: "answer",
        chunk: " legacy",
        text: "initial legacy",
      });
    });
    expect(dom.textContent).toContain("initial legacy");
  });
});
