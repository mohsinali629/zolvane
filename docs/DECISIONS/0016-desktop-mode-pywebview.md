# 0016. Desktop mode: pywebview shell, loopback secret gate

- **Status:** Accepted (spike; real-desktop verification pending)
- **Date:** 2026-12-25

## Context

The master plan's later milestones include an optional desktop
shell: the same Python app, shown in a native window instead of a
browser tab, for local tools and offline-feeling utilities.
pywebview is the natural fit — it wraps the OS webview (WebView2 on
Windows, WKWebView on macOS, GTK/WebKit or Qt WebEngine on Linux)
so the bundled frontend renders unchanged and no Electron-sized
runtime ships. It must never become a core dependency: web
deployments should not pull a GUI toolkit, and Linux installs in
particular cannot assume system GTK/Qt libraries exist.

Two design questions mattered more than the window itself: the API
surface, and whether a loopback server needs authentication.

## Decision

**Optional extra, lazy import.** `zolvane[desktop]` adds
`pywebview>=5.0`. `zolvane.desktop` is the only module that imports
it, and only inside `run_desktop()`; importing `zolvane` and the
whole web path are untouched. A missing extra raises
`DesktopError` naming the install command, before anything starts.

**Both surfaces, one implementation.** `app.run_desktop(title=...,
width=..., height=..., path=..., debug=...)` is the API — an app
file that ends in `app.run_desktop()` is a desktop program.
`zolvane desktop app.py` is a thin CLI wrapper mirroring
`zolvane run`, so existing app files get a window with no code
change. Both are additive on the frozen v1 API.

**Loopback, ephemeral, gated.** The server binds `127.0.0.1` port 0
(OS-chosen; the socket is bound before serving, so there is no
probe-then-bind race) and runs in a thread; the window loads the
loopback URL; `webview.start()` blocking until close is the
shutdown signal, after which the server is told to exit and joined
— no orphan threads. The window-closed event also flags shutdown
as a fallback.

Loopback alone was judged **not** private enough to ship ungated.
Any local process can connect to a loopback port; on a shared
machine that includes other users, and a malicious web page can
attempt DNS rebinding against `127.0.0.1` services. An ungated
desktop app would let any of them create sessions and drive the
UI with the desktop user's authority (handlers run as that user —
that is the point of a local tool, and exactly what must not be
reachable by strangers). The alternatives considered:

- *Documented limitation, no secret* — rejected: the failure mode
  is silent and the fix is cheap.
- *Inject an `auth=` hook* — rejected: the frontend sends no custom
  header, so the hook would have nothing to check; and it would
  collide with apps that set their own hook.
- *Per-launch secret gate (chosen)* — a one-time launch token in
  the window's first URL is exchanged at a reserved path
  (`/__zolvane_desktop__/launch`) for an `HttpOnly`,
  `SameSite=Strict` cookie holding a separate per-launch secret;
  every HTTP/WebSocket request must then present that cookie
  (constant-time comparison) and a `Host` header naming exactly
  this launch's `127.0.0.1:<port>`. Everything else — other local
  processes, other users, rebound DNS names, a replayed launch
  URL — gets a generic 403 / WebSocket close before routing.
  Access logging is off so the token never lands in a log.

The gate **composes** with `App(auth=...)`: the gate decides which
client may talk to this launch at all; the hook still decides
which principal a session belongs to, unchanged. The gate cookie
name (`zolvane_desktop`) is visible to auth hooks as an ordinary
cookie and is reserved.

**Residual risk, honestly.** A process running as the same OS user
can in principle extract the cookie from the webview store or the
secret from process memory; the gate stops other users, sandboxed
apps and browsers, not same-user malware. The launch token exists
briefly in the window's initial URL (webview history is private-mode
by default in pywebview and the token is single-use, so a leaked
copy is worthless after exchange). Desktop mode is a local shell,
not a sandbox: handlers have the user's full OS authority, exactly
like any desktop program.

## Platform notes

- **Windows:** Edge WebView2 runtime (preinstalled on current
  Windows; pywebview can bootstrap it). Private mode maps to
  WebView2 InPrivate; the gate cookie lives for the window session.
- **macOS:** WKWebView, no extra install. pywebview clears website
  data in private mode; cookies set during the session work.
- **Linux:** needs system libraries pip cannot provide — GTK 3 +
  WebKit2GTK (with PyGObject) or Qt WebEngine (PyQt/PySide).
  `pip install 'zolvane[desktop]'` alone is not sufficient on a
  bare Linux box; the GUIDE says so. Ephemeral WebKit context in
  private mode still carries session cookies.
- pywebview's default private mode means `localStorage` does not
  persist across launches: the theme toggle choice and session
  restore behave as a fresh browser profile each run. Accepted for
  the spike; a `storage_path` option can come later if wanted.

## Verification and gaps

Verified here (no GUI available): pywebview 6.2.1 installed in a
scratch venv for import/API-shape checks (`create_window`,
`start(debug=...)`, `window.events.closed`); unit tests drive a
fake webview against the **real** loopback server — missing-extra
error, argument validation, loopback/ephemeral URL handed to the
window, gate refusal without cookie / with wrong cookie / wrong
Host, one-time token exchange and replay refusal, session creation
and WebSocket handshake with the cookie, composition with an
`auth=` hook, and port-closed/no-thread-left shutdown on both
normal close and window failure.

**Not verified:** an actual window on Windows, macOS or Linux —
rendering, the cookie exchange inside each real webview, window
close behaviour, HiDPI, and Linux system-library installation.
That needs real desktops (or the reviewer's machine) before
desktop mode is called supported rather than spiked. Packaging a
desktop app into an installer/executable is out of scope.
