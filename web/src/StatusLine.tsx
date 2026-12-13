// The pills over the map's lower edge: loading, load failures with Try again, and a slow or missing map.

/** The browser's WebGL renderer, from a throwaway context. */
function webglRenderer(): string {
  try {
    const gl = document.createElement("canvas").getContext("webgl2");
    if (!gl) return "";
    const ext = gl.getExtension("WEBGL_debug_renderer_info");
    const r = String(gl.getParameter(ext ? ext.UNMASKED_RENDERER_WEBGL : gl.RENDERER));
    gl.getExtension("WEBGL_lose_context")?.loseContext();
    return r;
  } catch {
    return "";
  }
}

/** Software WebGL (SwiftShader, llvmpipe, Microsoft Basic Render): every frame at the hexagons
 * takes seconds. Rauf, 1 December 2026: a notice, not a fallback layer. */
const SOFTWARE_GL = /swiftshader|llvmpipe|softpipe|basic render/i.test(webglRenderer());

/** The pills over the map: loading, what could not be loaded (with Try again), and a slow or missing map. */
export default function StatusLine(props: {
  loading: boolean;
  mapFatal: string | null;
  hexagons: boolean;
  levelError: string | null;
  onRetryLevel: () => void;
  /** The grid's error, when a hexagon is selected at another level. */
  gridError: string | null;
  onRetryGrid: () => void;
  layerError: string | null;
  onRetryLayer: () => void;
  basemapUnavailable: boolean;
}) {
  return (
    <div className="status-line">
      {props.loading && <span className="pill pill-loading">Loading</span>}
      {props.mapFatal && <span className="pill pill-error" role="alert">{props.mapFatal}</span>}
      {SOFTWARE_GL && props.hexagons && (
        <span className="pill pill-software">This browser draws the map in software, without the graphics
          card, so the hexagons will be slow. Its chrome://gpu page shows why.</span>
      )}
      {props.levelError && (
        <span className="pill pill-error">
          The map could not load this level: {props.levelError}{" "}
          <button type="button" className="btn btn-small" onClick={props.onRetryLevel}>Try again</button>
        </span>
      )}
      {props.gridError && (
        <span className="pill pill-error">
          Hexagons unavailable: {props.gridError}{" "}
          <button type="button" className="btn btn-small" onClick={props.onRetryGrid}>Try again</button>
        </span>
      )}
      {props.layerError && (
        <span className="pill pill-error">
          The data could not be drawn: {props.layerError}{" "}
          <button type="button" className="btn btn-small" onClick={props.onRetryLayer}>Try again</button>
        </span>
      )}
      {props.basemapUnavailable && (
        <span className="pill">Basemap unavailable: the frame is shown on a plain background.</span>
      )}
    </div>
  );
}
