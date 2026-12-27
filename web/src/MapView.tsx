// The map: MapLibre draws the basemap and the admin outlines; deck.gl draws the hexagons,
// interleaved into MapLibre's own layer stack so the cells sit under the basemap's place labels.
//
// The basemap (Natural Earth, bundled with Anora; or OpenFreeMap if chosen in Settings, fetched and
// edited so it does not compete with the frame; or none, the plain map) is in basemap.ts; the test
// hooks verify.cjs reads are in mapDebug.ts.
//
// Every admin level has its own GeoJSON source and layers, added once, when its data first
// arrives; a level switch only flips which level's layers are visible. Levels 0 and 1, drawn as
// context over finer levels and over the hexagons, are second line layers on those same sources.
//
// Layer order, bottom to top (the anora-* markers are invisible layers that hold the order):
//   basemap land, water and borders
//   anora-bottom, the levels' fills (and a dataset's no-data hatch), anora-fills-end, the deck.gl hexagons, ANCHOR
//   the basemap's place labels
//   anora-top, the levels' outlines, anora-lines-end
//   level 1 and level 0 as context, anora-context-end
//   the selection (casing, then line), anora-sels-end
//   the ring that marks a selection too small to see
import { useCallback, useEffect, useImperativeHandle, useMemo, useRef, useState, type Ref } from "react";
import {
  AttributionControl,
  Map as MlMap,
  NavigationControl,
  ScaleControl,
  type LngLat,
  setWorkerUrl,
  type DataDrivenPropertyValueSpecification,
  type ExpressionSpecification,
  type FilterSpecification,
  type GeoJSONSource,
  type LayerSpecification,
  type MapMouseEvent,
  type StyleSpecification,
} from "maplibre-gl";
// MapLibre 6 looks for its worker next to its own module, which bundling moves; ship the worker
// file as an asset and say where it is. (MapLibre's stylesheet is imported in main.tsx, before
// the app's own, so the app's rules win.)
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
import {
  applyBasemap, BASEMAP_SOURCE, bundledParts, chosenSource, cssVar, loadBasemap, M_BOTTOM, M_TOP, marker, MODULE_T0, plainParts,
  restrain, STYLE_WAIT_MS, styleCache, type BasemapParts, type BasemapSource,
} from "./basemap";
import { countRequest } from "./ledger";
import { useSettings, withoutUserCss } from "./settingsStore";
import { installMapDebug, installMapIdle } from "./mapDebug";

const SRC_RING = "anora-ring";
const M_FILLS_END = "anora-fills-end";
/** An invisible layer placed just under the basemap's first place label (or last, when there is
 * none): the hexagons are inserted before it, the levels' fills before M_FILLS_END under it. */
const ANCHOR = "anora-label-anchor";
const M_LINES_END = "anora-lines-end";
const M_CONTEXT_END = "anora-context-end";
const M_SELS_END = "anora-sels-end";
const L_CONTEXT1 = "anora-context-1";
const L_CONTEXT0 = "anora-context-0";
const L_RING_CASING = "anora-ring-casing";
const L_RING = "anora-ring";
const EMPTY: GeoJSON.FeatureCollection = { type: "FeatureCollection", features: [] };

const srcOf = (n: number) => `anora-level-${n}`;
const fillOf = (n: number) => `anora-fill-${n}`;
const lineOf = (n: number) => `anora-line-${n}`;
const selCasingOf = (n: number) => `anora-sel-casing-${n}`;
const selOf = (n: number) => `anora-sel-${n}`;
const noDataOf = (n: number) => `anora-nodata-${n}`;
/** The no-data hatch, drawn in the theme's --data-none (updated in place on a theme switch). */
const HATCH = "anora-hatch";
const TRANSPARENT = "rgba(0,0,0,0)";

/** A selected unit or cell whose box is smaller than this on screen also gets a ring. */
const RING_BELOW_PX = 20;
/** Hexagon outlines: invisible while a cell is narrower than FADE_FROM px, full at FADE_TO px. */
const CELL_LINE_FADE_FROM = 6;
const CELL_LINE_FADE_TO = 14;
// The seat's values were 0.6 px at alpha 110; deck.gl draws sub-pixel lines broken into dashes,
// so the outline is 1 px at alpha 70, about the same weight, drawn solid.
const CELL_LINE_ALPHA = 70;
/** A level's outlines fade out as its median unit shrinks on screen: none at UNIT_FADE_FROM px
 * across, the token's peak from UNIT_FADE_TO px (council 2, item 12). */
const UNIT_FADE_FROM = 8;
const UNIT_FADE_TO = 20;
/** A touch tap looks this far (px) around the finger, and selects only one unit at least
 * TAP_MIN_PX across; otherwise it zooms in TAP_ZOOM levels about the tap. A unit (or hexagon)
 * under the tap's centre that is already TAP_SURE_PX across is selected even when the finger
 * also touches a neighbour: near a shared edge of two large units the box nearly always holds
 * both, and zooming would never end. */
const TAP_RADIUS = 12;
const TAP_MIN_PX = 24;
const TAP_SURE_PX = 48;
const TAP_ZOOM = 2;

export interface MapHandle {
  /** Fit a box inside the padding; `keep`: refit comes back to it (until the camera is moved another way). */
  fitBounds(b: BBox, padding: { top: number; right: number; bottom: number; left: number }, keep?: boolean): void;
  /** Fit the kept box again in the map as it is now (a section opened or closed): the frame at first, or the
   * last box fitted with `keep`; false, and nothing moves, once the person, an address or another fit has
   * moved the camera since. */
  refit(padding: { top: number; right: number; bottom: number; left: number }): boolean;
  /** Put the camera where an address says (Back, Forward, a pasted link). */
  jumpTo(center: [number, number], zoom: number): void;
  /** Move the map by this many CSS pixels (to bring a clicked unit out from under its card). */
  panBy(dx: number, dy: number): void;
  /** Where a place is on the map now, in CSS pixels from the map's corner (null before the map
   * exists). */
  project(lngLat: [number, number]): [number, number] | null;
  focus(): void;
  /** The view's bounds, zoom and the credit line as shown (null before the map exists). */
  view(): { bounds: BBox; zoom: number; credit: string } | null;
  /** The map as drawn now, rendered off-screen at w x h CSS pixels and `ratio` device pixels per
   * CSS pixel, the view's bounds fitted inside; with the metres per CSS pixel at its centre. */
  render(w: number, h: number, ratio: number): Promise<{ canvas: HTMLCanvasElement; metresPerPx: number }>;
}

/** A dataset drawn on one level's fill: class i's units take --data-<steps[i]>; the units with no
 * value are hatched (a pattern, not a colour that could be read as a value). */
export interface Choropleth {
  level: number;
  steps: number[];
  units: string[][];
  noData: string[];
  /** The tokens the steps index: --data-<n> (absent), --div-<n> (the diverging palette) or
   * --biv-<n> (compare two: step = 3 x the second column's tertile + the first's + 1). */
  palette?: "data" | "div" | "div6" | "biv" | "cat";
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
  /** Every level's geometry the app has so far: each is given to the map once, when it arrives,
   * so that showing it later is only a switch. */
  allGeometry?: Record<number, UnitFeatureCollection>;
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
  /** Called when `level` (with its context levels) is on screen: its data handed to the map, its
   * layers shown, and a frame rendered with its tiles loaded. Basemap tiles are not waited for. */
  onDrawn?: (level: LevelKey) => void;
  /** The boundaries' credit, shown in the attribution control (also when the basemap is not). */
  credit?: string;
  /** The map cannot be made (no WebGL): a plain sentence for the reader. */
  onFatal?: (message: string) => void;
  /** The reader shows intent to visit the hexagons: build their layer now, before the click. */
  prebuildHexagons?: boolean;
  /** A crowded touch tap zoomed in instead of selecting. */
  onTapZoom?: () => void;
  /** A dataset to draw on its level's fill; null or absent: the plain fill. */
  choropleth?: Choropleth | null;
  /** A third line for a unit's tooltip (compare two, composite), or null. */
  hoverDetail?: (id: string, level: number) => string | null;
  /** Software WebGL (PLAN_1_0 0.3): the units as outlines, their plain tint off but for the hover; a choropleth still fills. */
  outlines?: boolean;
}

setWorkerUrl(maplibreWorkerUrl);

/** deck.gl 9.4's interleaved mode reads `map.transform.height` (MapLibre 4-5 internals) to scale
 * the near and far planes MapLibre passes to custom layers; MapLibre 6 no longer has a `transform`
 * on the map, and without one every interleaved frame throws. The height it wants is the map's
 * height in CSS pixels. Remove this when @deck.gl/mapbox supports MapLibre 6. */
function patchTransform(m: MlMap) {
  if ((m as unknown as { transform?: unknown }).transform === undefined) {
    Object.defineProperty(m, "transform", {
      configurable: true,
      get: () => ({ height: m.getCanvas().clientHeight }),
    });
  }
}

/** The style the map is built on: the basemap, the markers that hold the frame's place in the
 * order, and the ring (the levels and the hexagons are added as their data arrives). */
function composeStyle(parts: BasemapParts): StyleSpecification {
  return {
    version: 8,
    sources: { ...parts.sources, [SRC_RING]: { type: "geojson", data: EMPTY } },
    ...(parts.sprite ? { sprite: parts.sprite } : {}),
    ...(parts.glyphs ? { glyphs: parts.glyphs } : {}),
    layers: [
      ...parts.below,
      marker(M_BOTTOM), marker(M_FILLS_END), marker(ANCHOR),
      ...parts.above,
      marker(M_TOP), marker(M_LINES_END), marker(M_CONTEXT_END), marker(M_SELS_END),
      ...ringLayers(),
    ],
  };
}

// --- tokens -----------------------------------------------------------------------------------

/** The basemap `p` built again from the tokens as they read now: under withoutUserCss, the app's own colours, which a
 * PNG figure's copy of the map takes token by token (a PNG figure ignores user CSS). */
function partsAgain(p: BasemapParts): BasemapParts {
  const raw = styleCache[p.theme];
  if (p.kind === "style") return typeof raw === "object" ? restrain(raw, p.theme) : p;
  return p.kind === "bundled" ? bundledParts(p.theme) : plainParts(p.theme, p.below.some((l) => l.id === "anora-coast"));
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

/** The hexagon layers' colours from the tokens, by layer id (a PNG figure reads them under withoutUserCss). The cells'
 * tint is a little stronger than a unit's fill, since there are no outlines to carry the area at country zoom (light
 * 0.12, dark 0.24). */
function cellColours(lineAlpha: number) {
  const op = cssNum("--map-fill-opacity", 0.07);
  return {
    cells: { getFillColor: rgb("--map-fill", Math.round(255 * Math.min(0.24, Math.max(op * 1.5, 0.12)))), getLineColor: rgb("--map-line", lineAlpha), highlightColor: rgb("--map-fill", 150) },
    "cell-selected-casing": { getLineColor: rgb("--map-select-casing", 255) },
    "cell-selected": { getLineColor: rgb("--map-select", 255) },
  };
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

/** A level's data and what the map needs to know about it. */
interface LevelData {
  fc: UnitFeatureCollection;
  boxes: Map<string, BBox>;
  /** The median unit's span: the square root of its box's area, in degrees of longitude on the
   * Web Mercator plane (so that 512 * 2^zoom / 360 turns it into CSS pixels). */
  span: number;
}

function mercY(lat: number): number {
  const c = Math.max(-85, Math.min(85, lat));
  return (Math.log(Math.tan(Math.PI / 4 + (c * Math.PI) / 360)) * 180) / Math.PI;
}

function levelData(fc: UnitFeatureCollection): LevelData {
  const boxes = new Map<string, BBox>();
  const spans: number[] = [];
  for (const f of fc.features) {
    if (!f.geometry) continue;
    const b = featureBBox(f.geometry);
    if (!Number.isFinite(b[0])) continue;
    boxes.set(String(f.properties?.unit_id), b);
    spans.push(Math.sqrt(Math.max(0, b[2] - b[0]) * Math.max(0, mercY(b[3]) - mercY(b[1]))));
  }
  spans.sort((a, b) => a - b);
  return { fc, boxes, span: spans.length ? spans[Math.floor(spans.length / 2)]! : 0 };
}

/** The zoom at which a span (see LevelData) is `px` CSS pixels across. */
function zoomForPx(span: number, px: number): number {
  return Math.log2((px * 360) / (512 * span));
}

/** Outline opacity, before hover: half the token's peak at zoom 4, the peak from zoom 8 (council
 * 1), and no more than the density fade allows: 0 while the level's median unit is under
 * UNIT_FADE_FROM px, the peak from UNIT_FADE_TO px. */
function opacityStops(span: number): [number, number][] {
  const peak = cssNum("--map-line-opacity", 0.7);
  const base = (z: number) => (z <= 4 ? peak / 2 : z >= 8 ? peak : peak / 2 + ((peak / 2) * (z - 4)) / 4);
  if (!(span > 0)) return [[4, base(4)], [8, base(8)]];
  const z0 = zoomForPx(span, UNIT_FADE_FROM);
  const z1 = zoomForPx(span, UNIT_FADE_TO);
  const dens = (z: number) => peak * Math.min(1, Math.max(0, (z - z0) / (z1 - z0)));
  // The minimum of two ramps is not one ramp: sample it every half zoom, plus the corners.
  const zs = new Set<number>([4, 8, z0, z1].filter((z) => z >= 0 && z <= 22).map((z) => Math.round(z * 1000) / 1000));
  const lo = Math.max(0, Math.floor(Math.min(4, z0))), hi = Math.min(22, Math.ceil(Math.max(8, z1)));
  for (let z = lo; z <= hi; z += 0.5) zs.add(z);
  return [...zs].sort((a, b) => a - b).map((z) => [z, Math.round(Math.min(base(z), dens(z)) * 1000) / 1000]);
}

function lineOpacity(span: number): DataDrivenPropertyValueSpecification<number> {
  return ["interpolate", ["linear"], ["zoom"],
    ...opacityStops(span).flatMap(([z, v]) => [z, ["case", HOVER, 1, v]])] as ExpressionSpecification;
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

/** 20 x 20 pixels at pixel ratio 2: a one-CSS-pixel diagonal line every 10 CSS pixels, seamless
 * when tiled, on a transparent ground (closer set, the hatch outweighed the classes). */
function hatchImage(): { width: number; height: number; data: Uint8Array } {
  const size = 20;
  const [r, g, b] = rgb("--data-none", 255);
  const data = new Uint8Array(size * size * 4);
  for (let y = 0; y < size; y++) {
    for (let x = 0; x < size; x++) {
      if ((x - y + size) % size >= 2) continue;
      data.set([r, g, b, 255], (y * size + x) * 4);
    }
  }
  return { width: size, height: size, data };
}

function selectedFilter(id: string | null): FilterSpecification {
  return ["==", ["get", "unit_id"], id ?? "\u0000none"];
}

function ringLayers(): LayerSpecification[] {
  // MapLibre draws a circle's stroke outside its radius: the 4 px casing spans 8–12 px from the
  // centre and the 2 px ochre ring 9–11 px, centred on it.
  return [
    {
      id: L_RING_CASING, type: "circle", source: SRC_RING,
      paint: { "circle-radius": 8, "circle-opacity": 0, "circle-stroke-width": 4, "circle-stroke-color": cssVar("--map-select-casing") || "#1b2430" },
    },
    {
      id: L_RING, type: "circle", source: SRC_RING,
      paint: { "circle-radius": 9, "circle-opacity": 0, "circle-stroke-width": 2, "circle-stroke-color": cssVar("--map-select") || "#c8862a" },
    },
  ];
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

function whenIdle(fn: () => void): () => void {
  const w = window as unknown as {
    requestIdleCallback?: (cb: () => void, o?: { timeout: number }) => number;
    cancelIdleCallback?: (id: number) => void;
  };
  if (w.requestIdleCallback && w.cancelIdleCallback) {
    const id = w.requestIdleCallback(fn, { timeout: 2000 });
    return () => w.cancelIdleCallback!(id);
  }
  const id = window.setTimeout(fn, 300);
  return () => window.clearTimeout(id);
}

// --- the component ----------------------------------------------------------------------------

/** The MapLibre map with a deck.gl overlay: basemap, levels, hexagons, choropleth and selection, set by props and the `handle` ref. */
export default function MapView(p: Props) {
  const container = useRef<HTMLDivElement>(null);
  const mapRef = useRef<MlMap | null>(null);
  const overlayRef = useRef<MapboxOverlay | null>(null);
  const attributionRef = useRef<AttributionControl | null>(null);
  /** The credit and basemap line the attribution control was made with (it cannot be changed on a made control). */
  const attributionCredit = useRef<string | undefined>(undefined);
  const scaleRef = useRef<ScaleControl | null>(null);
  const styleReady = useRef(false);
  /** The basemap as now applied to the map. */
  const applied = useRef<BasemapParts | null>(null);
  const basemapGen = useRef(0);   // bumped per basemap request: a style arriving after a newer request is dropped
  const tileSeen = useRef(false);   // a tile of the applied basemap's own sources has loaded
  /** The bundled files could not be read: the plain map stands in for them. */
  const bundledFailed = useRef(false);
  /** The choice in Settings at the last syncBasemap: choosing OpenFreeMap again asks for it again. */
  const lastChoice = useRef<BasemapSource | null>(null);
  const hovered = useRef<{ source: string; id: string | number } | null>(null);
  const levels = useRef(new Map<number, LevelData>());
  /** The level whose layers are shown (null: none, e.g. at the hexagons). */
  const shownLevel = useRef<number | null>(null);
  /** The grid the cells layer was built from, and whether it is shown. */
  const cellsFor = useRef<Grid | null>(null);
  const cellsShown = useRef(false);
  /** Bumped on every change to what the frame shows; `rendered` is its value at the last frame. */
  const changeSeq = useRef(0);
  const rendered = useRef(-1);
  const reportedSeq = useRef(-1);
  const lastPointer = useRef<string>("mouse");
  const ringShown = useRef(false);
  /** Cancels the idle-time hand-over of prefetched levels (see syncFrame). */
  const cancelLater = useRef<(() => void) | null>(null);
  /** MapLibre frames rendered, for the test hook. */
  const renders = useRef(0);
  /** The hexagons' hover events, for the test hook (mapDebug.ts): a check waits for the event, not for time. */
  const hexHovers = useRef<{ count: number; x: number; y: number; title: string | null }>({ count: 0, x: -1, y: -1, title: null });
  /** The box refit comes back to (the frame, or the last fit kept), until the camera is moved another way. */
  const kept = useRef<BBox | null>(null);
  /** The choropleth's share of its opacity (0 to 1): a column just drawn fades in. */
  const dataFade = useRef(1);
  const fadeFrame = useRef(0);
  const latest = useRef(p);
  latest.current = p;
  /** The basemap chosen in Settings (read through chosenSource; this re-renders on a change). */
  const basemapChoice = useSettings().basemapSource;
  /** Bumped after every basemap change, so deck.gl layers are rebuilt with the theme's colours. */
  const [styleVersion, setStyleVersion] = useState(0);
  /** The camera, rounded: deck.gl paint that depends on zoom is recomputed when this changes. */
  const [camera, setCamera] = useState<{ zoom: number; lat: number }>({ zoom: 5, lat: 30 });

  const unitSelected = p.selection?.kind === "unit" ? p.selection.id : null;
  const unitSelectedLevel = p.selection?.kind === "unit" ? p.selection.level : null;
  const cellSelected = p.selection?.kind === "cell" ? p.selection.id : null;
  const isHex = p.level === "hexagons";

  useImperativeHandle(p.handle, () => ({
    fitBounds(b, padding, keep = false) {
      const map = mapRef.current;
      if (!map) return;
      const [w, s, e, n] = b;
      kept.current = keep ? b : null;
      // The container may have just changed size (a section opened): measured now, not at the next frame.
      map.resize();
      map.fitBounds([[w, s], [e, n]], {
        padding, maxZoom: 11, duration: prefersReducedMotion() ? 0 : 450,
      });
    },
    refit(padding) {
      const map = mapRef.current;
      const b = kept.current;
      if (!map || !b) return false;
      map.resize();
      map.fitBounds([[b[0], b[1]], [b[2], b[3]]], { padding, maxZoom: 11, duration: prefersReducedMotion() ? 0 : 450 });
      return true;
    },
    jumpTo(center, zoom) {
      kept.current = null;
      mapRef.current?.jumpTo({ center, zoom });
    },
    panBy(dx, dy) {
      kept.current = null;
      mapRef.current?.panBy([dx, dy], { duration: prefersReducedMotion() ? 0 : 300 });
    },
    project(lngLat) {
      const pt = mapRef.current?.project(lngLat);
      return pt ? [pt.x, pt.y] : null;
    },
    focus() {
      mapRef.current?.getCanvas().focus();
    },
    view() {
      const map = mapRef.current;
      if (!map) return null;
      const b = map.getBounds();
      const credit = container.current?.querySelector(".maplibregl-ctrl-attrib-inner")?.textContent?.replace(/\s+/g, " ").trim() ?? "";
      return { bounds: [b.getWest(), b.getSouth(), b.getEast(), b.getNorth()], zoom: map.getZoom(), credit };
    },
    async render(w, h, ratio) {
      const map = mapRef.current;
      if (!map || !styleReady.current) throw new Error("the map is not ready");
      const b = map.getBounds();
      const box = document.createElement("div");
      box.setAttribute("aria-hidden", "true");
      Object.assign(box.style, { position: "fixed", left: "-100000px", top: "0", width: `${w}px`, height: `${h}px`, pointerEvents: "none" });
      document.body.append(box);
      // A second map on a copy of the style, so the one on screen never moves or blinks; only
      // this copy keeps its drawing buffer, so its frame can be read once it is drawn. A PNG figure ignores user CSS:
      // the copy's colours, the hatch's and the hexagons' are read again, token by token, with the person's CSS and
      // accent set aside (withoutUserCss).
      const [hatch, cells] = withoutUserCss(() => [hatchImage(), cellColours(alphaKept.current)] as const);
      const m = new MlMap({
        container: box, style: map.getStyle(), interactive: false, attributionControl: false, fadeDuration: 0, transformRequest: countRequest,
        pixelRatio: ratio, canvasContextAttributes: { preserveDrawingBuffer: true, antialias: true },
        bounds: [[b.getWest(), b.getSouth()], [b.getEast(), b.getNorth()]], fitBoundsOptions: { padding: 0 },
      });
      const once = (ev: "style.load" | "idle") => new Promise<void>((resolve) => {
        const t = window.setTimeout(resolve, 30000);
        m.once(ev, () => { window.clearTimeout(t); resolve(); });
      });
      try {
        m.on("styleimagemissing", (e) => {
          if (e.id === HATCH && !m.hasImage(HATCH)) m.addImage(HATCH, hatch, { pixelRatio: 2 });
        });
        patchTransform(m);
        // The hexagons: deck.gl's layers cloned onto the copy (custom layers are not in a style).
        if (deckLayers.current.length) {
          m.addControl(new MapboxOverlay({ interleaved: true, layers: deckLayers.current.map((l) => l.clone((cells as Record<string, object>)[l.id] ?? {})) }));
        }
        await once("style.load");
        withoutUserCss(() => {
          if (applied.current) applyBasemap(m, applied.current, partsAgain(applied.current));
          paintFrame(m);
        });
        await once("idle");
        await new Promise<void>((resolve) => { m.once("render", () => resolve()); m.triggerRepaint(); });
        const out = document.createElement("canvas");
        const src = m.getCanvas();
        out.width = src.width;
        out.height = src.height;
        out.getContext("2d")!.drawImage(src, 0, 0);
        const lat = m.getCenter().lat;
        return { canvas: out, metresPerPx: (40075016.686 * Math.cos((lat * Math.PI) / 180)) / (512 * 2 ** m.getZoom()) };
      } finally {
        m.remove();
        box.remove();
      }
    },
  }), []);

  // --- the frame's layers ---------------------------------------------------------------------

  const setVisible = (map: MlMap, id: string, on: boolean): boolean => {
    if (!map.getLayer(id)) return false;
    const want = on ? "visible" : "none";
    if ((map.getLayoutProperty(id, "visibility") ?? "visible") === want) return false;
    map.setLayoutProperty(id, "visibility", want);
    return true;
  };

  /** Context widths: over the hexagons parents are a little heavier than over a fine level. */
  function contextPaint(map: MlMap, hex: boolean) {
    if (map.getLayer(L_CONTEXT1)) {
      map.setPaintProperty(L_CONTEXT1, "line-width", hex ? 1.4 : 1.2);
      map.setPaintProperty(L_CONTEXT1, "line-opacity", hex ? 0.9 : 0.85);
    }
    if (map.getLayer(L_CONTEXT0)) {
      map.setPaintProperty(L_CONTEXT0, "line-width", 1.6);
      map.setPaintProperty(L_CONTEXT0, "line-opacity", hex ? 0.9 : 0.85);
    }
  }

  /** The theme's colours on every layer of the frame. */
  function paintFrame(map: MlMap) {
    const line = cssVar("--map-line");
    for (const [n, d] of levels.current) {
      if (!map.getLayer(fillOf(n))) continue;
      paintFill(map, n);
      map.setPaintProperty(lineOf(n), "line-color", line);
      map.setPaintProperty(lineOf(n), "line-opacity", lineOpacity(d.span));
      map.setPaintProperty(selCasingOf(n), "line-color", cssVar("--map-select-casing"));
      map.setPaintProperty(selOf(n), "line-color", cssVar("--map-select"));
    }
    for (const id of [L_CONTEXT1, L_CONTEXT0]) if (map.getLayer(id)) map.setPaintProperty(id, "line-color", line);
    map.setPaintProperty(L_RING_CASING, "circle-stroke-color", cssVar("--map-select-casing"));
    map.setPaintProperty(L_RING, "circle-stroke-color", cssVar("--map-select"));
    if (map.hasImage(HATCH)) map.updateImage(HATCH, hatchImage());
  }

  /** A level's fill: the dataset's classes when the choropleth is on this level, else the plain
   * tint. Units outside every class are left transparent (the hatch layer marks them). */
  function paintFill(map: MlMap, n: number) {
    const ch = latest.current.choropleth;
    if (ch && ch.level === n) {
      const expr: unknown[] = ["match", ["get", "unit_id"]];
      ch.units.forEach((ids, i) => {
        if (ids.length) expr.push(ids, cssVar(`--${ch.palette ?? "data"}-${ch.steps[i]}`));
      });
      expr.push(TRANSPARENT);
      map.setPaintProperty(fillOf(n), "fill-color", (expr.length > 3 ? expr : TRANSPARENT) as ExpressionSpecification);
      map.setPaintProperty(fillOf(n), "fill-opacity", ["case", HOVER, 1, cssNum("--data-opacity", 0.88) * dataFade.current]);
      return;
    }
    map.setPaintProperty(fillOf(n), "fill-color", cssVar("--map-fill"));
    map.setPaintProperty(fillOf(n), "fill-opacity", plainOpacity());
  }

  /** The plain fill's opacity: the hover's, else the tint's, or none when the units are drawn as outlines. */
  function plainOpacity(): ExpressionSpecification {
    return ["case", HOVER, cssNum("--map-fill-hover-opacity", 0.2), latest.current.outlines ? 0 : cssNum("--map-fill-opacity", 0.07)];
  }

  /** The choropleth on its level's fill, every other level plain, and the hatch over the units
   * with no value, shown only while that level is. */
  function syncChoropleth(map: MlMap) {
    if (!styleReady.current) return;
    const ch = latest.current.choropleth;
    let changed = false;
    for (const n of levels.current.keys()) {
      if (!map.getLayer(fillOf(n))) continue;
      paintFill(map, n);
      const on = !!ch && ch.level === n;
      if (on && !map.getLayer(noDataOf(n))) {
        if (!map.hasImage(HATCH)) map.addImage(HATCH, hatchImage(), { pixelRatio: 2 });
        map.addLayer({
          id: noDataOf(n), type: "fill", source: srcOf(n), layout: { visibility: "none" },
          paint: { "fill-pattern": HATCH },
        }, M_FILLS_END);
      }
      if (!map.getLayer(noDataOf(n))) continue;
      map.setFilter(noDataOf(n), ["in", ["get", "unit_id"], ["literal", on ? ch!.noData : []]]);
      changed = setVisible(map, noDataOf(n), on && shownLevel.current === n) || changed;
    }
    if (changed) changeSeq.current++;
    map.triggerRepaint();
  }

  /** Give the map a level's data: the first time, its source and (hidden) layers; later, only if
   * the data itself changed. */
  function ensureLevel(map: MlMap, n: number, fc: UnitFeatureCollection) {
    const had = levels.current.get(n);
    if (had && had.fc === fc && map.getSource(srcOf(n))) return;
    const d = levelData(fc);
    levels.current.set(n, d);
    changeSeq.current++;
    const src = map.getSource(srcOf(n)) as GeoJSONSource | undefined;
    if (src) {
      if (hovered.current?.source === srcOf(n)) hovered.current = null;
      src.setData(fc as GeoJSON.FeatureCollection);
      map.setPaintProperty(lineOf(n), "line-opacity", lineOpacity(d.span));
      return;
    }
    map.addSource(srcOf(n), { type: "geojson", data: fc as GeoJSON.FeatureCollection, promoteId: "unit_id" });
    const hidden = { visibility: "none" as const, "line-join": "round" as const };
    const sel = latest.current.selection;
    const selId = sel?.kind === "unit" && sel.level === n ? sel.id : null;
    map.addLayer({
      id: fillOf(n), type: "fill", source: srcOf(n), layout: { visibility: "none" },
      paint: {
        "fill-color": cssVar("--map-fill"),
        "fill-opacity": plainOpacity(),
      },
    }, M_FILLS_END);
    map.addLayer({
      id: lineOf(n), type: "line", source: srcOf(n), layout: hidden,
      paint: { "line-color": cssVar("--map-line"), "line-opacity": lineOpacity(d.span), "line-width": lineWidth(n) },
    }, M_LINES_END);
    map.addLayer({
      id: selCasingOf(n), type: "line", source: srcOf(n), filter: selectedFilter(selId), layout: hidden,
      paint: { "line-color": cssVar("--map-select-casing"), "line-width": zoomRamp(SEL_CASING_STOPS) },
    }, M_SELS_END);
    map.addLayer({
      id: selOf(n), type: "line", source: srcOf(n), filter: selectedFilter(selId), layout: hidden,
      paint: { "line-color": cssVar("--map-select"), "line-width": zoomRamp(SEL_LINE_STOPS) },
    }, M_SELS_END);
    // Levels 1 and 0 as context: the same sources, drawn again as lines above every level.
    if (n === 1) {
      map.addLayer({
        id: L_CONTEXT1, type: "line", source: srcOf(1), layout: hidden, paint: { "line-color": cssVar("--map-line") },
      }, map.getLayer(L_CONTEXT0) ? L_CONTEXT0 : M_CONTEXT_END);
    } else if (n === 0) {
      map.addLayer({
        id: L_CONTEXT0, type: "line", source: srcOf(0), layout: hidden, paint: { "line-color": cssVar("--map-line") },
      }, M_CONTEXT_END);
    }
    contextPaint(map, latest.current.level === "hexagons");
  }

  /** Hand the map every level it has not had, then show the current level and its context. */
  function syncFrame(map: MlMap) {
    if (!styleReady.current) return;
    const cur = latest.current;
    const hex = cur.level === "hexagons";
    // What is drawn now goes to the map at once; other levels the app has (prefetched) go in one
    // batch in idle time, and not while the hexagons are shown: each source added costs MapLibre
    // a frame or two, and at the hexagons every frame redraws every cell (about 0.7 s a frame on
    // software WebGL), so a prefetch arriving there would keep the map drawing for seconds.
    const now = new Map<number, UnitFeatureCollection>();
    for (const c of cur.context) now.set(c.level, c.geometry);
    if (typeof cur.level === "number" && cur.geometry) now.set(cur.level, cur.geometry);
    for (const [n, fc] of now) ensureLevel(map, n, fc);
    const later = Object.entries(cur.allGeometry ?? {})
      .map(([k, fc]) => [Number(k), fc] as const)
      .filter(([n, fc]) => !now.has(n) && levels.current.get(n)?.fc !== fc);
    cancelLater.current?.();
    cancelLater.current = null;
    if (later.length && !hex) {
      cancelLater.current = whenIdle(() => {
        cancelLater.current = null;
        if (mapRef.current !== map || latest.current.level === "hexagons") return;
        for (const [n, fc] of later) if (latest.current.allGeometry?.[n] === fc) ensureLevel(map, n, fc);
        map.triggerRepaint();
      });
    }

    const show = typeof cur.level === "number" && cur.geometry ? cur.level : null;
    let changed = false;
    for (const n of levels.current.keys()) {
      const on = n === show;
      for (const id of [fillOf(n), lineOf(n), selCasingOf(n), selOf(n)]) changed = setVisible(map, id, on) || changed;
    }
    const ctx = new Set(cur.context.map((c) => c.level));
    changed = setVisible(map, L_CONTEXT1, ctx.has(1)) || changed;
    changed = setVisible(map, L_CONTEXT0, ctx.has(0)) || changed;
    if (shownLevel.current !== show) {
      if (hovered.current) {
        if (map.getSource(hovered.current.source)) map.removeFeatureState({ source: hovered.current.source });
        hovered.current = null;
        map.getCanvas().style.cursor = "";
      }
      shownLevel.current = show;
      changed = true;
    }
    if (changed) {
      contextPaint(map, hex);
      changeSeq.current++;
      map.triggerRepaint();
    }
    // A level's fill is made plain when first added: the choropleth goes on as its level arrives.
    if (changed || [...now.keys()].includes(cur.choropleth?.level ?? -1)) syncChoropleth(map);
    updateRing(map);
  }

  /** The selected unit's outline on its level's layers. */
  function syncSelection(map: MlMap) {
    const sel = latest.current.selection;
    for (const n of levels.current.keys()) {
      const id = sel?.kind === "unit" && sel.level === n ? sel.id : null;
      if (!map.getLayer(selOf(n))) continue;
      map.setFilter(selOf(n), selectedFilter(id));
      map.setFilter(selCasingOf(n), selectedFilter(id));
    }
    updateRing(map);
  }

  /** Show a ring around the selection when it is under RING_BELOW_PX on screen. */
  function updateRing(map: MlMap) {
    // No style while the WebGL context is lost.
    if (!styleReady.current) return;
    const src = map.getSource(SRC_RING) as GeoJSONSource | undefined;
    if (!src) return;
    const cur = latest.current;
    let box: BBox | null = null;
    if (cur.selection?.kind === "unit" && cur.level !== "hexagons") {
      box = levels.current.get(cur.selection.level)?.boxes.get(cur.selection.id) ?? null;
    } else if (cur.selection?.kind === "cell" && cur.level === "hexagons") {
      box = cellBBox(cur.selection.id);
    }
    let show = false;
    if (box && Number.isFinite(box[0])) {
      const a = map.project([box[0], box[3]]);
      const b = map.project([box[2], box[1]]);
      show = Math.max(Math.abs(b.x - a.x), Math.abs(b.y - a.y)) < RING_BELOW_PX;
    }
    if (show === ringShown.current && !show) return;
    ringShown.current = show;
    src.setData(show && box ? {
      type: "FeatureCollection",
      features: [{ type: "Feature", properties: {}, geometry: { type: "Point", coordinates: [(box[0] + box[2]) / 2, (box[1] + box[3]) / 2] } }],
    } : EMPTY);
  }

  /** The frame as the props describe it is on screen: data given, layers shown, a frame rendered
   * since, and the sources it draws from have their tiles. */
  const frameDrawn = useCallback((): boolean => {
    const map = mapRef.current;
    const cur = latest.current;
    if (!map || !styleReady.current || rendered.current < changeSeq.current) return false;
    if (cur.level === "hexagons") {
      if (!cur.grid || cellsFor.current !== cur.grid || !cellsShown.current) return false;
    } else {
      const d = levels.current.get(cur.level);
      if (!cur.geometry || !d || d.fc !== cur.geometry || shownLevel.current !== cur.level) return false;
      if (!map.isSourceLoaded(srcOf(cur.level))) return false;
    }
    for (const c of cur.context) {
      const d = levels.current.get(c.level);
      if (!d || d.fc !== c.geometry || !map.isSourceLoaded(srcOf(c.level))) return false;
    }
    return true;
  }, []);

  // --- the basemap ----------------------------------------------------------------------------

  /** The basemap's line in the map's footer when its credit does not say it: "Basemap: none" on the
   * plain map, and the fallback when OpenFreeMap was chosen but could not be fetched. */
  function basemapLine(): string | undefined {
    const parts = applied.current;
    if (parts?.kind === "plain") return "Basemap: none";
    if (parts?.kind === "bundled" && chosenSource() === "openfreemap" && styleCache[parts.theme] === "failed") {
      return "Basemap: Natural Earth (OpenFreeMap could not be reached)";
    }
    return undefined;
  }

  /** One attribution control while there is something to credit: the basemap, or the boundaries
   * (so a screenshot carries their credit even offline). It is the map's footer, so the basemap's
   * line goes in it too (no pill). Bottom corners stack the newest control on top, so the scale bar
   * is put back above it. */
  function syncAttribution(map: MlMap) {
    const lines = [basemapLine(), latest.current.credit || undefined].filter((t): t is string => !!t);
    const credit = lines.length ? lines.join("\n") : undefined;
    const want = !!applied.current || !!credit;
    if (attributionRef.current && (!want || attributionCredit.current !== credit)) {
      map.removeControl(attributionRef.current);
      attributionRef.current = null;
    }
    if (!want || attributionRef.current) return;
    attributionRef.current = new AttributionControl({ compact: true, customAttribution: lines });
    attributionCredit.current = credit;
    map.addControl(attributionRef.current, "bottom-left");
    if (scaleRef.current) {
      map.removeControl(scaleRef.current);
      map.addControl(scaleRef.current, "bottom-left");
    }
  }

  /** The status of a basemap whose own tiles have loaded: the bundled one is the fallback while
   * OpenFreeMap, chosen, is still on its way ("loading") or could not be fetched; the plain map is
   * "unavailable" unless "None" was chosen. */
  function shownStatus(parts: BasemapParts): BasemapStatus {
    const choice = chosenSource();
    if (parts.kind === "plain") return choice === "none" ? "loaded" : "unavailable";
    if (parts.kind === "style" || choice === "bundled") return "loaded";
    return styleCache[latest.current.theme] === "failed" ? "fallback" : "loading";
  }

  /** Say the basemap's status, and put its line in the footer. */
  function report(map: MlMap, status: BasemapStatus) {
    syncAttribution(map);
    latest.current.onBasemap(status);
  }

  /** The basemap drawn without OpenFreeMap: the bundled one, or the plain map if its files are missing. */
  function localParts(theme: Theme): BasemapParts {
    return bundledFailed.current ? plainParts(theme, false) : bundledParts(theme);
  }

  /** Put `to` in place of `from` on the map (the frame is not touched), and say so. */
  function swapBasemap(map: MlMap, from: BasemapParts, to: BasemapParts) {
    const hadTiles = from.kind === to.kind && tileSeen.current;
    if (from.kind !== to.kind) tileSeen.current = false;
    applyBasemap(map, from, to);
    applied.current = to;
    paintFrame(map);
    setStyleVersion((v) => v + 1);
    if (import.meta.env.DEV) console.info(`basemap (${to.theme}, ${to.kind}): hid ${to.hidden.length} layers:`, to.hidden.join(", "));
    report(map, hadTiles ? shownStatus(to) : "loading");
  }

  /** Bring the basemap in line with the theme and the choice in Settings: the bundled one (or the
   * plain map) at once; OpenFreeMap now if its style is here, else when it arrives (the bundled one
   * meanwhile). */
  function syncBasemap(map: MlMap, retry = true) {
    const cur = latest.current;
    const theme = cur.theme;
    const gen = ++basemapGen.current;
    const from = applied.current;
    if (!from || !styleReady.current) return;
    const choice = chosenSource();
    const choiceChanged = lastChoice.current !== choice;
    lastChoice.current = choice;
    if (choice !== "openfreemap") {
      const to = choice === "none" ? plainParts(theme, !bundledFailed.current) : localParts(theme);
      if (from.kind !== to.kind || from.theme !== theme) swapBasemap(map, from, to);
      else report(map, tileSeen.current ? shownStatus(from) : "loading");
      return;
    }
    const later = () => loadBasemap(theme).then(() => {
      if (gen === basemapGen.current && mapRef.current === map) syncBasemap(map, false);
    });
    // Switching to a theme whose style failed before, or choosing OpenFreeMap again, asks for it
    // again, through the late-arrival path below (whose own call back does not, so a second failure
    // ends on the bundled basemap).
    if (retry && (from.theme !== theme || choiceChanged) && styleCache[theme] === "failed") delete styleCache[theme];
    const cached = styleCache[theme];
    if (from.kind === "plain" && !bundledFailed.current && (cached === undefined || cached === "failed")) {
      // From the plain map ("None" was chosen) to OpenFreeMap: the local basemap while it comes.
      swapBasemap(map, from, localParts(theme));
      if (cached === undefined) later();
      return;
    }
    if (from.theme === theme && (from.kind === "style" || cached === "failed" || cached === undefined)) {
      if (cached === "failed" && from.kind !== "style") report(map, tileSeen.current ? shownStatus(from) : "loading");
      if (cached === undefined && from.kind !== "style") {
        report(map, "loading");
        later();
      }
      return;
    }
    if (cached === undefined) {
      // The other theme's style is still on its way: the frame (and the bundled basemap) take the
      // theme's colours now and OpenFreeMap follows when its style arrives.
      if (from.kind !== "style") swapBasemap(map, from, localParts(theme));
      else {
        paintFrame(map);
        setStyleVersion((v) => v + 1);
      }
      report(map, "loading");
      later();
      return;
    }
    swapBasemap(map, from, cached === "failed" ? localParts(theme) : restrain(cached, theme));
  }

  // --- the map --------------------------------------------------------------------------------

  // Create the map once: on the bundled basemap (the plain map with "None" chosen), or, with OpenFreeMap chosen, on its style if it is
  // here within STYLE_WAIT_MS of basemap.ts loading, else on the bundled one (OpenFreeMap is then put
  // in when it arrives).
  useEffect(() => {
    const el = container.current;
    if (!el) return;
    let cancelled = false;
    /** The map could not be made (no WebGL). */
    let fatal = false;
    let cleanup = () => {};

    // Test hook for web/scripts/verify.cjs (see mapDebug.ts), from the start: the map itself may
    // wait for the basemap style before it is built.
    const removeIdle = installMapIdle(() => mapRef.current, frameDrawn, () => cancelled || fatal);

    const create = (raw: StyleSpecification | null) => {
      if (cancelled) return;
      const { project, initialView, theme } = latest.current;
      const parts = raw ? restrain(raw, theme) : chosenSource() === "none" ? plainParts(theme) : bundledParts(theme);
      applied.current = parts;
      lastChoice.current = chosenSource();
      const b = project.bounds;
      let m: MlMap;
      try {
        m = new MlMap({
          container: el,
          style: composeStyle(parts),
          attributionControl: false,
          transformRequest: countRequest,     // the network ledger counts what the basemap asks of another host
          dragRotate: false,
          pitchWithRotate: false,
          touchPitch: false,
          ...(initialView.center && initialView.zoom !== undefined
            ? { center: initialView.center, zoom: initialView.zoom }
            : b ? { bounds: [[b[0], b[1]], [b[2], b[3]]] as [[number, number], [number, number]], fitBoundsOptions: { padding: 32 } }
              : { center: [0, 20] as [number, number], zoom: 1.5 }),
        });
      } catch (err) {
        // MapLibre throws when it cannot get a WebGL2 context (WebGL off, blocklisted GPU, remote
        // desktop): said once, in words, instead of a Loading that never ends.
        fatal = true;
        console.error("map:", err);
        latest.current.onFatal?.("This map needs WebGL, which this browser could not start. Turn on hardware acceleration in the browser's settings, or open the page in another browser.");
        return;
      }
      // Opened on the frame (not on an address's view): a section opening refits it to the space left.
      kept.current = !(initialView.center && initialView.zoom !== undefined) && b ? b : null;
      // A pan or zoom by the person (an event behind it) leaves the map where they put it.
      m.on("movestart", (e) => {
        if ((e as { originalEvent?: unknown }).originalEvent) kept.current = null;
      });
      m.touchZoomRotate.disableRotation();
      m.keyboard.disableRotation();
      m.getCanvas().setAttribute("aria-label", "Map. Arrow keys pan, plus and minus zoom, Enter or Space selects what is at the centre.");
      m.addControl(new NavigationControl({ showCompass: false }), "bottom-right");
      scaleRef.current = new ScaleControl({ unit: "metric" });
      m.addControl(scaleRef.current, "bottom-left");
      syncAttribution(m);
      patchTransform(m);
      const addOverlay = () => {
        overlayRef.current = new MapboxOverlay({ interleaved: true, layers: [] });
        m.addControl(overlayRef.current);
      };
      addOverlay();
      mapRef.current = m;

      // A lost WebGL context (driver reset, GPU switch, sleep): MapLibre rebuilds its own style
      // from a snapshot when the context comes back, but not deck.gl's layers, whose GPU objects
      // died with the context. The overlay is dropped on loss, with what luma.gl (deck.gl's GPU
      // layer) did to the context: it keeps its device there, and wraps the context's state
      // setters in a cache that skips any call it thinks is redundant, a cache that is wrong once
      // the context is reset (and a second device would wrap the wrappers, skipping every call).
      // This runs before MapLibre's own restore, so MapLibre sets its state on a plain context. A
      // new overlay is made on restore; the cells are marked unbuilt meanwhile, so the idle hook
      // waits for them, and the cells effect sets them on the new overlay once the restored style
      // has loaded.
      m.on("webglcontextlost", () => {
        styleReady.current = false;
        shownLevel.current = null;
        hovered.current = null;
        cellsFor.current = null;
        cellsShown.current = false;
        changeSeq.current++;
        if (overlayRef.current) m.removeControl(overlayRef.current);
        overlayRef.current = null;
        const gl = m.getCanvas().getContext("webgl2") as unknown as Record<string, unknown> | null;
        if (!gl) return;
        // luma.gl's state-cache wrappers are own properties shadowing the prototype's methods; stale
        // after a loss, they would make the restored context skip every state call.
        // shortcut: relies on luma.gl 9.4 internals (luma, lumaState); re-test context loss on upgrade.
        for (const k of Object.keys(gl)) if (typeof gl[k] === "function") delete gl[k];
        delete gl.luma;
        delete gl.lumaState;
      });
      m.on("webglcontextrestored", () => {
        addOverlay();
        setStyleVersion((v) => v + 1);
      });

      const noteCamera = () => {
        const z = Math.round(m.getZoom() * 20) / 20;
        const lat = Math.round(m.getCenter().lat);
        setCamera((c) => (c.zoom === z && c.lat === lat ? c : { zoom: z, lat }));
      };
      noteCamera();

      m.on("style.load", () => {
        styleReady.current = true;
        if (import.meta.env.DEV) console.info(`basemap (${parts.theme}, ${parts.kind}): hid ${parts.hidden.length} layers:`, parts.hidden.join(", "));
        syncFrame(m);
        syncSelection(m);
        setStyleVersion((v) => v + 1);
        // The theme may have changed, or the basemap arrived, while the map was being built.
        syncBasemap(m);
      });
      // A style rebuilt after a lost context may come back without the hatch.
      m.on("styleimagemissing", (e) => {
        if (e.id === HATCH && !m.hasImage(HATCH)) m.addImage(HATCH, hatchImage(), { pixelRatio: 2 });
      });
      /** A source of the basemap now applied (or OpenFreeMap's, whose late errors are not the frame's). */
      const basemapSource = (id: string | undefined) => !!id && (id === BASEMAP_SOURCE || id in (applied.current?.sources ?? {}));
      m.on("sourcedata", (e) => {
        const parts = applied.current;
        if (parts && e.sourceId in parts.sources && e.tile && !tileSeen.current) {
          tileSeen.current = true;
          report(m, shownStatus(parts));
        }
      });
      m.on("error", (e) => {
        const sourceId = (e as unknown as { sourceId?: string }).sourceId;
        const parts = applied.current;
        if (!basemapSource(sourceId)) console.warn("map:", e.error?.message ?? e);
        else if (parts?.kind === "bundled" && sourceId?.startsWith("anora-ne-")) {
          // The bundled files are missing (a build without them): the plain map, said in the footer.
          bundledFailed.current = true;
          swapBasemap(m, parts, plainParts(parts.theme, false));
        } else if (!tileSeen.current && parts?.kind === "style") {
          // OpenFreeMap's tiles cannot be reached: as for its style, the local basemap, said in the footer.
          styleCache[parts.theme] = "failed";
          swapBasemap(m, parts, localParts(parts.theme));
        }
      });
      m.on("render", () => {
        renders.current++;
        rendered.current = changeSeq.current;
        if (reportedSeq.current !== changeSeq.current && frameDrawn()) {
          reportedSeq.current = changeSeq.current;
          latest.current.onDrawn?.(latest.current.level);
        }
      });
      m.once("load", () => {
        const c = m.getCenter();
        latest.current.onView([c.lng, c.lat], m.getZoom());
      });
      m.on("moveend", () => {
        const c = m.getCenter();
        latest.current.onView([c.lng, c.lat], m.getZoom());
        noteCamera();
        updateRing(m);
      });

      // Hover: the shown level's units (deck.gl reports the hexagons itself).
      const setHover = (next: { source: string; id: string | number } | null) => {
        const h = hovered.current;
        if (h && m.getSource(h.source)) m.setFeatureState({ source: h.source, id: h.id }, { hover: false });
        hovered.current = next;
        if (next) m.setFeatureState({ source: next.source, id: next.id }, { hover: true });
      };
      const clearHover = () => {
        if (!hovered.current) return;
        setHover(null);
        m.getCanvas().style.cursor = "";
        latest.current.onHover(null);
      };
      m.on("mousemove", (e: MapMouseEvent) => {
        const n = shownLevel.current;
        if (n === null || !m.getLayer(fillOf(n))) return clearHover();
        const f = m.queryRenderedFeatures(e.point, { layers: [fillOf(n)] })[0];
        if (!f || f.id === undefined) return clearHover();
        if (hovered.current?.id !== f.id || hovered.current.source !== srcOf(n)) setHover({ source: srcOf(n), id: f.id });
        m.getCanvas().style.cursor = "pointer";
        const cur = latest.current;
        const detail = cur.hoverDetail?.(String(f.properties?.unit_id), n);
        cur.onHover({
          x: e.point.x, y: e.point.y,
          title: String(f.properties?.name ?? f.properties?.unit_id ?? ""),
          subtitle: cur.levelName(n),
          ...(detail ? { detail } : {}),
        });
      });
      m.on("mouseout", clearHover);
      // When the map moves under a resting pointer (a fit, a pan to clear a sheet, a zoom) the
      // tooltip would go on naming what was under the pointer before: it is cleared. (MapLibre
      // and deck.gl pick again only when the pointer moves.)
      m.on("movestart", () => {
        if (hovered.current) {
          setHover(null);
          m.getCanvas().style.cursor = "";
        }
        latest.current.onHover(null);
      });

      // The kind of pointer behind the next click: a touch tap is judged by what is under the
      // finger, not under one pixel.
      const notePointer = (e: PointerEvent) => { lastPointer.current = e.pointerType || "mouse"; };
      el.addEventListener("pointerdown", notePointer, true);
      // The mouse events a browser makes up after a touch (a mousemove before the click) would
      // hover a unit or a hexagon under the finger: a tooltip left behind, and for the hexagons a
      // pick and a redraw of every cell before the tap's own. They are stopped before MapLibre
      // and deck.gl see them. (Chromium says which they are; elsewhere, those within 800 ms of a
      // touch.)
      let lastTouch = -Infinity;
      const noteTouch = () => { lastTouch = performance.now(); };
      const dropTouchMouse = (e: MouseEvent) => {
        const caps = (e as MouseEvent & { sourceCapabilities?: { firesTouchEvents?: boolean } }).sourceCapabilities;
        const fromTouch = caps ? caps.firesTouchEvents === true : performance.now() - lastTouch < 800;
        if (fromTouch) e.stopImmediatePropagation();
      };
      el.addEventListener("touchstart", noteTouch, { capture: true, passive: true });
      el.addEventListener("touchend", noteTouch, { capture: true, passive: true });
      el.addEventListener("mousemove", dropTouchMouse, true);

      const zoomInAt = (lngLat: LngLat) => {
        m.easeTo({
          zoom: Math.min(m.getMaxZoom(), m.getZoom() + TAP_ZOOM), around: lngLat,
          duration: prefersReducedMotion() ? 0 : 300,
        });
        latest.current.onTapZoom?.();
      };
      const boxPx = (box: BBox) => {
        const a = m.project([box[0], box[3]]);
        const b = m.project([box[2], box[1]]);
        return Math.max(Math.abs(b.x - a.x), Math.abs(b.y - a.y));
      };
      /** Distinct units of the shown level within TAP_RADIUS of a point. */
      const unitsNear = (x: number, y: number): string[] => {
        const n = shownLevel.current;
        if (n === null || !m.getLayer(fillOf(n))) return [];
        const r = TAP_RADIUS;
        const fs = m.queryRenderedFeatures([[x - r, y - r], [x + r, y + r]], { layers: [fillOf(n)] });
        return [...new Set(fs.map((f) => String(f.properties?.unit_id)))];
      };
      /** What a touch tap here does at a unit level: select a unit (or nothing), or zoom in. */
      const tapUnit = (x: number, y: number): { zoom: boolean; id: string | null; units: number } => {
        const n = shownLevel.current;
        if (n === null || !m.getLayer(fillOf(n))) return { zoom: false, id: null, units: 0 };
        const boxes = levels.current.get(n)?.boxes;
        const near = unitsNear(x, y);
        const exact = m.queryRenderedFeatures([x, y], { layers: [fillOf(n)] })[0];
        const exactId = exact ? String(exact.properties?.unit_id) : null;
        const exactBox = exactId ? boxes?.get(exactId) : undefined;
        if (exactId && exactBox && boxPx(exactBox) >= TAP_SURE_PX) return { zoom: false, id: exactId, units: near.length };
        const box = near.length === 1 ? boxes?.get(near[0]!) : undefined;
        if (near.length > 1 || (box && boxPx(box) < TAP_MIN_PX)) return { zoom: true, id: null, units: near.length };
        return { zoom: false, id: near[0] ?? null, units: near.length };
      };
      const cellsNear = (x: number, y: number): number[] => {
        const r = TAP_RADIUS;
        const picks = overlayRef.current?.pickObjects({ x: x - r, y: y - r, width: 2 * r, height: 2 * r, layerIds: ["cells"] });
        return [...new Set((picks ?? []).map((i) => i.index).filter((i) => i >= 0))];
      };
      // One selection path: a unit, a hexagon, or empty map (which clears the selection). deck.gl's
      // own onClick does not fire in interleaved mode on MapLibre 6 (hover does), so the map's
      // click asks deck.gl what is under the pointer.
      const selectAt = (x: number, y: number, lngLat: LngLat, touch: boolean) => {
        const cur = latest.current;
        if (!styleReady.current) return;
        const at: [number, number] = [x, y];
        if (cur.level === "hexagons") {
          if (!cur.grid) return;
          const px = cellWidthPx(cur.project.grid.h3_res, m.getZoom(), lngLat.lat);
          if (touch && px < TAP_SURE_PX) {
            const near = cellsNear(x, y);
            if (near.length > 1 || (near.length === 1 && px < TAP_MIN_PX)) return zoomInAt(lngLat);
            const id = near.length === 1 ? cur.grid.cells[near[0]!] : undefined;
            cur.onSelect(id ? { kind: "cell", id } : null, at);
            return;
          }
          const info = overlayRef.current?.pickObject({ x, y, radius: 1, layerIds: ["cells"] });
          const id = info && info.index >= 0 ? cur.grid.cells[info.index] : undefined;
          cur.onSelect(id ? { kind: "cell", id } : null, at);
          return;
        }
        const n = shownLevel.current;
        if (n === null || n !== cur.level) return;
        if (touch) {
          const t = tapUnit(x, y);
          if (t.zoom) return zoomInAt(lngLat);
          cur.onSelect(t.id ? { kind: "unit", id: t.id, level: n } : null, at);
          return;
        }
        const f = m.queryRenderedFeatures([x, y], { layers: [fillOf(n)] })[0];
        cur.onSelect(f ? { kind: "unit", id: String(f.properties?.unit_id), level: n } : null, at);
      };
      m.on("click", (e: MapMouseEvent) => {
        const touch = lastPointer.current === "touch" && m.getZoom() < m.getMaxZoom() - 0.5;
        selectAt(e.point.x, e.point.y, e.lngLat, touch);
      });

      // The keyboard's click: Enter or Space selects what is under the centre of the map, which a
      // crosshair marks while the map has keyboard focus.
      const canvas = m.getCanvas();
      const cross = document.createElement("div");
      cross.setAttribute("aria-hidden", "true");
      Object.assign(cross.style, {
        position: "absolute", left: "50%", top: "50%", width: "22px", height: "22px", margin: "-11px 0 0 -11px",
        pointerEvents: "none", display: "none",
      });
      cross.innerHTML = '<svg width="22" height="22" viewBox="0 0 22 22" fill="none" stroke-linecap="round">'
        + '<path d="M11 2v6M11 14v6M2 11h6M14 11h6" style="stroke:var(--map-select-casing,#1b2430);stroke-width:4"/>'
        + '<path d="M11 2v6M11 14v6M2 11h6M14 11h6" style="stroke:var(--map-select,#c8862a);stroke-width:2"/></svg>';
      el.append(cross);
      const showCross = () => { cross.style.display = canvas.matches(":focus-visible") ? "block" : "none"; };
      canvas.addEventListener("focus", showCross);
      canvas.addEventListener("blur", showCross);
      canvas.addEventListener("keydown", (e) => {
        showCross();
        if ((e.key !== "Enter" && e.key !== " ") || e.repeat || e.altKey || e.ctrlKey || e.metaKey) return;
        e.preventDefault();
        const x = canvas.clientWidth / 2, y = canvas.clientHeight / 2;
        selectAt(x, y, m.unproject([x, y]), false);
      });

      // A basemap that failed while offline is asked for again when the network comes back.
      const online = () => {
        const t = latest.current.theme;
        if (styleCache[t] !== "failed") return;
        delete styleCache[t];
        syncBasemap(m);
      };
      window.addEventListener("online", online);

      // Test hooks for web/scripts/verify.cjs (see mapDebug.ts).
      const removeDebug = installMapDebug({
        map: m,
        overlay: () => overlayRef.current,
        current: () => latest.current,
        levels: () => levels.current,
        shownLevel: () => shownLevel.current,
        cellsShown: () => cellsShown.current,
        ringShown: () => ringShown.current,
        basemap: () => applied.current,
        renders: () => renders.current,
        hexHovers: () => hexHovers.current,
        fillOf, lineOf, cellWidthPx,
        underFinger: tapUnit,
        choropleth: () => latest.current.choropleth ?? null,
        noDataOf,
      });

      cleanup = () => {
        el.removeEventListener("pointerdown", notePointer, true);
        el.removeEventListener("touchstart", noteTouch, true);
        el.removeEventListener("touchend", noteTouch, true);
        el.removeEventListener("mousemove", dropTouchMouse, true);
        window.removeEventListener("online", online);
        cross.remove();
        removeDebug();
        m.remove();
      };
    };

    const theme = latest.current.theme;
    const cached = styleCache[theme];
    if (chosenSource() !== "openfreemap") {
      create(null);
    } else if (cached !== undefined) {
      create(cached === "failed" ? null : cached);
    } else {
      const wait = Math.max(0, STYLE_WAIT_MS - (performance.now() - MODULE_T0));
      Promise.race([
        loadBasemap(theme),
        new Promise<null>((r) => window.setTimeout(() => r(null), wait)),
      ]).then((raw) => create(raw));
    }

    return () => {
      cancelled = true;
      cancelLater.current?.();
      cancelLater.current = null;
      removeIdle();
      cleanup();
      mapRef.current = null;
      overlayRef.current = null;
      attributionRef.current = null;
      styleReady.current = false;
      applied.current = null;
      levels.current = new Map();
      shownLevel.current = null;
      cellsFor.current = null;
      cellsShown.current = false;
      hovered.current = null;
      tileSeen.current = false;
      lastChoice.current = null;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // A theme switch, or another basemap chosen in Settings: edit the basemap in place. (The app sets
  // the theme on the document in a layout effect, before this effect runs; the colours are read from
  // the document a microtask later.)
  useEffect(() => {
    const map = mapRef.current;
    if (!map) return;
    let cancelled = false;
    Promise.resolve().then(() => {
      if (!cancelled && mapRef.current === map) syncBasemap(map);
    });
    return () => {
      cancelled = true;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [p.theme, basemapChoice]);

  // A control's credit is fixed when it is made: a new credit makes a new control.
  useEffect(() => {
    const map = mapRef.current;
    if (map) syncAttribution(map);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [p.credit]);

  // The levels' data, and which level (and which context) is shown.
  useEffect(() => {
    const map = mapRef.current;
    if (map) syncFrame(map);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [p.allGeometry, p.geometry, p.context, p.level]);

  // A dataset chosen, changed or cleared. A column just drawn fades in over about 300 ms (its
  // fill colours are a data expression, which MapLibre does not transition, so the opacity is
  // stepped here, a frame at a time, and then the map is still again).
  useEffect(() => {
    const map = mapRef.current;
    cancelAnimationFrame(fadeFrame.current);
    const ch = p.choropleth;
    dataFade.current = ch && !prefersReducedMotion() ? 0 : 1;
    if (map) syncChoropleth(map);
    if (!map || dataFade.current === 1 || !ch) return;
    const t0 = performance.now();
    const step = () => {
      const k = Math.min(1, (performance.now() - t0) / 300);
      dataFade.current = 1 - (1 - k) ** 3;   // ease-out cubic over 300 ms
      if (mapRef.current === map && styleReady.current && map.getLayer(fillOf(ch.level))) paintFill(map, ch.level);
      if (k < 1) fadeFrame.current = requestAnimationFrame(step);
    };
    fadeFrame.current = requestAnimationFrame(step);
    return () => {
      cancelAnimationFrame(fadeFrame.current);
      dataFade.current = 1;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [p.choropleth]);

  // Outlines on or off (software WebGL, or hexagons turned on in Settings): the plain fills again.
  useEffect(() => {
    const map = mapRef.current;
    if (map) syncChoropleth(map);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [p.outlines]);

  // The selected unit's outline, and the ring when it is small.
  useEffect(() => {
    const map = mapRef.current;
    if (map && styleReady.current) syncSelection(map);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [unitSelected, unitSelectedLevel, cellSelected, p.level]);

  // Hexagons, inserted under the basemap's place labels. The cells layer stays mounted once built
  // (hidden away from the hexagons), so coming back costs no tessellation. It is built when the
  // reader shows intent (prebuildHexagons: the Hexagons button hovered or focused) or arrives,
  // not at idle after load: on a cold shader cache building it links its shaders in one blocking
  // task of up to 2 s, which would land on whatever the reader does next.
  const keepCells = useRef(false);
  /** The deck.gl layers as last set, for the figure's off-screen copy of the map. */
  const deckLayers = useRef<H3HexagonLayer<never>[]>([]);
  if (p.grid && (isHex || p.prebuildHexagons)) keepCells.current = true;
  const mountCells = !!p.grid && keepCells.current;

  const indices = useMemo(() => (p.grid ? p.grid.cells.map((_, i) => i) : []), [p.grid]);
  const getHexagon = useCallback((i: number) => p.grid?.cells[i] ?? "", [p.grid]);
  const res = p.project.grid.h3_res;
  // The outline's alpha follows the zoom only while the cells are shown: changing it rebuilds
  // their colours, which is wasted work while they are hidden.
  const alphaNow = cellLineAlpha(cellWidthPx(res, camera.zoom, camera.lat));
  const alphaKept = useRef(alphaNow);
  if (isHex) alphaKept.current = alphaNow;
  const lineAlpha = alphaKept.current;
  const selCasingW = Math.round(atZoom(SEL_CASING_STOPS, camera.zoom) * 10) / 10;
  const selLineW = Math.round(atZoom(SEL_LINE_STOPS, camera.zoom) * 10) / 10;
  useEffect(() => {
    const overlay = overlayRef.current;
    const map = mapRef.current;
    if (!overlay || !map) return;
    const grid = p.grid;
    // Without the anchor (before the first style has loaded) deck.gl could not place the cells.
    if (!mountCells || !grid || !styleReady.current || !map.getLayer(ANCHOR)) {
      if (cellsFor.current || cellsShown.current) {
        deckLayers.current = [];
        overlay.setProps({ layers: [] });
        cellsFor.current = null;
        cellsShown.current = false;
        changeSeq.current++;
      }
      return;
    }
    const colour = cellColours(lineAlpha);
    const selected = isHex && cellSelected ? [cellSelected] : [];
    const layers = [
      new H3HexagonLayer<number, { beforeId?: string }>({
        id: "cells",
        beforeId: ANCHOR,
        visible: isHex,
        data: indices,
        getHexagon,
        extruded: false,
        // Real cell outlines, not one instanced hexagon per cell: instanced hexagons overlap and
        // part along shared edges, which at 3–6 px per cell reads as a hatched moiré.
        highPrecision: true,
        filled: true,
        stroked: lineAlpha > 0,
        getFillColor: colour.cells.getFillColor,
        getLineColor: colour.cells.getLineColor,
        lineWidthUnits: "pixels",
        getLineWidth: 1,
        pickable: true,
        autoHighlight: true,
        highlightColor: colour.cells.highlightColor,
        updateTriggers: { getFillColor: [styleVersion], getLineColor: [styleVersion, lineAlpha] },
        onHover: (info: PickingInfo<number>) => {
          const cur = latest.current;
          if (cur.level !== "hexagons") return;
          hexHovers.current = { count: hexHovers.current.count + 1, x: info.x, y: info.y, title: info.index >= 0 ? grid.cells[info.index] ?? null : null };
          if (info.index >= 0) {
            cur.onHover({ x: info.x, y: info.y, title: grid.cells[info.index] ?? "", subtitle: cur.cellLabel(info.index) });
          } else {
            cur.onHover(null);
          }
        },
      }),
      new H3HexagonLayer<string>({
        id: "cell-selected-casing",
        visible: isHex,
        data: selected,
        getHexagon: (d) => d,
        extruded: false, filled: false, stroked: true,
        getLineColor: colour["cell-selected-casing"].getLineColor,
        lineWidthUnits: "pixels", getLineWidth: selCasingW,
        updateTriggers: { getLineColor: [styleVersion], getLineWidth: selCasingW },
      }),
      new H3HexagonLayer<string>({
        id: "cell-selected",
        visible: isHex,
        data: selected,
        getHexagon: (d) => d,
        extruded: false, filled: false, stroked: true,
        getLineColor: colour["cell-selected"].getLineColor,
        lineWidthUnits: "pixels", getLineWidth: selLineW,
        updateTriggers: { getLineColor: [styleVersion], getLineWidth: selLineW },
      }),
    ];
    deckLayers.current = layers as unknown as H3HexagonLayer<never>[];
    overlay.setProps({ layers, getCursor: ({ isHovering }) => (isHovering || hovered.current ? "pointer" : "grab") });
    if (cellsFor.current !== grid || cellsShown.current !== isHex) {
      cellsFor.current = grid;
      cellsShown.current = isHex;
      changeSeq.current++;
    }
    map.triggerRepaint();
  }, [isHex, mountCells, p.grid, indices, getHexagon, cellSelected, styleVersion, lineAlpha, selCasingW, selLineW]);

  return <div ref={container} className="map" />;
}
