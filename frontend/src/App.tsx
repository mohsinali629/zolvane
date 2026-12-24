/**
 * Zolvane app shell: owns the session and the WebSocket connection.
 *
 * Lifecycle:
 *  1. On load, restore the stored session id (sessionStorage) by fetching
 *     its current tree — but only if the id was stored for THIS path
 *     (Phase 9: the stored path is kept alongside the id; a session
 *     belongs to the page that created it, so an id from another page
 *     of the same app must not be reused here). Otherwise create a
 *     fresh session with POST /api/sessions for the current path
 *     (protocol 2: patch replies enabled — see ./patch.ts).
 *  2. Open WebSocket /ws/{session_id}; render every {"type":"tree"}
 *     message and apply every {"type":"patch"} message to the local
 *     tree; show {"type":"error"} messages in a visible banner. While a
 *     click/submit reply is outstanding, that button is busy (Phase 9:
 *     tracked as a set — concurrent sends keep their own buttons busy
 *     until their own replies arrive). Every send is queued FIFO, not
 *     just click/submit: the server answers each event message with
 *     exactly one reply in send order, so a blur-commit `change` reply
 *     must not be mistaken for a later submit's reply (M1a fix pass).
 *  3. Open the SSE channel /api/sessions/{session_id}/events for
 *     streaming: "stream" events update stream_output nodes locally,
 *     "refresh" re-fetches the tree, and an "error" event (a generator
 *     raised mid-stream) is shown in the error banner.
 *  4. On WebSocket close, retry with backoff (3 attempts: ~0.5s, 1s, 2s).
 *     If reconnecting fails, fetch the session's latest tree over HTTP so
 *     the user at least sees their last known state.
 */

import { useCallback, useEffect, useRef, useState } from "react";
import { applyPatch, applyStreamText } from "./patch";
import { TreeView } from "./renderer";
import { ToastRegion, type ToastItem } from "./toasts";
import {
  applyTheme,
  initialTheme,
  nextTheme,
  resolveAppTheme,
  storedTheme,
  THEME_STORAGE_KEY,
  ThemeToggle,
  type Theme,
} from "./theme";
import type { ClientEventMessage, Effect, ServerMessage, UITree } from "./types";

const SESSION_STORAGE_KEY = "zv-session-id";
/** The path the stored session id was created for (Phase 9). */
const SESSION_PATH_STORAGE_KEY = "zv-session-path";
const MAX_RECONNECT_ATTEMPTS = 3;
const TOAST_AUTO_DISMISS_MS = 5000;

interface CreatedSession {
  session_id: string;
  tree: UITree;
  effects?: Effect[];
}

async function createSession(path: string): Promise<CreatedSession> {
  const response = await fetch("/api/sessions", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    // Protocol 2: the server may answer events with patch replies
    // instead of full trees (it falls back to trees whenever a patch
    // would not be smaller). Session creation still returns a tree.
    body: JSON.stringify({ path, protocol: 2 }),
  });
  if (!response.ok) {
    throw new Error(`session creation failed (HTTP ${response.status})`);
  }
  return (await response.json()) as CreatedSession;
}

async function fetchTree(sessionId: string): Promise<UITree | null> {
  const response = await fetch(`/api/sessions/${sessionId}/tree`);
  if (!response.ok) {
    return null;
  }
  const payload = (await response.json()) as { tree: UITree };
  return payload.tree;
}

export default function App() {
  const [tree, setTree] = useState<UITree | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [connected, setConnected] = useState(false);
  const [theme, setTheme] = useState<Theme>(initialTheme);
  const [toasts, setToasts] = useState<ToastItem[]>([]);
  const [sessionId, setSessionId] = useState<string | null>(null);
  const [busyIds, setBusyIds] = useState<ReadonlySet<string>>(() => new Set());
  // Sends whose replies are still outstanding, in send order
  // (Phase 9, completed in the M1a fix pass). Replies carry no
  // element id, but the server processes one connection's messages
  // sequentially and answers every event message with exactly one
  // reply, so replies arrive in send order and each reply ends the
  // OLDEST outstanding send. ALL sends are queued — including
  // blur-commit `change` and modal `close`, which show no busy
  // state (`busy: false`) — because queueing only click/submit let
  // an earlier change reply shift the queue and clear a later
  // submit's busy state before the submit's own reply (carrying
  // the validation errors) had landed, so form focus resolved
  // against the pre-error tree.
  const busyQueueRef = useRef<{ elementId: string; busy: boolean }[]>([]);
  const socketRef = useRef<WebSocket | null>(null);
  const eventSourceRef = useRef<EventSource | null>(null);
  const sessionIdRef = useRef<string | null>(null);
  const attemptsRef = useRef(0);
  const unmountedRef = useRef(false);
  const reconnectTimerRef = useRef<number | undefined>(undefined);
  const toastIdRef = useRef(0);
  const appThemeAppliedRef = useRef(false);

  const dismissToast = useCallback((id: number) => {
    setToasts((current) => current.filter((toast) => toast.id !== id));
  }, []);

  const pushEffects = useCallback(
    (effects: Effect[] | undefined) => {
      if (!effects) {
        return;
      }
      for (const effect of effects) {
        if (effect.type !== "toast") {
          continue;
        }
        toastIdRef.current += 1;
        const id = toastIdRef.current;
        setToasts((current) => [...current, { ...effect, id }]);
        window.setTimeout(() => dismissToast(id), TOAST_AUTO_DISMISS_MS);
      }
    },
    [dismissToast],
  );

  // The app's initial theme (from the first tree) applies only when the
  // visitor has no stored choice of their own.
  const applyAppTheme = useCallback((appTheme: string | undefined) => {
    if (appThemeAppliedRef.current) {
      return;
    }
    appThemeAppliedRef.current = true;
    if (!storedTheme()) {
      setTheme(resolveAppTheme(appTheme));
    }
  }, []);

  useEffect(() => {
    applyTheme(theme);
  }, [theme]);

  const toggleTheme = useCallback(() => {
    setTheme((current) => {
      const next = nextTheme(current);
      try {
        window.localStorage.setItem(THEME_STORAGE_KEY, next);
      } catch {
        // Storage unavailable (private mode etc.): the toggle still works
        // for this page view; it just won't persist.
      }
      return next;
    });
  }, []);

  const connect = useCallback(() => {
    const sessionId = sessionIdRef.current;
    if (!sessionId || unmountedRef.current) {
      return;
    }
    const protocol = window.location.protocol === "https:" ? "wss:" : "ws:";
    const socket = new WebSocket(
      `${protocol}//${window.location.host}/ws/${sessionId}`,
    );
    socketRef.current = socket;

    socket.onopen = () => {
      attemptsRef.current = 0;
      setConnected(true);
    };
    socket.onmessage = (event: MessageEvent<string>) => {
      let message: ServerMessage;
      try {
        message = JSON.parse(event.data) as ServerMessage;
      } catch {
        setError("Received a malformed message from the server.");
        return;
      }
      // Any reply — tree, patch or error — ends the OLDEST
      // outstanding send (Phase 9 FIFO). Before Phase 9 a single
      // busyId was cleared by any reply, so with two sends in flight
      // the second button stopped looking busy when the first reply
      // arrived. Only click/submit sends carry busy state; a
      // change/close reply simply retires its own queue entry. The
      // busy id is cleared only when no other outstanding send for
      // the same element remains (double-clicking one button keeps
      // it busy until its last reply).
      const finished = busyQueueRef.current.shift();
      if (
        finished?.busy &&
        !busyQueueRef.current.some(
          (entry) => entry.busy && entry.elementId === finished.elementId,
        )
      ) {
        setBusyIds((current) => {
          const next = new Set(current);
          next.delete(finished.elementId);
          return next;
        });
      }
      if (message.type === "tree") {
        setTree(message.tree);
        setError(null);
        applyAppTheme(message.tree.theme);
        pushEffects(message.effects);
      } else if (message.type === "patch") {
        setTree((current) => (current ? applyPatch(current, message.ops) : current));
        setError(null);
        pushEffects(message.effects);
      } else {
        setError(message.message);
      }
    };
    socket.onclose = () => {
      setConnected(false);
      // No reply will ever arrive for sends outstanding on a closed
      // socket — clear their busy state rather than leaving buttons
      // disabled forever.
      busyQueueRef.current = [];
      setBusyIds(new Set());
      if (unmountedRef.current) {
        return;
      }
      if (attemptsRef.current < MAX_RECONNECT_ATTEMPTS) {
        const delay = 500 * 2 ** attemptsRef.current;
        attemptsRef.current += 1;
        reconnectTimerRef.current = window.setTimeout(connect, delay);
        return;
      }
      // Out of retries: restore the last known tree over HTTP.
      void fetchTree(sessionId).then((restored) => {
        if (restored) {
          setTree(restored);
        }
        setError(
          "Connection to the server was lost. Showing the last known state — reload the page to reconnect.",
        );
      });
    };
  }, []);

  // SSE channel (Phase 4 streaming): "stream" events update the
  // matching stream_output node's text locally; a "refresh" event (a
  // generator finished) re-fetches the whole tree over HTTP.
  const openEventStream = useCallback((id: string) => {
    if (typeof EventSource === "undefined") {
      return;
    }
    eventSourceRef.current?.close();
    const source = new EventSource(`/api/sessions/${id}/events`);
    eventSourceRef.current = source;
    source.addEventListener("stream", (event: MessageEvent<string>) => {
      try {
        const data = JSON.parse(event.data) as { key: string; text: string };
        setTree((current) =>
          current ? applyStreamText(current, data.key, data.text) : current,
        );
      } catch {
        // A malformed stream event must not break the page.
      }
    });
    source.addEventListener("refresh", () => {
      void fetchTree(id).then((restored) => {
        if (restored && !unmountedRef.current) {
          setTree(restored);
        }
      });
    });
    // A generator that raises mid-stream produces an SSE "error" event
    // with {"key", "message"}: show it in the error banner so the
    // partial buffer is not mistaken for a finished stream. (Native
    // EventSource connection errors also use the "error" event name
    // but carry no data — those are ignored here; the banner is only
    // for server-sent stream failures.)
    source.addEventListener("error", (event: MessageEvent<string>) => {
      if (typeof event.data !== "string" || !event.data) {
        return;
      }
      try {
        const data = JSON.parse(event.data) as { message?: unknown };
        setError(
          typeof data.message === "string"
            ? data.message
            : "A background stream failed before it finished.",
        );
      } catch {
        // Not a server stream-error payload — ignore.
      }
    });
  }, []);

  useEffect(() => {
    unmountedRef.current = false;
    let cancelled = false;

    const start = async () => {
      try {
        const stored = window.sessionStorage.getItem(SESSION_STORAGE_KEY);
        const storedPath = window.sessionStorage.getItem(SESSION_PATH_STORAGE_KEY);
        // Path-aware restore (Phase 9): a session id is bound to the
        // page that created it — its tree and handlers belong to
        // that page's builder — so only restore when the id was
        // stored for the path being loaded now. An id stored by a
        // different page (same tab, same origin) is left untouched
        // server-side and simply not reused; a fresh session is
        // created for this path instead and both keys overwritten.
        const restored =
          stored && storedPath === window.location.pathname
            ? await fetchTree(stored)
            : null;
        if (cancelled) {
          return;
        }
        if (stored && restored) {
          sessionIdRef.current = stored;
          setSessionId(stored);
          setTree(restored);
          applyAppTheme(restored.theme);
        } else {
          const created = await createSession(window.location.pathname);
          if (cancelled) {
            return;
          }
          sessionIdRef.current = created.session_id;
          setSessionId(created.session_id);
          window.sessionStorage.setItem(SESSION_STORAGE_KEY, created.session_id);
          window.sessionStorage.setItem(
            SESSION_PATH_STORAGE_KEY,
            window.location.pathname,
          );
          setTree(created.tree);
          applyAppTheme(created.tree.theme);
          pushEffects(created.effects);
        }
        connect();
        const activeId = sessionIdRef.current;
        if (activeId) {
          openEventStream(activeId);
        }
      } catch (startError) {
        if (!cancelled) {
          setError(
            startError instanceof Error
              ? startError.message
              : "Could not reach the Zolvane server.",
          );
        }
      }
    };

    void start();
    return () => {
      cancelled = true;
      unmountedRef.current = true;
      window.clearTimeout(reconnectTimerRef.current);
      socketRef.current?.close();
      eventSourceRef.current?.close();
    };
  }, [connect, openEventStream]);

  const send = useCallback((message: ClientEventMessage) => {
    const socket = socketRef.current;
    if (socket && socket.readyState === WebSocket.OPEN) {
      // Queue every send (see busyQueueRef): the server replies to
      // each event exactly once, in order, so the queue is how a
      // reply is matched to its send. Loading state is narrower: a
      // click/submit marks its button busy until the server's reply
      // (tree, patch or error) for THAT send arrives.
      const busy = message.event === "click" || message.event === "submit";
      busyQueueRef.current.push({ elementId: message.element_id, busy });
      if (busy) {
        setBusyIds((current) => new Set(current).add(message.element_id));
      }
      socket.send(JSON.stringify(message));
    } else {
      setError("Not connected to the server — your last action was not sent.");
    }
  }, []);

  return (
    <main className="zv-shell">
      <ThemeToggle theme={theme} onToggle={toggleTheme} />
      <ToastRegion toasts={toasts} dismiss={dismissToast} />
      {error !== null && (
        <div className="zv-error" role="alert">
          {error}
        </div>
      )}
      {tree !== null ? (
        <TreeView
          tree={tree}
          send={send}
          busyIds={busyIds}
          sessionId={sessionId}
          onUploadError={setError}
        />
      ) : (
        <p className="zv-status">Connecting to Zolvane app…</p>
      )}
      {tree !== null && !connected && (
        <p className="zv-status">Reconnecting…</p>
      )}
    </main>
  );
}
