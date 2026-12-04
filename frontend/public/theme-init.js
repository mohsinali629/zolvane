/*
 * Theme boot script (Phase 6) — runs before first paint.
 *
 * index.html loads this as a classic script in <head>, so it executes
 * during parsing, before the module bundle (and therefore before
 * anything is painted). It resolves the theme exactly like
 * src/theme.tsx does — the visitor's stored choice (localStorage
 * "zv-theme") wins, otherwise the OS `prefers-color-scheme`, otherwise
 * light — and sets `data-theme` on <html> immediately. The
 * data-theme="light" attribute in index.html is only the no-JavaScript
 * fallback; without this script the app shell used to paint light
 * first and correct itself once React loaded (the theme flash).
 *
 * It is an external same-origin file rather than an inline script so
 * the Content-Security-Policy can stay `script-src 'self'` with no
 * 'unsafe-inline' and no hash bookkeeping (see ADR 0009). Keep it
 * tiny, dependency-free, and in sync with src/theme.tsx.
 */
(function () {
  var theme = null;
  try {
    theme = window.localStorage.getItem("zv-theme");
  } catch (error) {
    theme = null;
  }
  if (theme !== "light" && theme !== "dark") {
    var prefersDark =
      typeof window.matchMedia === "function" &&
      window.matchMedia("(prefers-color-scheme: dark)").matches;
    theme = prefersDark ? "dark" : "light";
  }
  document.documentElement.setAttribute("data-theme", theme);
})();
