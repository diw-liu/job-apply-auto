import { resolve } from "node:path";
import { defineConfig } from "vite";

export default defineConfig({
  publicDir: false,
  build: {
    outDir: "dist",
    emptyOutDir: false,
    sourcemap: true,
    lib: {
      entry: resolve(__dirname, "src/content.ts"),
      name: "JobApplyAutoContent",
      formats: ["iife"],
      fileName: () => "content.js",
    },
  },
});
