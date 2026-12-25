/**
 * Theme handling (Phase 3).
 *
 * The active theme is the `data-theme` attribute ("light" | "dark") on
 * the document root; all component styling reads `--zv-*` tokens, so
 * flipping that one attribute re-themes the whole app. Resolution order:
 * a visitor's stored choice (localStorage `zv-theme`) wins; otherwise the
 * app's initial theme from `ui.App(theme=...)` applies, where "system"
 * follows `prefers-color-scheme`. Toggling stores the new choice.
 */

export type Theme = "light" | "dark";

export const THEME_STORAGE_KEY = "zv-theme";

export function storedTheme(): Theme | null {
  try {
    const value = window.localStorage.getItem(THEME_STORAGE_KEY);
    return value === "light" || value === "dark" ? value : null;
  } catch {
    return null;
  }
}

export function systemTheme(): Theme {
  try {
    return window.matchMedia("(prefers-color-scheme: dark)").matches
      ? "dark"
      : "light";
  } catch {
    return "light";
  }
}

/** The theme to show before the app's tree arrives. */
export function initialTheme(): Theme {
  if (typeof window === "undefined") {
    return "light";
  }
  return storedTheme() ?? systemTheme();
}

/** Resolve the server-sent app theme ("system" | "light" | "dark"). */
export function resolveAppTheme(appTheme: string | undefined): Theme {
  if (appTheme === "light" || appTheme === "dark") {
    return appTheme;
  }
  return systemTheme();
}

export function applyTheme(theme: Theme): void {
  if (typeof document !== "undefined") {
    document.documentElement.dataset.theme = theme;
  }
}

/**
 * Typed design tokens (M4): the server sends per-theme `--zv-*`
 * overrides derived from `ui.Design(...)`; applying them as inline
 * custom properties on the root re-skins every component, and
 * re-applying on theme toggle swaps the light/dark family so the
 * branding stays coherent in both. Only `--zv-` names with plain
 * values are honoured — anything else in the payload is ignored,
 * so a malformed tree cannot inject arbitrary CSS.
 */
let appliedDesignProperties: string[] = [];

export function applyDesignTokens(
  design: Partial<Record<Theme, Record<string, string>>> | undefined,
  theme: Theme,
): void {
  if (typeof document === "undefined") {
    return;
  }
  const root = document.documentElement;
  for (const property of appliedDesignProperties) {
    root.style.removeProperty(property);
  }
  appliedDesignProperties = [];
  const tokens = design?.[theme];
  if (!tokens) {
    return;
  }
  for (const [property, value] of Object.entries(tokens)) {
    if (
      !/^--zv-[a-z0-9-]+$/.test(property) ||
      typeof value !== "string" ||
      /[;{}<>]/.test(value)
    ) {
      continue;
    }
    root.style.setProperty(property, value);
    appliedDesignProperties.push(property);
  }
}

export function nextTheme(theme: Theme): Theme {
  return theme === "dark" ? "light" : "dark";
}

export function ThemeToggle({
  theme,
  onToggle,
}: {
  theme: Theme;
  onToggle: () => void;
}) {
  const target = nextTheme(theme);
  return (
    <button
      type="button"
      className="zv-theme-toggle"
      aria-label={`Switch to ${target} theme`}
      title={`Switch to ${target} theme`}
      onClick={onToggle}
    >
      {theme === "dark" ? "☀" : "☾"}
    </button>
  );
}
