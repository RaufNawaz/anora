import { Component, StrictMode, type ReactNode } from "react";
import { createRoot } from "react-dom/client";
// MapLibre's stylesheet first, so the app's own rules (tokens.css, then app.css) win over it.
import "maplibre-gl/dist/maplibre-gl.css";
// The two faces, bundled so the app needs no font service: Geist for everything, and the serif
// (optical sizes, with its italic for a conjecture as stated) for a figure's words.
import "@fontsource-variable/geist/wght.css";
import "./tokens.css";
import "./app.css";
import App from "./App";

/** A render error anywhere unmounts the whole tree and leaves only the page's background: say what
 * failed instead, so it can be reported, with a way back. */
class Crashed extends Component<{ children: ReactNode }, { error: Error | null }> {
  state = { error: null as Error | null };
  static getDerivedStateFromError(error: unknown) {
    return { error: error instanceof Error ? error : new Error(String(error)) };
  }
  render() {
    const e = this.state.error;
    if (!e) return this.props.children;
    return (
      <div className="fatal" role="alert">
        <h1>Something went wrong on this page</h1>
        <p>{e.message || e.name}</p>
        <p className="note">The page stopped drawing; the project on disk is as it was. If reloading does not
          help, copy the message above into a report.</p>
        <p><button type="button" className="btn" onClick={() => window.location.reload()}>Reload</button></p>
      </div>
    );
  }
}

const root = document.getElementById("root");
if (!root) throw new Error("index.html has no #root element");
createRoot(root).render(
  <StrictMode>
    <Crashed>
      <App />
    </Crashed>
  </StrictMode>,
);
