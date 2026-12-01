import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
// MapLibre's stylesheet first, so the app's own rules (tokens.css, then app.css) win over it.
import "maplibre-gl/dist/maplibre-gl.css";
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
