import { defineConfig } from "vite";
import { miniappManifest } from "@heybox/hb-sdk/vite";

export default defineConfig({
  base: "./",
  plugins: [miniappManifest()],
  publicDir: "public",
  build: {
    outDir: "dist",
    emptyOutDir: true,
  },
});
