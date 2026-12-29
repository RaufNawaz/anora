import { defineConfig, type ProxyOptions } from "vite";
import react from "@vitejs/plugin-react";
import { fileURLToPath } from "node:url";

// `npm run dev` serves the app on Vite's port and forwards /api to the Anora server, which must
// be running on 127.0.0.1:8750 (the server refuses any other Host header, hence changeOrigin).
// A change needs the cookie the server's one-time link gives a browser (src/anora/server/token.py): open the link the
// server printed with Vite's port in place of 8750 (forwarded too, so the server sets its cookie and sends the browser on
// to Vite's page), or open it as printed; browsers keep cookies per host, not per port, so Vite's page on 127.0.0.1
// carries it either way. A change from Vite's own page is sent on with the server's Origin, which its write guard wants.
const ANORA = "http://127.0.0.1:8750";
const anora: ProxyOptions = {
  target: ANORA,
  changeOrigin: true,
  configure: (proxy) => proxy.on("proxyReq", (out, req) => {
    if (req.headers.origin === `http://${req.headers.host}`) out.setHeader("origin", ANORA);
  }),
};

export default defineConfig({
  plugins: [react()],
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
      "/api": anora,
      "^/[^?]*\\?(.*&)?once=": anora,       // the one-time link
    },
  },
  build: {
    target: "es2022",
    // MapLibre and deck.gl are each close to a megabyte minified; the app is served from
    // 127.0.0.1, so one large file is acceptable. The real size is reported by the build.
    chunkSizeWarningLimit: 2500,
  },
});
