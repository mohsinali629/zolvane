/// <reference types="vitest/config" />
import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

// The built assets are bundled into the Python wheel under
// src/zolvane/static/ at framework packaging time (Phase 5 wires the copy
// step into the release build). For Phase 1 the build outputs to dist/.
export default defineConfig({
  plugins: [react()],
  build: {
    outDir: "dist",
  },
  test: {
    environment: "node",
    include: ["src/**/*.test.{ts,tsx}"],
  },
});
