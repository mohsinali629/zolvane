/**
 * Subpath-mount support: when the ASGI app is mounted under a
 * prefix (Starlette/FastAPI `Mount("/ui", ...)`) or served behind
 * a proxy that sets `root_path`, the server rewrites index.html
 * and injects `<meta name="zv-base" content="/ui">`. Every
 * API/WebSocket/SSE/upload URL is built under that prefix.
 * Unmounted, there is no meta tag and the base is "" — URLs are
 * exactly the root-absolute paths used before.
 */

/** Normalise a raw zv-base meta value: "" or "/prefix" (no
 * trailing slash, always leading slash). Anything that is not a
 * plain absolute path is ignored rather than trusted. */
export function resolveBase(raw: string | null | undefined): string {
  if (!raw) {
    return "";
  }
  const trimmed = raw.trim().replace(/\/+$/, "");
  if (
    !trimmed.startsWith("/") ||
    trimmed.startsWith("//") ||
    trimmed.includes("://") ||
    trimmed.includes("\\")
  ) {
    return "";
  }
  return trimmed;
}

let cachedBase: string | null = null;

/** The mount prefix for this page ("" when served at the root). */
export function basePath(): string {
  if (cachedBase === null) {
    const meta =
      typeof document === "undefined"
        ? null
        : document.querySelector('meta[name="zv-base"]');
    cachedBase = resolveBase(meta?.getAttribute("content"));
  }
  return cachedBase;
}

/** Prefix a root-absolute app path ("/api/...") with the base. */
export function withBase(path: string, base: string = basePath()): string {
  return `${base}${path}`;
}

/**
 * The app page path for session creation: the document pathname
 * with the mount prefix stripped ("/ui/admin" -> "/admin",
 * "/ui" and "/ui/" -> "/"). Unmounted, the pathname unchanged.
 */
export function appPath(pathname: string, base: string = basePath()): string {
  if (base && (pathname === base || pathname.startsWith(`${base}/`))) {
    return pathname.slice(base.length) || "/";
  }
  return pathname;
}
