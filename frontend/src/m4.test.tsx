// @vitest-environment jsdom
/**
 * M4 design-token application: per-theme `--zv-*` overrides land as
 * inline custom properties on the root, swap coherently on theme
 * toggle, clear when absent, and ignore anything that is not a
 * plain `--zv-` token value.
 */
import { afterEach, describe, expect, it } from "vitest";
import { applyDesignTokens } from "./theme";

const DESIGN = {
  light: { "--zv-color-accent": "#0f766e", "--zv-radius-md": "12px" },
  dark: { "--zv-color-accent": "#529c97", "--zv-radius-md": "12px" },
};

afterEach(() => {
  applyDesignTokens(undefined, "light");
  document.documentElement.removeAttribute("style");
});

describe("applyDesignTokens", () => {
  it("applies the active theme's tokens", () => {
    applyDesignTokens(DESIGN, "light");
    expect(
      document.documentElement.style.getPropertyValue("--zv-color-accent"),
    ).toBe("#0f766e");
    expect(
      document.documentElement.style.getPropertyValue("--zv-radius-md"),
    ).toBe("12px");
  });

  it("swaps families on theme toggle without leftovers", () => {
    applyDesignTokens(DESIGN, "light");
    applyDesignTokens(DESIGN, "dark");
    expect(
      document.documentElement.style.getPropertyValue("--zv-color-accent"),
    ).toBe("#529c97");
    applyDesignTokens({ dark: { "--zv-color-accent": "#529c97" } }, "dark");
    expect(
      document.documentElement.style.getPropertyValue("--zv-radius-md"),
    ).toBe("");
  });

  it("clears everything when design is absent", () => {
    applyDesignTokens(DESIGN, "light");
    applyDesignTokens(undefined, "light");
    expect(
      document.documentElement.style.getPropertyValue("--zv-color-accent"),
    ).toBe("");
  });

  it("ignores non-token properties and unsafe values", () => {
    applyDesignTokens(
      {
        light: {
          "--zv-color-accent": "#0f766e",
          "background-image": "url(evil)",
          "--zv-x": "red; } body { display: none",
        },
      },
      "light",
    );
    expect(
      document.documentElement.style.getPropertyValue("--zv-color-accent"),
    ).toBe("#0f766e");
    expect(
      document.documentElement.style.getPropertyValue("background-image"),
    ).toBe("");
    expect(document.documentElement.style.getPropertyValue("--zv-x")).toBe("");
  });
});
