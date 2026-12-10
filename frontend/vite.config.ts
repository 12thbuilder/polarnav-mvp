import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";
import { viteSingleFile } from "vite-plugin-singlefile";
import { readFileSync } from "node:fs";

// Injects the captured API snapshot (scripts/make_snapshot.py) into the single-file demo build.
const injectSnapshot = () => ({
  name: "inject-snapshot",
  transformIndexHtml: (html: string) => html.replace("</head>",
    `<script>window.__POLARNAV_SNAPSHOT__=${readFileSync("snapshot/snapshot.json", "utf8").replace(/<\//g, "<\\/")}</script></head>`),
});

// mode "snapshot": one self-contained HTML file with an API snapshot embedded (clearly labelled in the UI)
export default defineConfig(({ mode }) => ({
  plugins: [react(), tailwindcss(), ...(mode === "snapshot" ? [viteSingleFile(), injectSnapshot()] : [])],
  server: { proxy: { "/api": "http://127.0.0.1:8000" } },
  build: { outDir: mode === "snapshot" ? "dist-snapshot" : "dist", chunkSizeWarningLimit: 2000 },
  test: { environment: "jsdom" },
}));
