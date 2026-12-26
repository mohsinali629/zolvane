import { describe, expect, it } from "vitest";
import { appPath, resolveBase, withBase } from "./base";

describe("resolveBase", () => {
  it("is empty when unmounted (no meta tag)", () => {
    expect(resolveBase(null)).toBe("");
    expect(resolveBase(undefined)).toBe("");
    expect(resolveBase("")).toBe("");
    expect(resolveBase("/")).toBe("");
  });

  it("keeps a mount prefix, stripping trailing slashes", () => {
    expect(resolveBase("/ui")).toBe("/ui");
    expect(resolveBase("/ui/")).toBe("/ui");
    expect(resolveBase("/apps/zolvane")).toBe("/apps/zolvane");
  });

  it("ignores values that are not plain absolute paths", () => {
    expect(resolveBase("ui")).toBe("");
    expect(resolveBase("https://evil.example/ui")).toBe("");
    expect(resolveBase("//evil.example")).toBe("");
    expect(resolveBase("/ui\\@evil.example")).toBe("");
  });
});

describe("withBase", () => {
  it("is identity at the root", () => {
    expect(withBase("/api/sessions", "")).toBe("/api/sessions");
  });

  it("prefixes API, WebSocket and upload paths under a mount", () => {
    expect(withBase("/api/sessions", "/ui")).toBe("/ui/api/sessions");
    expect(withBase("/ws/abc", "/ui")).toBe("/ui/ws/abc");
    expect(withBase("/api/sessions/abc/events", "/apps/z")).toBe(
      "/apps/z/api/sessions/abc/events",
    );
  });
});

describe("appPath", () => {
  it("is identity at the root", () => {
    expect(appPath("/", "")).toBe("/");
    expect(appPath("/admin", "")).toBe("/admin");
  });

  it("strips the mount prefix for session creation", () => {
    expect(appPath("/ui", "/ui")).toBe("/");
    expect(appPath("/ui/", "/ui")).toBe("/");
    expect(appPath("/ui/admin", "/ui")).toBe("/admin");
    expect(appPath("/apps/z/admin/users", "/apps/z")).toBe("/admin/users");
  });

  it("does not strip a merely similar prefix", () => {
    expect(appPath("/uix/admin", "/ui")).toBe("/uix/admin");
  });
});
