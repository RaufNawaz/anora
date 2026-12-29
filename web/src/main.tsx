import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
// MapLibre's stylesheet first, so the app's own rules (tokens.css, then app.css) win over it.
import "maplibre-gl/dist/maplibre-gl.css";
// The faces, bundled so the app needs no font service: Geist for every control and label; Source Serif 4 (optical
// sizes, with its italic for a hypothesis as stated) for titles and what is read; Geist Mono for code and hashes.
import "@fontsource-variable/geist/wght.css";
import "./fonts.css";
import "./tokens.css";
import "./app.css";
import App from "./App";
import Start from "./Start";
// The page's side of the network ledger and its policy: the basemap choice told to the server, hosts counted.
import "./ledger";

const root = document.getElementById("root");
if (!root) throw new Error("index.html has no #root element");
// `anora start` marks its page (src/anora/server/launcher.py): the start screen, with no project behind it.
const start = document.querySelector('meta[name="anora-start"]') !== null;
createRoot(root).render(
  <StrictMode>
    {start ? <Start /> : <App />}
  </StrictMode>,
);
