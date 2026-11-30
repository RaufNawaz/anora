// The map: MapLibre draws the basemap and the admin outlines; deck.gl draws the hexagons,
// interleaved into MapLibre's own layer stack so the cells sit under the basemap's place labels.
//
// The basemap is OpenFreeMap (Positron in the light theme, Dark in the dark theme; no key). Its
// style is fetched first with a time limit: if that fails the map runs on a plain background in
// the theme's colour, and everything else still works, because the frame comes from the local
// server and nothing else needs the network. The fetched style is edited before use (see
// `restrain`): roads, buildings, airports and the basemap's own sub-national and disputed borders
// are hidden, country names are faded, and the dark style's land and water take the theme's
// colours, so the frame is the strongest thing on the map.
//
// Layer order, bottom to top: basemap land, water and borders; the frame's fill and the deck.gl
// hexagons (both inserted before ANCHOR, which sits just under the basemap's first place-label
// layer); the basemap's place labels; the frame's outlines; the parent levels drawn as context;
// the selection; the ring that marks a selection too small to see.
import { useEffect, useImperativeHandle, useMemo, useRef, useState, type Ref } from "react";
import {
  AttributionControl,
  Map as MlMap,
  NavigationControl,
  setWorkerUrl,
  type DataDrivenPropertyValueSpecification,
  type ExpressionSpecification,
  type FilterSpecification,
  type GeoJSONSource,
  type LayerSpecification,
  type MapLayerMouseEvent,
  type StyleSpecification,
} from "maplibre-gl";
import "maplibre-gl/dist/maplibre-gl.css";
// MapLibre 6 looks for its worker next to its own module, which bundling moves; ship the worker
// file as an asset and say where it is.
import maplibreWorkerUrl from "maplibre-gl/dist/maplibre-gl-worker.mjs?url";
import { MapboxOverlay } from "@deck.gl/mapbox";
import { H3HexagonLayer } from "@deck.gl/geo-layers";
import type { PickingInfo } from "@deck.gl/core";
import { cellToBoundary, getHexagonEdgeLengthAvg, UNITS } from "h3-js";
import type { Grid, Project, UnitFeatureCollection } from "./api";
import type { LevelKey } from "./hash";
import type { Theme } from "./theme";
import { prefersReducedMotion } from "./theme";
import type { BasemapStatus, BBox, HoverInfo, Selection } from "./types";

export const BASEMAP_URLS: Record<Theme, string> = {
  light: "https://tiles.openfreemap.org/styles/positron",
  dark: "https://tiles.openfreemap.org/styles/dark",
};
// The required attribution, "OpenFreeMap © OpenMapTiles Data from OpenStreetMap", comes with the
// basemap's own tile source (its TileJSON), so the attribution control shows it without a custom
// string; verify.cjs checks the text is there, once, whenever the basemap loaded.
const BASEMAP_SOURCE = "openmaptiles";
const STYLE_TIMEOUT_MS = 8000;

const SRC_UNITS = "anora-units";
const SRC_CONTEXT = "anora-context";
const SRC_RING = "anora-ring";
/** An invisible layer placed just under the basemap's first place label (or last, when there is
 * none): the frame's fill and the hexagons are inserted before it. */
const ANCHOR = "anora-label-anchor";
const L_FILL = "anora-fill";
const L_LINE = "anora-line";
const L_CONTEXT1 = "anora-context-1";
const L_CONTEXT0 = "anora-context-0";
const L_SEL_CASING = "anora-sel-casing";
const L_SEL = "anora-sel";
const L_RING_CASING = "anora-ring-casing";
const L_RING = "anora-ring";
const EMPTY: GeoJSON.FeatureCollection = { type: "FeatureCollection", features: [] };

/** A selected unit or cell whose box is smaller than this on screen also gets a ring. */
const RING_BELOW_PX = 20;
/** Hexagon outlines: invisible while a cell is narrower than FADE_FROM px, full at FADE_TO px. */
const CELL_LINE_FADE_FROM = 6;
const CELL_LINE_FADE_TO = 14;
// The seat's values were 0.6 px at alpha 110; deck.gl draws sub-pixel lines broken into dashes,
// so the outline is 1 px at alpha 70, about the same weight, drawn solid.
const CELL_LINE_ALPHA = 70;

export interface MapHandle {
  fitBounds(b: BBox, padding: { top: number; right: number; bottom: number; left: number }): void;
  /** Put the camera where an address says (Back, Forward, a pasted link). */
  jumpTo(center: [number, number], zoom: number): void;
  /** Move the map by this many CSS pixels (to bring a clicked unit out from under its card). */
  panBy(dx: number, dy: number): void;
  focus(): void;
}

/** A parent level drawn as context over a finer level or over the hexagons. */
export interface ContextLevel {
  level: number;
  geometry: UnitFeatureCollection;
}

interface Props {
  handle: Ref<MapHandle>;
  project: Project;
  theme: Theme;
  level: LevelKey;
  geometry: UnitFeatureCollection | null;
  context: ContextLevel[];
  grid: Grid | null;
  selection: Selection;
  initialView: { center?: [number, number]; zoom?: number };
  levelName: (level: number) => string;
  cellLabel: (index: number) => string;
  onHover: (h: HoverInfo | null) => void;
  /** A click: what was clicked (null for empty map) and where, in CSS pixels in the map. */
  onSelect: (s: Selection, point: [number, number]) => void;
  onView: (center: [number, number], zoom: number) => void;
  onBasemap: (s: BasemapStatus) => void;
}

setWorkerUrl(maplibreWorkerUrl);

// --- the basemap ------------------------------------------------------------------------------

const styleCache: Partial<Record<Theme, StyleSpecification | "failed">> = {};

async function loadBasemap(theme: Theme): Promise<StyleSpecification | null> {
  const hit = styleCache[theme];
  if (hit) return hit === "failed" ? null : hit;
  const ctl = new AbortController();
  const timer = window.setTimeout(() => ctl.abort(), STYLE_TIMEOUT_MS);
  try {
    const r = await fetch(BASEMAP_URLS[theme], { signal: ctl.signal });
    if (!r.ok) throw new Error(String(r.status));
    const style = (await r.json()) as StyleSpecification;
    styleCache[theme] = style;
    return style;
  } catch {
    styleCache[theme] = "failed";
    return null;
  } finally {
    window.clearTimeout(timer);
  }
}

const HIDDEN_SOURCE_LAYERS = new Set(["transportation", "transportation_name", "aeroway", "aerodrome_label", "building"]);

function sourceLayer(l: LayerSpecification): string | undefined {
  return "source-layer" in l ? l["source-layer"] : undefined;
}

/** True when a filter selects admin_level above 2 (states, provinces, districts). */
function selectsSubNational(filter: unknown): boolean {
  if (!Array.isArray(filter)) return false;
  const [op, a, b] = filter as unknown[];
  const isAdmin = (x: unknown) => x === "admin_level" || (Array.isArray(x) && x[0] === "get" && x[1] === "admin_level");
  if (typeof op === "string" && isAdmin(a) && typeof b === "number") {
    if ((op === "==" || op === ">=") && b > 2) return true;
    if (op === ">" && b >= 2) return true;
  }
  return filter.some((x) => selectsSubNational(x));
}

/** The first symbol layer drawing the `place` source-layer (city, state and country names). */
function firstPlaceLabel(layers: LayerSpecification[]): string | undefined {
  return layers.find((l) => l.type === "symbol" && sourceLayer(l) === "place")?.id;
}

function anchorLayer(): LayerSpecification {
  return { id: ANCHOR, type: "background", layout: { visibility: "none" }, paint: {} };
}

/** A copy of the basemap style edited so it does not compete with the frame. */
function restrain(raw: StyleSpecification, theme: Theme): { style: StyleSpecification; hidden: string[] } {
  const style = structuredClone(raw);
  const hidden: string[] = [];
  for (const layer of style.layers) {
    const sl = sourceLayer(layer);
    const hide = (sl !== undefined && HIDDEN_SOURCE_LAYERS.has(sl))
      || (sl === "boundary" && selectsSubNational("filter" in layer ? layer.filter : undefined))
      || /state|disputed/.test(layer.id);
    if (hide) {
      layer.layout = { ...(layer.layout ?? {}), visibility: "none" } as typeof layer.layout;
      hidden.push(layer.id);
      continue;
    }
    if (layer.type === "symbol" && sl === "place" && /country/.test(layer.id)) {
      layer.paint = { ...(layer.paint ?? {}), "text-opacity": 0.55 };
    }
    if (theme === "dark") {
      if (layer.type === "background") {
        const land = cssVar("--map-plain");
        if (land) layer.paint = { ...(layer.paint ?? {}), "background-color": land };
      } else if (layer.type === "fill" && sl === "water") {
        const water = cssVar("--map-water");
        if (water) layer.paint = { ...(layer.paint ?? {}), "fill-color": water };
      }
    }
  }
  const at = firstPlaceLabel(style.layers);
  const i = at ? style.layers.findIndex((l) => l.id === at) : style.layers.length;
  style.layers.splice(i, 0, anchorLayer());
  return { style, hidden };
}

function plainStyle(): StyleSpecification {
  return {
    version: 8,
    sources: {},
    layers: [
      { id: "plain", type: "background", paint: { "background-color": cssVar("--map-plain") || "#eeeae0" } },
      anchorLayer(),
    ],
  };
}

// --- tokens -----------------------------------------------------------------------------------

function cssVar(name: string): string {
  return getComputedStyle(document.documentElement).getPropertyValue(name).trim();
}

function cssNum(name: string, fallback: number): number {
  const raw = cssVar(name);
  const v = Number(raw);
  return raw && Number.isFinite(v) ? v : fallback;
}

function rgb(name: string, alpha: number): [number, number, number, number] {
  const hex = cssVar(name).replace("#", "");
  const full = hex.length === 3 ? hex.split("").map((c) => c + c).join("") : hex;
  const n = parseInt(full, 16);
  if (!Number.isFinite(n) || full.length !== 6) return [128, 128, 128, alpha];
  return [(n >> 16) & 255, (n >> 8) & 255, n & 255, alpha];
}

// --- line weights -----------------------------------------------------------------------------

const HOVER: ExpressionSpecification = ["boolean", ["feature-state", "hover"], false];

/** Outline width (px) by zoom for an admin level: provinces heavier than districts, districts
 * heavier than tehsils, fine levels thinning out as the map zooms out. */
function widthStops(level: number): [number, number][] {
  if (level <= 0) return [[4, 1.6], [8, 1.6]];
  if (level === 1) return [[4, 0.7], [8, 1.4]];
  return [[4, 0.25], [6, 0.5], [8, 0.9], [10, 1.5]];
}

function lineWidth(level: number): DataDrivenPropertyValueSpecification<number> {
  return ["interpolate", ["linear"], ["zoom"],
    ...widthStops(level).flatMap(([z, w]) => [z, ["case", HOVER, w + 1, w]])] as ExpressionSpecification;
}

/** Outline opacity: half the token's peak at zoom 4, the peak from zoom 8. */
function lineOpacity(): DataDrivenPropertyValueSpecification<number> {
  const peak = cssNum("--map-line-opacity", 0.7);
  return ["interpolate", ["linear"], ["zoom"], 4, ["case", HOVER, 1, peak / 2], 8, ["case", HOVER, 1, peak]];
}

const SEL_CASING_STOPS: [number, number][] = [[4, 3], [8, 5.5]];
const SEL_LINE_STOPS: [number, number][] = [[4, 1.5], [8, 2.5]];

function zoomRamp(stops: [number, number][]): ExpressionSpecification {
  return ["interpolate", ["linear"], ["zoom"], ...stops.flat()];
}

/** The same ramp evaluated in code, for deck.gl. */
function atZoom(stops: [number, number][], z: number): number {
  const first = stops[0]!;
  const last = stops[stops.length - 1]!;
  if (z <= first[0]) return first[1];
  if (z >= last[0]) return last[1];
  for (let i = 1; i < stops.length; i++) {
    const [z1, v1] = stops[i]!;
    const [z0, v0] = stops[i - 1]!;
    if (z <= z1) return v0 + ((v1 - v0) * (z - z0)) / (z1 - z0);
  }
  return last[1];
}

/** Width of an average H3 cell (flat side to flat side) in CSS pixels at this zoom and latitude. */
function cellWidthPx(res: number, zoom: number, lat: number): number {
  const metresPerPx = (40075016.686 * Math.cos((lat * Math.PI) / 180)) / (512 * 2 ** zoom);
  return (Math.sqrt(3) * getHexagonEdgeLengthAvg(res, UNITS.m)) / metresPerPx;
}

function cellLineAlpha(px: number): number {
  const t = (px - CELL_LINE_FADE_FROM) / (CELL_LINE_FADE_TO - CELL_LINE_FADE_FROM);
  return Math.round(CELL_LINE_ALPHA * Math.min(1, Math.max(0, t)));
}

function selectedFilter(id: string | null): FilterSpecification {
  return ["==", ["get", "unit_id"], id ?? "\u0000none"];
}

/** [west, south, east, north] of a feature's outer rings. */
function featureBBox(g: GeoJSON.Polygon | GeoJSON.MultiPolygon): BBox {
  let w = Infinity, s = Infinity, e = -Infinity, n = -Infinity;
  const polys = g.type === "Polygon" ? [g.coordinates] : g.coordinates;
  for (const poly of polys) {
    for (const p of poly[0] ?? []) {
      const x = p[0]!, y = p[1]!;
      if (x < w) w = x;
      if (x > e) e = x;
      if (y < s) s = y;
      if (y > n) n = y;
    }
  }
  return [w, s, e, n];
}

function cellBBox(cell: string): BBox | null {
  try {
    const ring = cellToBoundary(cell, true);
    const lngs = ring.map((p) => p[0]!);
    const lats = ring.map((p) => p[1]!);
    return [Math.min(...lngs), Math.min(...lats), Math.max(...lngs), Math.max(...lats)];
  } catch {
    return null;
  }
}

// --- test hooks -------------------------------------------------------------------------------

/** Read by web/scripts/verify.cjs. Harmless in production: they only report. Points are CSS
 * pixels relative to the map's container. */
interface TestHooks {
  __anoraMapIdle?: () => Promise<boolean>;
  __anoraMapDebug?: {
    state(): unknown;
    inside(points: [number, number][]): boolean[];
    toLngLat(points: [number, number][]): [number, number][];
    toPoint(lngLats: [number, number][]): [number, number][];
  };
}

// --- the component ----------------------------------------------------------------------------

export default function MapView(p: Props) {
  const container = useRef<HTMLDivElement>(null);
  const mapRef = useRef<MlMap | null>(null);
  const overlayRef = useRef<MapboxOverlay | null>(null);
  const attributionRef = useRef<AttributionControl | null>(null);
  const hovered = useRef<string | number | null>(null);
  const hiddenBasemap = useRef<string[]>([]);
  /** What has actually been handed to the map, for the idle hook. */
  const drawn = useRef<{ units: unknown; context: unknown; grid: unknown }>({ units: null, context: null, grid: null });
  const ringShown = useRef(false);
  const latest = useRef(p);
  latest.current = p;
  /** Bumped after every style load, so deck.gl layers are rebuilt with the new theme's colours. */
  const [styleVersion, setStyleVersion] = useState(0);
  /** The camera, rounded: deck.gl paint that depends on zoom is recomputed when this changes. */
  const [camera, setCamera] = useState<{ zoom: number; lat: number }>({ zoom: 5, lat: 30 });

  const unitSelected = p.selection?.kind === "unit" ? p.selection.id : null;
  const cellSelected = p.selection?.kind === "cell" ? p.selection.id : null;
  const isHex = p.level === "hexagons";

  // The context levels as one source; each feature carries its level.
  const contextFc = useMemo<GeoJSON.FeatureCollection>(() => ({
    type: "FeatureCollection",
    features: p.context.flatMap((c) => c.geometry.features.map((f) => ({
      ...f, properties: { ...f.properties, anora_level: c.level },
    }))),
  }), [p.context]);
  const contextRef = useRef(contextFc);
  contextRef.current = contextFc;

  useImperativeHandle(p.handle, () => ({
    fitBounds(b, padding) {
      const map = mapRef.current;
      if (!map) return;
      const [w, s, e, n] = b;
      map.fitBounds([[w, s], [e, n]], {
        padding, maxZoom: 11, duration: prefersReducedMotion() ? 0 : 450,
      });
    },
    jumpTo(center, zoom) {
      mapRef.current?.jumpTo({ center, zoom });
    },
    panBy(dx, dy) {
      mapRef.current?.panBy([dx, dy], { duration: prefersReducedMotion() ? 0 : 300 });
    },
    focus() {
      mapRef.current?.getCanvas().focus();
    },
  }), []);

  /** Context widths: over the hexagons parents are a little heavier than over a fine level. */
  function contextPaint(map: MlMap, hex: boolean) {
    map.setPaintProperty(L_CONTEXT1, "line-width", hex ? 1.4 : 1.2);
    map.setPaintProperty(L_CONTEXT1, "line-opacity", hex ? 0.9 : 0.85);
    map.setPaintProperty(L_CONTEXT0, "line-width", 1.6);
    map.setPaintProperty(L_CONTEXT0, "line-opacity", hex ? 0.9 : 0.85);
  }

  /** Show a ring around the selection when it is under RING_BELOW_PX on screen. */
  function updateRing(map: MlMap) {
    const src = map.getSource(SRC_RING) as GeoJSONSource | undefined;
    if (!src) return;
    const cur = latest.current;
    let box: BBox | null = null;
    if (cur.selection?.kind === "unit" && cur.level !== "hexagons" && cur.geometry) {
      const id = cur.selection.id;
      const f = cur.geometry.features.find((x) => x.properties?.unit_id === id);
      if (f?.geometry) box = featureBBox(f.geometry);
    } else if (cur.selection?.kind === "cell" && cur.level === "hexagons") {
      box = cellBBox(cur.selection.id);
    }
    let show = false;
    if (box && Number.isFinite(box[0])) {
      const a = map.project([box[0], box[3]]);
      const b = map.project([box[2], box[1]]);
      show = Math.max(Math.abs(b.x - a.x), Math.abs(b.y - a.y)) < RING_BELOW_PX;
    }
    ringShown.current = show;
    src.setData(show && box ? {
      type: "FeatureCollection",
      features: [{ type: "Feature", properties: {}, geometry: { type: "Point", coordinates: [(box[0] + box[2]) / 2, (box[1] + box[3]) / 2] } }],
    } : EMPTY);
  }

  // Draw (or re-draw after a style change) the frame's own sources and layers.
  function addOverlay(map: MlMap) {
    const cur = latest.current;
    const hex = cur.level === "hexagons";
    if (!map.getSource(SRC_UNITS)) {
      map.addSource(SRC_UNITS, { type: "geojson", data: (cur.geometry ?? EMPTY) as GeoJSON.FeatureCollection, promoteId: "unit_id" });
    }
    if (!map.getSource(SRC_CONTEXT)) {
      map.addSource(SRC_CONTEXT, { type: "geojson", data: contextRef.current });
    }
    if (!map.getSource(SRC_RING)) {
      map.addSource(SRC_RING, { type: "geojson", data: EMPTY });
    }
    drawn.current.units = cur.geometry;
    drawn.current.context = contextRef.current;
    const vis = (on: boolean) => (on ? "visible" : "none") as "visible" | "none";
    const lineColor = cssVar("--map-line");
    const sel = cur.selection?.kind === "unit" ? cur.selection.id : null;
    const lv = typeof cur.level === "number" ? cur.level : 0;
    for (const id of [L_FILL, L_LINE, L_CONTEXT1, L_CONTEXT0, L_SEL_CASING, L_SEL, L_RING_CASING, L_RING]) {
      if (map.getLayer(id)) map.removeLayer(id);
    }
    // The fill goes under the basemap's place labels; everything else on top.
    map.addLayer({
      id: L_FILL, type: "fill", source: SRC_UNITS, layout: { visibility: vis(!hex) },
      paint: {
        "fill-color": cssVar("--map-fill"),
        "fill-opacity": ["case", HOVER, cssNum("--map-fill-hover-opacity", 0.2), cssNum("--map-fill-opacity", 0.07)],
      },
    }, map.getLayer(ANCHOR) ? ANCHOR : undefined);
    map.addLayer({
      id: L_LINE, type: "line", source: SRC_UNITS, layout: { visibility: vis(!hex), "line-join": "round" },
      paint: { "line-color": lineColor, "line-opacity": lineOpacity(), "line-width": lineWidth(lv) },
    });
    map.addLayer({
      id: L_CONTEXT1, type: "line", source: SRC_CONTEXT, filter: ["==", ["get", "anora_level"], 1],
      layout: { "line-join": "round" }, paint: { "line-color": lineColor },
    });
    map.addLayer({
      id: L_CONTEXT0, type: "line", source: SRC_CONTEXT, filter: ["==", ["get", "anora_level"], 0],
      layout: { "line-join": "round" }, paint: { "line-color": lineColor },
    });
    contextPaint(map, hex);
    map.addLayer({
      id: L_SEL_CASING, type: "line", source: SRC_UNITS, filter: selectedFilter(sel),
      layout: { visibility: vis(!hex), "line-join": "round" },
      paint: { "line-color": cssVar("--map-select-casing"), "line-width": zoomRamp(SEL_CASING_STOPS) },
    });
    map.addLayer({
      id: L_SEL, type: "line", source: SRC_UNITS, filter: selectedFilter(sel),
      layout: { visibility: vis(!hex), "line-join": "round" },
      paint: { "line-color": cssVar("--map-select"), "line-width": zoomRamp(SEL_LINE_STOPS) },
    });
    // MapLibre draws a circle's stroke outside its radius: the 4 px casing spans 8–12 px from the
    // centre and the 2 px ochre ring 9–11 px, centred on it.
    map.addLayer({
      id: L_RING_CASING, type: "circle", source: SRC_RING,
      paint: { "circle-radius": 8, "circle-opacity": 0, "circle-stroke-width": 4, "circle-stroke-color": cssVar("--map-select-casing") },
    });
    map.addLayer({
      id: L_RING, type: "circle", source: SRC_RING,
      paint: { "circle-radius": 9, "circle-opacity": 0, "circle-stroke-width": 2, "circle-stroke-color": cssVar("--map-select") },
    });
    hovered.current = null;
    updateRing(map);
  }

  // Create the map once.
  useEffect(() => {
    if (!container.current) return;
    const { project, initialView } = latest.current;
    const b = project.bounds;
    const map = new MlMap({
      container: container.current,
      style: plainStyle(),
      attributionControl: false,
      dragRotate: false,
      pitchWithRotate: false,
      touchPitch: false,
      ...(initialView.center && initialView.zoom !== undefined
        ? { center: initialView.center, zoom: initialView.zoom }
        : b ? { bounds: [[b[0], b[1]], [b[2], b[3]]] as [[number, number], [number, number]], fitBoundsOptions: { padding: 32 } }
          : { center: [0, 20] as [number, number], zoom: 1.5 }),
    });
    map.touchZoomRotate.disableRotation();
    map.keyboard.disableRotation();
    map.getCanvas().setAttribute("aria-label", "Map. Arrow keys pan, plus and minus zoom.");
    map.addControl(new NavigationControl({ showCompass: false }), "bottom-right");
    // deck.gl 9.4's interleaved mode reads `map.transform.height` (MapLibre 4–5 internals) to
    // scale the near and far planes MapLibre passes to custom layers; MapLibre 6 no longer has a
    // `transform` on the map, and without one every interleaved frame throws. The height it wants
    // is the map's height in CSS pixels. Remove this when @deck.gl/mapbox supports MapLibre 6.
    if ((map as unknown as { transform?: unknown }).transform === undefined) {
      Object.defineProperty(map, "transform", {
        configurable: true,
        get: () => ({ height: map.getCanvas().clientHeight }),
      });
    }
    const overlay = new MapboxOverlay({ interleaved: true, layers: [] });
    map.addControl(overlay);
    overlayRef.current = overlay;
    mapRef.current = map;

    const noteCamera = () => {
      const z = Math.round(map.getZoom() * 20) / 20;
      const lat = Math.round(map.getCenter().lat);
      setCamera((c) => (c.zoom === z && c.lat === lat ? c : { zoom: z, lat }));
    };
    noteCamera();

    let tileSeen = false;
    map.on("style.load", () => {
      addOverlay(map);
      setStyleVersion((v) => v + 1);
    });
    map.on("sourcedata", (e) => {
      if (e.sourceId === BASEMAP_SOURCE && e.tile && !tileSeen) {
        tileSeen = true;
        latest.current.onBasemap("loaded");
      }
    });
    map.on("error", (e) => {
      const sourceId = (e as unknown as { sourceId?: string }).sourceId;
      if (sourceId === BASEMAP_SOURCE && !tileSeen) latest.current.onBasemap("unavailable");
      else if (sourceId !== BASEMAP_SOURCE) console.warn("map:", e.error?.message ?? e);
    });
    map.once("load", () => {
      const c = map.getCenter();
      latest.current.onView([c.lng, c.lat], map.getZoom());
    });
    map.on("moveend", () => {
      const c = map.getCenter();
      latest.current.onView([c.lng, c.lat], map.getZoom());
      noteCamera();
      updateRing(map);
    });

    const setHover = (id: string | number | null) => {
      if (hovered.current !== null && map.getSource(SRC_UNITS)) {
        map.setFeatureState({ source: SRC_UNITS, id: hovered.current }, { hover: false });
      }
      hovered.current = id;
      if (id !== null) map.setFeatureState({ source: SRC_UNITS, id }, { hover: true });
    };
    map.on("mousemove", L_FILL, (e: MapLayerMouseEvent) => {
      const f = e.features?.[0];
      if (!f || f.id === undefined) return;
      if (hovered.current !== f.id) setHover(f.id);
      map.getCanvas().style.cursor = "pointer";
      const cur = latest.current;
      const lv = typeof cur.level === "number" ? cur.level : 0;
      cur.onHover({
        x: e.point.x, y: e.point.y,
        title: String(f.properties?.name ?? f.properties?.unit_id ?? ""),
        subtitle: cur.levelName(lv),
      });
    });
    map.on("mouseleave", L_FILL, () => {
      setHover(null);
      map.getCanvas().style.cursor = "";
      latest.current.onHover(null);
    });
    // One click handler: a unit, a hexagon, or empty map (which clears the selection). deck.gl's
    // own onClick does not fire in interleaved mode on MapLibre 6 (hover does), so the map's click
    // asks deck.gl what is under the pointer.
    map.on("click", (e) => {
      const cur = latest.current;
      const at: [number, number] = [e.point.x, e.point.y];
      if (cur.level === "hexagons") {
        if (!cur.grid) return;
        const info = overlay.pickObject({ x: e.point.x, y: e.point.y, radius: 1, layerIds: ["cells"] });
        const id = info && info.index >= 0 ? cur.grid.cells[info.index] : undefined;
        cur.onSelect(id ? { kind: "cell", id } : null, at);
        return;
      }
      const f = map.getLayer(L_FILL) ? map.queryRenderedFeatures(e.point, { layers: [L_FILL] })[0] : undefined;
      cur.onSelect(f ? { kind: "unit", id: String(f.properties?.unit_id), level: cur.level } : null, at);
    });

    // Test hooks for web/scripts/verify.cjs (see TestHooks).
    const w = window as unknown as TestHooks;
    const frameDrawn = () => {
      const cur = latest.current;
      if (drawn.current.context !== contextRef.current) return false;
      if (cur.level === "hexagons") return cur.grid !== null && drawn.current.grid === cur.grid;
      return cur.geometry !== null && drawn.current.units === cur.geometry;
    };
    w.__anoraMapIdle = () => new Promise<boolean>((resolve) => {
      const step = () => {
        const m = mapRef.current;
        if (!m) resolve(false);
        else if (frameDrawn() && m.loaded() && !m.isMoving()) resolve(true);
        else {
          m.once("idle", step);
          m.triggerRepaint();
        }
      };
      step();
    });
    w.__anoraMapDebug = {
      state() {
        const m = mapRef.current;
        if (!m) return null;
        const order = m.getLayersOrder();
        const layers = order.map((id) => {
          const l = m.getLayer(id);
          let visible = true;
          try {
            visible = m.getLayoutProperty(id, "visibility") !== "none";
          } catch { /* custom layers have no layout */ }
          return { id, type: l?.type ?? "?", visible };
        });
        const cur = latest.current;
        const c = m.getCenter();
        return {
          zoom: m.getZoom(), lat: c.lat, lng: c.lng,
          level: cur.level, layers,
          contextLevels: cur.context.map((x) => ({ level: x.level, features: x.geometry.features.length })),
          unitFeatures: cur.geometry?.features.length ?? 0,
          hiddenBasemapLayers: hiddenBasemap.current,
          cellWidthPx: cellWidthPx(cur.project.grid.h3_res, m.getZoom(), c.lat),
          ring: ringShown.current,
        };
      },
      inside(points) {
        const m = mapRef.current;
        if (!m || !m.getLayer(L_FILL)) return points.map(() => false);
        return points.map(([x, y]) => m.queryRenderedFeatures([x, y], { layers: [L_FILL] }).length > 0);
      },
      toLngLat(points) {
        const m = mapRef.current;
        return points.map(([x, y]) => {
          const ll = m ? m.unproject([x, y]) : { lng: NaN, lat: NaN };
          return [ll.lng, ll.lat];
        });
      },
      toPoint(lngLats) {
        const m = mapRef.current;
        return lngLats.map(([lng, lat]) => {
          const pt = m ? m.project([lng, lat]) : { x: NaN, y: NaN };
          return [pt.x, pt.y];
        });
      },
    };

    return () => {
      delete w.__anoraMapIdle;
      delete w.__anoraMapDebug;
      map.remove();
      mapRef.current = null;
      overlayRef.current = null;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // The basemap for the theme (or the plain background). Re-adding our layers happens on style.load.
  useEffect(() => {
    let cancelled = false;
    const map = mapRef.current;
    if (!map) return;
    p.onBasemap("loading");
    loadBasemap(p.theme).then((raw) => {
      if (cancelled || !mapRef.current) return;
      if (attributionRef.current) {
        map.removeControl(attributionRef.current);
        attributionRef.current = null;
      }
      if (raw) {
        const { style, hidden } = restrain(raw, p.theme);
        hiddenBasemap.current = hidden;
        if (import.meta.env.DEV) console.info(`basemap (${p.theme}): hid ${hidden.length} layers:`, hidden.join(", "));
        map.setStyle(style, { diff: false });
        const attribution = new AttributionControl({ compact: true });
        map.addControl(attribution, "bottom-left");
        attributionRef.current = attribution;
      } else {
        hiddenBasemap.current = [];
        map.setStyle(plainStyle(), { diff: false });
        p.onBasemap("unavailable");
      }
    });
    return () => {
      cancelled = true;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [p.theme]);

  // The level's geometry and the parent levels drawn as context.
  useEffect(() => {
    const map = mapRef.current;
    // Not isStyleLoaded(): it stays false while basemap tiles load. Before style.load has added
    // our sources there is nothing to update, and addOverlay reads the latest props itself.
    if (!map || !map.getSource(SRC_UNITS)) return;
    if (hovered.current !== null) {
      map.removeFeatureState({ source: SRC_UNITS });
      hovered.current = null;
    }
    (map.getSource(SRC_UNITS) as GeoJSONSource).setData((p.geometry ?? EMPTY) as GeoJSON.FeatureCollection);
    (map.getSource(SRC_CONTEXT) as GeoJSONSource).setData(contextFc);
    drawn.current.units = p.geometry;
    drawn.current.context = contextFc;
    const vis = (on: boolean) => (on ? "visible" : "none");
    for (const id of [L_FILL, L_LINE, L_SEL_CASING, L_SEL]) map.setLayoutProperty(id, "visibility", vis(!isHex));
    map.setPaintProperty(L_LINE, "line-width", lineWidth(typeof p.level === "number" ? p.level : 0));
    contextPaint(map, isHex);
    updateRing(map);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [p.geometry, contextFc, isHex, p.level]);

  // The selected unit's outline, and the ring when it is small.
  useEffect(() => {
    const map = mapRef.current;
    if (!map || !map.getLayer(L_SEL)) return;
    map.setFilter(L_SEL, selectedFilter(unitSelected));
    map.setFilter(L_SEL_CASING, selectedFilter(unitSelected));
    updateRing(map);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [unitSelected, cellSelected]);

  // Hexagons, inserted under the basemap's place labels.
  const indices = useMemo(() => (p.grid ? p.grid.cells.map((_, i) => i) : []), [p.grid]);
  const res = p.project.grid.h3_res;
  const lineAlpha = cellLineAlpha(cellWidthPx(res, camera.zoom, camera.lat));
  const selCasingW = Math.round(atZoom(SEL_CASING_STOPS, camera.zoom) * 10) / 10;
  const selLineW = Math.round(atZoom(SEL_LINE_STOPS, camera.zoom) * 10) / 10;
  useEffect(() => {
    const overlay = overlayRef.current;
    const map = mapRef.current;
    if (!overlay || !map) return;
    const grid = p.grid;
    // Without the anchor (before the first style has loaded) deck.gl could not place the cells.
    if (!isHex || !grid || !map.getLayer(ANCHOR)) {
      overlay.setProps({ layers: [] });
      drawn.current.grid = null;
      return;
    }
    // The cells' tint: a little stronger than a unit's fill, since there are no outlines to carry
    // the area at country zoom (light 0.12, dark 0.24).
    const op = cssNum("--map-fill-opacity", 0.07);
    const fill = rgb("--map-fill", Math.round(255 * Math.min(0.24, Math.max(op * 1.5, 0.12))));
    const line = rgb("--map-line", lineAlpha);
    const layers = [
      new H3HexagonLayer<number, { beforeId?: string }>({
        id: "cells",
        beforeId: ANCHOR,
        data: indices,
        getHexagon: (i) => grid.cells[i] ?? "",
        extruded: false,
        // Real cell outlines, not one instanced hexagon per cell: instanced hexagons overlap and
        // part along shared edges, which at 3–6 px per cell reads as a hatched moiré.
        highPrecision: true,
        filled: true,
        stroked: lineAlpha > 0,
        getFillColor: fill,
        getLineColor: line,
        lineWidthUnits: "pixels",
        getLineWidth: 1,
        pickable: true,
        autoHighlight: true,
        highlightColor: rgb("--map-fill", 150),
        updateTriggers: { getFillColor: [p.theme, styleVersion], getLineColor: [p.theme, styleVersion, lineAlpha] },
        onHover: (info: PickingInfo<number>) => {
          const cur = latest.current;
          if (info.index >= 0) {
            cur.onHover({ x: info.x, y: info.y, title: grid.cells[info.index] ?? "", subtitle: cur.cellLabel(info.index) });
          } else {
            cur.onHover(null);
          }
        },
      }),
      new H3HexagonLayer<string>({
        id: "cell-selected-casing",
        data: cellSelected ? [cellSelected] : [],
        getHexagon: (d) => d,
        extruded: false, filled: false, stroked: true,
        getLineColor: rgb("--map-select-casing", 255),
        lineWidthUnits: "pixels", getLineWidth: selCasingW,
        updateTriggers: { getLineColor: [p.theme, styleVersion], getLineWidth: selCasingW },
      }),
      new H3HexagonLayer<string>({
        id: "cell-selected",
        data: cellSelected ? [cellSelected] : [],
        getHexagon: (d) => d,
        extruded: false, filled: false, stroked: true,
        getLineColor: rgb("--map-select", 255),
        lineWidthUnits: "pixels", getLineWidth: selLineW,
        updateTriggers: { getLineColor: [p.theme, styleVersion], getLineWidth: selLineW },
      }),
    ];
    overlay.setProps({ layers, getCursor: ({ isHovering }) => (isHovering ? "pointer" : "grab") });
    drawn.current.grid = grid;
    map.triggerRepaint();
  }, [isHex, p.grid, indices, cellSelected, p.theme, styleVersion, lineAlpha, selCasingW, selLineW]);

  return <div ref={container} className="map" />;
}
