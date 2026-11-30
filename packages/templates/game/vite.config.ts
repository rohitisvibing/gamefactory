import { fileURLToPath } from "node:url";
import { defineConfig } from "vite";

export default defineConfig({
  base: "./",
  resolve: { alias: { "@kit": fileURLToPath(new URL("./src/kit/index.ts", import.meta.url)) } },
  build: { outDir: "dist", assetsDir: "bundle", chunkSizeWarningLimit: 2500, sourcemap: false },
  test: { environment: "node", include: ["tests/**/*.test.ts"] },
} as any);
