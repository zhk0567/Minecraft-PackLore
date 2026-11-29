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

function packloreInlineData() {
  return {
    name: "packlore-inline-data",
    transformIndexHtml(html) {
      const searchPath = path.join(dataDir, "wiki_search.json");
      if (!fs.existsSync(searchPath)) {
        return html;
      }
      const payload = JSON.stringify({
        meta: fs.existsSync(path.join(dataDir, "meta.json"))
          ? readJson(path.join(dataDir, "meta.json"))
          : {},
        search: readJson(searchPath),
        entries: readJson(path.join(dataDir, "wiki_entries.json")),
        browse: readJson(path.join(dataDir, "wiki_browse.json")),
        icons: fs.existsSync(path.join(dataDir, "wiki_icons.json"))
          ? readJson(path.join(dataDir, "wiki_icons.json"))
          : {},
      });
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
