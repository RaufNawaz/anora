import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
// MapLibre's stylesheet first, so the app's own rules (tokens.css, then app.css) win over it.
import "maplibre-gl/dist/maplibre-gl.css";
// The two faces, bundled so the app needs no font service. The serif with its optical-size axis
// (small text drawn sturdier, the unit's name finer), and the italics both faces set.
import "@fontsource-variable/source-serif-4/opsz.css";
import "@fontsource-variable/source-serif-4/opsz-italic.css";
import "@fontsource-variable/source-sans-3/wght.css";
import "@fontsource-variable/source-sans-3/wght-italic.css";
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
