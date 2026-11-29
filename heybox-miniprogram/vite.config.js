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

/** Keep JSON ASCII so Heybox WebView charset (often not UTF-8) cannot mojibake CJK. */
function jsonAscii(value) {
  return JSON.stringify(value)
    .replace(/[\u007f-\uffff]/g, (ch) => `\\u${ch.charCodeAt(0).toString(16).padStart(4, "0")}`)
    .replace(/</g, "\\u003c");
}

function packloreInlineData() {
  return {
    name: "packlore-inline-data",
    transformIndexHtml(html) {
      const searchPath = path.join(dataDir, "wiki_search.json");
      if (!fs.existsSync(searchPath)) {
        return html;
      }
      const payload = jsonAscii({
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
      const tag = `<script charset="utf-8">window.__PACKLORE_DATA__=${payload};</script>`;
      return html.replace("</head>", `${tag}\n</head>`);
    },
  };
}

export default defineConfig({
  root: __dirname,
  base: "./",
  plugins: [packloreInlineData(), miniappManifest()],
  publicDir: path.join(__dirname, "public"),
  // hb-sdk debugger CSP allowlists ws://localhost; keep HMR off 127.0.0.1 to avoid Problems noise.
  server: {
    hmr: {
      host: "localhost",
    },
  },
  build: {
    outDir: path.join(__dirname, "dist"),
    emptyOutDir: true,
    rollupOptions: {
      // Explicit SPA entry so hb-sdk closeBundle always finds dist/index.html
      input: path.join(__dirname, "index.html"),
    },
  },
});
