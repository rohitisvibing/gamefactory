import { fileURLToPath } from "node:url";
import { defineConfig } from "vite";

export default defineConfig({
  base: "./",
  resolve: { alias: { "@runtime": fileURLToPath(new URL("./src/runtime", import.meta.url)) } },
  build: { outDir: "dist", assetsDir: "bundle", chunkSizeWarningLimit: 2000, sourcemap: false },
  test: { environment: "node", include: ["tests/**/*.test.ts"] },
} as any);
