/**
 * Zolvane app shell: owns the session and the WebSocket connection.
 *
 * Lifecycle:
 *  1. On load, restore the stored session id (sessionStorage) by fetching
 *     its current tree, or create a fresh session with
 *     POST /api/sessions for the current path.
 *  2. Open WebSocket /ws/{session_id}; render every {"type":"tree"}
 *     message; show {"type":"error"} messages in a visible banner.
 *  3. On WebSocket close, retry with backoff (3 attempts: ~0.5s, 1s, 2s).
 *     If reconnecting fails, fetch the session's latest tree over HTTP so
 *     the user at least sees their last known state.
 */

import { useCallback, useEffect, useRef, useState } from "react";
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
    body: JSON.stringify({ path }),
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
  const socketRef = useRef<WebSocket | null>(null);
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
      if (message.type === "tree") {
        setTree(message.tree);
        setError(null);
        applyAppTheme(message.tree.theme);
        pushEffects(message.effects);
      } else {
        setError(message.message);
      }
    };
    socket.onclose = () => {
      setConnected(false);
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

  useEffect(() => {
    unmountedRef.current = false;
    let cancelled = false;

    const start = async () => {
      try {
        const stored = window.sessionStorage.getItem(SESSION_STORAGE_KEY);
        const restored = stored ? await fetchTree(stored) : null;
        if (cancelled) {
          return;
        }
        if (stored && restored) {
          sessionIdRef.current = stored;
          setTree(restored);
          applyAppTheme(restored.theme);
        } else {
          const created = await createSession(window.location.pathname);
          if (cancelled) {
            return;
          }
          sessionIdRef.current = created.session_id;
          window.sessionStorage.setItem(SESSION_STORAGE_KEY, created.session_id);
          setTree(created.tree);
          applyAppTheme(created.tree.theme);
          pushEffects(created.effects);
        }
        connect();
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
    };
  }, [connect]);

  const send = useCallback((message: ClientEventMessage) => {
    const socket = socketRef.current;
    if (socket && socket.readyState === WebSocket.OPEN) {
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
        <TreeView tree={tree} send={send} />
      ) : (
        <p className="zv-status">Connecting to Zolvane app…</p>
      )}
      {tree !== null && !connected && (
        <p className="zv-status">Reconnecting…</p>
      )}
    </main>
  );
}
