import { defineConfig, type Plugin } from "vite";
import react from "@vitejs/plugin-react";
import { fileURLToPath } from "node:url";

// `npm run dev` serves the app on Vite's port and forwards /api to the Anora server, which must
// be running on 127.0.0.1:8750 (the server refuses any other Host header, hence changeOrigin).
// The page sends the server's launch token with every change (src/anora/server/token.py); under `npm run dev` the page is
// Vite's, so it takes the token from the running server's own page.
const anoraToken: Plugin = {
  name: "anora-token",
  apply: "serve",
  async transformIndexHtml(html) {
    try {
      const meta = /<meta name="anora-token" content="[^"]*">/.exec(await (await fetch("http://127.0.0.1:8750/")).text());
      return meta ? html.replace("<head>", `<head>\n    ${meta[0]}`) : html;
    } catch {
      return html;          // no server running: the page's changes are refused until it is
    }
  },
};

export default defineConfig({
  plugins: [react(), anoraToken],
  // Relative addresses for the scripts, styles, fonts and web/public files, so one build is served at the root of an
  // origin (`anora open`) and under the launcher's /p/<id>/ (docs/SPEC_LAUNCHER.md); src/api.ts's apiUrl does the same
  // for the API.
  base: "./",
  // Monaco's TypeScript service and its 6.96 MB worker are left out of the build (src/monacoNoTs.ts).
  resolve: {
    alias: [{ find: /^.*\/languages\/features\/typescript\/register\.js$/, replacement: fileURLToPath(new URL("./src/monacoNoTs.ts", import.meta.url)) }],
  },
  server: {
    host: "127.0.0.1",
    proxy: {
      "/api": { target: "http://127.0.0.1:8750", changeOrigin: true },
    },
  },
  build: {
    target: "es2022",
    // MapLibre and deck.gl are each close to a megabyte minified; the app is served from
    // 127.0.0.1, so one large file is acceptable. The real size is reported by the build.
    chunkSizeWarningLimit: 2500,
  },
});
