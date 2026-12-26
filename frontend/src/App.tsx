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
 *     (protocol 3: patch replies + sequenced stream deltas — see
 *     ./patch.ts; falls back to protocol 2 against an older server).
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
 *     streaming: sequenced "stream" delta events append to
 *     stream_output nodes in order (legacy full-text frames set the
 *     text), a sequence gap/unknown key resyncs from the tree,
 *     "refresh" re-fetches the tree, and an "error" event (a
 *     generator raised mid-stream) is shown in the error banner.
 *     SSE reconnects also resync, so frames missed while the channel
 *     was down are recovered from the snapshot, never guessed.
 *  4. On WebSocket close, retry with backoff (3 attempts: ~0.5s, 1s, 2s).
 *     If reconnecting fails, fetch the session's latest tree over HTTP so
 *     the user at least sees their last known state.
 *  5. Session-id rotation (M3b): the server rotates the id on
 *     activity once it is old enough; every reply/response that can
 *     carry the current id does (WebSocket replies, tree fetch,
 *     upload response, an SSE "session" event when connecting via
 *     a grace alias). Adoption updates sessionStorage and reopens
 *     the SSE channel under the new id; the WebSocket stays open.
 *     If the session itself expires (idle/absolute), the server
 *     says so and the shell starts a fresh session transparently,
 *     with a visible notice — state resets, no reload needed.
 */

import { useCallback, useEffect, useRef, useState } from "react";
import {
  applyPatch,
  applyStreamFrame,
  createStreamSyncState,
  isStreamDesynced,
  noteStreamTerminal,
  parseStreamFrame,
  reconcileStreamTree,
  treeHasStreamOutput,
} from "./patch";
import { AnnounceRegion, type Announcement } from "./announce";
import { appPath, withBase } from "./base";
import { TreeView } from "./renderer";
import { ToastRegion, type ToastItem } from "./toasts";
import {
  applyDesignTokens,
  applyTheme,
  initialTheme,
  nextTheme,
  resolveAppTheme,
  storedTheme,
  THEME_STORAGE_KEY,
  ThemeToggle,
  type Theme,
} from "./theme";
import type {
  ClientEventMessage,
  Effect,
  ServerMessage,
  UITree,
} from "./types";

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

async function createSession(
  path: string,
  protocol = 3,
): Promise<CreatedSession> {
  const response = await fetch(withBase("/api/sessions"), {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    // Protocol 3: patch replies (protocol 2) plus sequenced stream
    // delta frames. Session creation still returns a full tree.
    body: JSON.stringify({ path, protocol }),
  });
  if (!response.ok) {
    // An older server rejects protocol 3 with 400: degrade to
    // protocol 2 (patch replies + legacy full-text stream frames,
    // which this frontend still applies) instead of failing.
    if (protocol === 3 && response.status === 400) {
      return createSession(path, 2);
    }
    throw new Error(`session creation failed (HTTP ${response.status})`);
  }
  return (await response.json()) as CreatedSession;
}

interface FetchedTree {
  tree: UITree;
  /** Current session id (M3b rotation); null from older servers. */
  sessionId: string | null;
}

async function fetchTree(sessionId: string): Promise<FetchedTree | null> {
  const response = await fetch(withBase(`/api/sessions/${sessionId}/tree`));
  if (!response.ok) {
    return null;
  }
  const payload = (await response.json()) as {
    tree: UITree;
    session_id?: unknown;
  };
  return {
    tree: payload.tree,
    sessionId:
      typeof payload.session_id === "string" && payload.session_id
        ? payload.session_id
        : null,
  };
}

export default function App() {
  const [tree, setTree] = useState<UITree | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [connected, setConnected] = useState(false);
  const [theme, setTheme] = useState<Theme>(initialTheme);
  const [toasts, setToasts] = useState<ToastItem[]>([]);
  // Latest screen-reader announcement per politeness (M1c).
  const [politeAnnouncement, setPoliteAnnouncement] =
    useState<Announcement | null>(null);
  const [assertiveAnnouncement, setAssertiveAnnouncement] =
    useState<Announcement | null>(null);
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
  const announceIdRef = useRef(0);
  // Mirror of the rendered tree for synchronous stream-frame
  // application and snapshot reconciliation (M2b step 2): SSE frames
  // and resync fetches race tree/patch replies, so decisions need
  // the current tree outside React state updaters.
  const treeRef = useRef<UITree | null>(null);
  const streamSyncRef = useRef(createStreamSyncState());
  const adoptSessionIdRef = useRef<(sessionId: string) => void>(() => {});
  const restartSessionRef = useRef<() => void>(() => {});
  const restartingRef = useRef(false);
  const resyncInFlightRef = useRef(false);
  const resyncPendingRef = useRef(false);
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
        if (effect.type === "announce") {
          announceIdRef.current += 1;
          const announcement = {
            id: announceIdRef.current,
            message: effect.message,
          };
          if (effect.politeness === "assertive") {
            setAssertiveAnnouncement(announcement);
          } else {
            setPoliteAnnouncement(announcement);
          }
          continue;
        }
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

  // Adopt a tree snapshot (creation, restore, tree/patch reply,
  // resync fetch), reconciling stream nodes against local delta
  // state so an older snapshot cannot regress streamed text.
  const commitTree = useCallback((next: UITree): UITree => {
    const reconciled = reconcileStreamTree(
      treeRef.current,
      next,
      streamSyncRef.current,
    );
    treeRef.current = reconciled;
    setTree(reconciled);
    return reconciled;
  }, []);

  // Re-fetch the authoritative tree (stream gap/unknown key,
  // terminal refresh, SSE reconnect). Coalesces concurrent calls;
  // retries a bounded number of times while the key that triggered
  // it is still desynced (a snapshot that has not caught up yet),
  // so a bogus future seq cannot fetch-storm.
  const resyncTree = useCallback(
    async (id: string, key?: string): Promise<void> => {
      if (resyncInFlightRef.current) {
        resyncPendingRef.current = true;
        return;
      }
      resyncInFlightRef.current = true;
      try {
        let attempts = 0;
        for (;;) {
          const restored = await fetchTree(id);
          if (unmountedRef.current || sessionIdRef.current !== id) {
            return;
          }
          if (restored) {
            if (restored.sessionId) {
              adoptSessionIdRef.current(restored.sessionId);
            }
            commitTree(restored.tree);
          }
          attempts += 1;
          if (
            restored &&
            key !== undefined &&
            isStreamDesynced(streamSyncRef.current, key) &&
            attempts < 3
          ) {
            continue;
          }
          if (resyncPendingRef.current) {
            resyncPendingRef.current = false;
            attempts = 0;
            continue;
          }
          return;
        }
      } finally {
        resyncInFlightRef.current = false;
        resyncPendingRef.current = false;
      }
    },
    [commitTree],
  );

  useEffect(() => {
    applyTheme(theme);
    // M4 design tokens: re-apply on theme toggle (light/dark
    // families differ) and when a tree first carries them.
    applyDesignTokens(tree?.design, theme);
  }, [theme, tree]);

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
      `${protocol}//${window.location.host}${withBase(`/ws/${sessionId}`)}`,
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
      if (message.session_id) {
        adoptSessionIdRef.current(message.session_id);
      }
      if (message.type === "tree") {
        commitTree(message.tree);
        setError(null);
        applyAppTheme(message.tree.theme);
        pushEffects(message.effects);
      } else if (message.type === "patch") {
        if (treeRef.current) {
          commitTree(applyPatch(treeRef.current, message.ops));
        }
        setError(null);
        pushEffects(message.effects);
      } else if (
        message.message === "session expired" ||
        message.message === "unknown session"
      ) {
        // The session is gone (idle/absolute expiry, M3b): start a
        // fresh one instead of leaving a dead page. The restart
        // shows a notice; state resets.
        restartSessionRef.current();
      } else {
        setError(message.message);
      }
    };
    socket.onclose = () => {
      if (socketRef.current !== socket) {
        return; // superseded socket (restart/unmount): not a drop
      }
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
          if (restored.sessionId) {
            adoptSessionIdRef.current(restored.sessionId);
          }
          commitTree(restored.tree);
        }
        setError(
          "Connection to the server was lost. Showing the last known state — reload the page to reconnect.",
        );
      });
    };
  }, [commitTree]);

  // SSE channel (Phase 4 streaming; sequenced deltas M2b step 2):
  // "stream" delta events append in sequence order, legacy full-text
  // frames set the text, a gap/unknown key resyncs from the tree,
  // "refresh" (a generator finished) re-fetches the whole tree, and
  // reconnects resync so missed frames are recovered from the
  // snapshot rather than guessed.
  const openEventStream = useCallback(
    (id: string) => {
      if (typeof EventSource === "undefined") {
        return;
      }
      eventSourceRef.current?.close();
      const source = new EventSource(withBase(`/api/sessions/${id}/events`));
      eventSourceRef.current = source;
      let opened = false;
      source.onopen = () => {
        const reconnect = opened;
        opened = true;
        // On reconnect, frames may have been missed while the
        // channel was down. On first open, a stream may already be
        // running (started before subscribing). Either way the
        // snapshot's published text/seq is the safe baseline.
        if (
          reconnect ||
          (treeRef.current !== null && treeHasStreamOutput(treeRef.current))
        ) {
          void resyncTree(id);
        }
      };
      // Connected via a rotated-away id in its grace window (M3b):
      // the server names the current id so reconnects use it.
      source.addEventListener("session", (event: MessageEvent<string>) => {
        try {
          const data = JSON.parse(event.data) as Record<string, unknown>;
          if (typeof data.session_id === "string" && data.session_id) {
            adoptSessionIdRef.current(data.session_id);
          }
        } catch {
          // Ignore malformed payloads.
        }
      });
      source.addEventListener("stream", (event: MessageEvent<string>) => {
        let data: unknown;
        try {
          data = JSON.parse(event.data) as unknown;
        } catch {
          // A malformed stream event must not break the page.
          return;
        }
        const frame = parseStreamFrame(data);
        if (!frame) {
          // Malformed frame for a recognisable key: resync rather
          // than guess; unrecognisable payloads are ignored.
          const key =
            typeof data === "object" && data !== null
              ? (data as Record<string, unknown>).key
              : undefined;
          if (typeof key === "string" && key) {
            void resyncTree(id, key);
          }
          return;
        }
        if (!treeRef.current) {
          void resyncTree(id, frame.key);
          return;
        }
        const result = applyStreamFrame(
          treeRef.current,
          frame,
          streamSyncRef.current,
        );
        if (result.tree !== treeRef.current) {
          treeRef.current = result.tree;
          setTree(result.tree);
        }
        if (result.action === "resync") {
          void resyncTree(id, frame.key);
        }
      });
      source.addEventListener("refresh", (event: MessageEvent<string>) => {
        // Terminal refresh carries {key, seq, length}: record the
        // published watermark so the resync can prove it caught up,
        // then re-fetch the authoritative tree (completion render).
        let key: string | undefined;
        try {
          const data = JSON.parse(event.data) as Record<string, unknown>;
          if (
            typeof data.key === "string" &&
            typeof data.seq === "number" &&
            Number.isInteger(data.seq)
          ) {
            key = data.key;
            noteStreamTerminal(
              treeRef.current,
              streamSyncRef.current,
              data.key,
              data.seq,
              typeof data.length === "number" ? data.length : undefined,
            );
          }
        } catch {
          // Older servers send an empty refresh payload: plain resync.
        }
        void resyncTree(id, key);
      });
      // A generator that raises mid-stream produces an SSE "error"
      // event with {"key", "message", "seq", "length"}: show it in
      // the error banner so the partial buffer is not mistaken for a
      // finished stream. (Native EventSource connection errors also
      // use the "error" event name but carry no data — those are
      // ignored here; the banner is only for server-sent failures.
      // The refresh that follows resyncs the text.)
      source.addEventListener("error", (event: MessageEvent<string>) => {
        if (typeof event.data !== "string" || !event.data) {
          return;
        }
        try {
          const data = JSON.parse(event.data) as Record<string, unknown>;
          setError(
            typeof data.message === "string"
              ? data.message
              : "A background stream failed before it finished.",
          );
          if (
            typeof data.key === "string" &&
            typeof data.seq === "number" &&
            Number.isInteger(data.seq)
          ) {
            noteStreamTerminal(
              treeRef.current,
              streamSyncRef.current,
              data.key,
              data.seq,
              typeof data.length === "number" ? data.length : undefined,
            );
          }
        } catch {
          // Not a server stream-error payload — ignore.
        }
      });
    },
    [resyncTree],
  );

  // Adopt a rotated session id (M3b): update storage/state and
  // reopen the SSE channel under the new id (the old channel would
  // keep working server-side, but its EventSource reconnect URL
  // still names the old id, which dies with the grace window).
  // The WebSocket stays open — the server tracks the current id
  // per connection. No-op when the id is unchanged.
  const adoptSessionId = useCallback(
    (nextId: string) => {
      if (!nextId || sessionIdRef.current === nextId) {
        return;
      }
      sessionIdRef.current = nextId;
      setSessionId(nextId);
      try {
        window.sessionStorage.setItem(SESSION_STORAGE_KEY, nextId);
        window.sessionStorage.setItem(
          SESSION_PATH_STORAGE_KEY,
          window.location.pathname,
        );
      } catch {
        // Storage unavailable: adoption still applies in memory.
      }
      openEventStream(nextId);
    },
    [openEventStream],
  );
  adoptSessionIdRef.current = adoptSessionId;

  // The session expired (or is unknown): start a fresh one in
  // place (M3b). State resets — the notice says so — but the user
  // is not left on a dead page needing a manual reload.
  const restartSession = useCallback(() => {
    if (restartingRef.current || unmountedRef.current) {
      return;
    }
    restartingRef.current = true;
    const oldSocket = socketRef.current;
    socketRef.current = null;
    oldSocket?.close();
    eventSourceRef.current?.close();
    eventSourceRef.current = null;
    attemptsRef.current = 0;
    busyQueueRef.current = [];
    setBusyIds(new Set());
    void (async () => {
      try {
        const created = await createSession(appPath(window.location.pathname));
        if (unmountedRef.current) {
          return;
        }
        sessionIdRef.current = created.session_id;
        setSessionId(created.session_id);
        try {
          window.sessionStorage.setItem(
            SESSION_STORAGE_KEY,
            created.session_id,
          );
          window.sessionStorage.setItem(
            SESSION_PATH_STORAGE_KEY,
            window.location.pathname,
          );
        } catch {
          // Storage unavailable: the session still works in memory.
        }
        commitTree(created.tree);
        pushEffects(created.effects);
        setError(
          "Your session expired, so a fresh session was started. " +
            "Any unsaved state from the old session is gone.",
        );
        connect();
        openEventStream(created.session_id);
      } catch (restartError) {
        if (!unmountedRef.current) {
          setError(
            restartError instanceof Error
              ? restartError.message
              : "Could not reach the Zolvane server.",
          );
        }
      } finally {
        restartingRef.current = false;
      }
    })();
  }, [commitTree, connect, openEventStream, pushEffects]);
  restartSessionRef.current = restartSession;

  useEffect(() => {
    unmountedRef.current = false;
    let cancelled = false;

    const start = async () => {
      try {
        const stored = window.sessionStorage.getItem(SESSION_STORAGE_KEY);
        const storedPath = window.sessionStorage.getItem(
          SESSION_PATH_STORAGE_KEY,
        );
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
          // The stored id may be a grace alias: adopt the current
          // id the tree response names (M3b).
          const activeId = restored.sessionId ?? stored;
          sessionIdRef.current = activeId;
          setSessionId(activeId);
          if (activeId !== stored) {
            window.sessionStorage.setItem(SESSION_STORAGE_KEY, activeId);
          }
          commitTree(restored.tree);
          applyAppTheme(restored.tree.theme);
        } else {
          const created = await createSession(
            appPath(window.location.pathname),
          );
          if (cancelled) {
            return;
          }
          sessionIdRef.current = created.session_id;
          setSessionId(created.session_id);
          window.sessionStorage.setItem(
            SESSION_STORAGE_KEY,
            created.session_id,
          );
          window.sessionStorage.setItem(
            SESSION_PATH_STORAGE_KEY,
            window.location.pathname,
          );
          commitTree(created.tree);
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
  }, [commitTree, connect, openEventStream]);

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
      <AnnounceRegion
        polite={politeAnnouncement}
        assertive={assertiveAnnouncement}
      />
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
          onSessionId={adoptSessionId}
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
