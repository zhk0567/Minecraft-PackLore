import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { defineConfig } from "vite";
import { miniappManifest } from "@heybox/hb-sdk/vite";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const dataDir = path.join(__dirname, "src", "data");

function readJson(file) {
  return JSON.parse(fs.readFileSync(file, "utf8"));
}

/** 把百科 JSON 内联进 HTML，避免 CSP connect-src 'none' 下的 fetch，也避免巨型 JS 模块拖垮 esbuild。 */
function packloreInlineData() {
  return {
    name: "packlore-inline-data",
    transformIndexHtml(html) {
      if (!fs.existsSync(path.join(dataDir, "catalog.json"))) {
        return html;
      }
      const catalog = readJson(path.join(dataDir, "catalog.json"));
      const items = readJson(path.join(dataDir, "items.json"));
      const kubejs = readJson(path.join(dataDir, "kubejs.json"));
      const search = readJson(path.join(dataDir, "search.json"));
      const chapters = {};
      const chapDir = path.join(dataDir, "chapters");
      for (const name of fs.readdirSync(chapDir)) {
        if (!name.endsWith(".json")) continue;
        const id = name.slice(0, -5);
        chapters[id] = readJson(path.join(chapDir, name));
      }
      const payload = JSON.stringify({ catalog, items, kubejs, search, chapters });
      const tag = `<script>window.__PACKLORE_DATA__=${payload};</script>`;
      return html.replace("</head>", `${tag}\n</head>`);
    },
  };
}

export default defineConfig({
  base: "./",
  plugins: [packloreInlineData(), miniappManifest()],
  publicDir: "public",
  build: {
    outDir: "dist",
    emptyOutDir: true,
  },
});
