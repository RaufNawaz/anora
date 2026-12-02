import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
// MapLibre's stylesheet first, so the app's own rules (tokens.css, then app.css) win over it.
import "maplibre-gl/dist/maplibre-gl.css";
// The two faces, bundled so the app needs no font service: Geist for everything, and the serif
// (optical sizes, with its italic for a conjecture as stated) for a figure's words.
import "@fontsource-variable/geist/wght.css";
import "./tokens.css";
import "./app.css";
import App from "./App";

const root = document.getElementById("root");
if (!root) throw new Error("index.html has no #root element");
createRoot(root).render(
  <StrictMode>
    <App />
  </StrictMode>,
);
