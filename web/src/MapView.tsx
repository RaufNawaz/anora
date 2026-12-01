// The map: MapLibre draws the basemap and the admin outlines; deck.gl draws the hexagons,
// interleaved into MapLibre's own layer stack so the cells sit under the basemap's place labels.
//
// The basemap is OpenFreeMap (Positron in the light theme, Dark in the dark theme; no key). Both
// styles are fetched when this module loads, in parallel with the app's first request, each with
// a time limit. The map is built on the theme's style if it arrives within STYLE_WAIT_MS of that,
// else on a plain background in the theme's colour, and the basemap is put in later. If a style
// cannot be fetched the map stays on the plain background and everything else still works,
// because the frame comes from the local server and nothing else needs the network. The fetched
// style is edited before use (see `restrain`): roads, buildings, airports and the basemap's own
// sub-national and disputed borders are hidden, country names are faded, and the dark style's
// land, water, land cover and labels take the theme's colours, so the frame is the strongest
// thing on the map.
//
// The basemap is never replaced with setStyle: that would discard the frame's sources and parse
// every level's GeoJSON again, leaving no frame on screen meanwhile. A theme switch (or the late
// arrival of the basemap) edits the basemap's own layers in place (`applyBasemap`); the two
// styles share their sources, sprite and glyphs, so the tiles stay and the frame is never touched.
//
// Every admin level has its own GeoJSON source and layers, added once, when its data first
// arrives; a level switch only flips which level's layers are visible. Levels 0 and 1, drawn as
// context over finer levels and over the hexagons, are second line layers on those same sources.
//
// Layer order, bottom to top (the anora-* markers are invisible layers that hold the order):
//   basemap land, water and borders
//   anora-bottom, the levels' fills, anora-fills-end, the deck.gl hexagons, ANCHOR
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
  setWorkerUrl,
  type DataDrivenPropertyValueSpecification,
  type ExpressionSpecification,
  type FilterSpecification,
  type GeoJSONSource,
  type LayerSpecification,
  type MapMouseEvent,
  type SourceSpecification,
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

export const BASEMAP_URLS: Record<Theme, string> = {
  light: "https://tiles.openfreemap.org/styles/positron",
  dark: "https://tiles.openfreemap.org/styles/dark",
};
// The required attribution, "OpenFreeMap © OpenMapTiles Data from OpenStreetMap", comes with the
// basemap's own tile source (its TileJSON), so the attribution control shows it without a custom
// string; verify.cjs checks the text is there, once, whenever the basemap loaded.
const BASEMAP_SOURCE = "openmaptiles";
const STYLE_TIMEOUT_MS = 8000;
/** The map waits this long (from this module's load) for the basemap style before it starts on
 * the plain background. */
const STYLE_WAIT_MS = 1000;

const SRC_RING = "anora-ring";
const M_BOTTOM = "anora-bottom";
const M_FILLS_END = "anora-fills-end";
/** An invisible layer placed just under the basemap's first place label (or last, when there is
 * none): the hexagons are inserted before it, the levels' fills before M_FILLS_END under it. */
const ANCHOR = "anora-label-anchor";
const M_TOP = "anora-top";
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
  fitBounds(b: BBox, padding: { top: number; right: number; bottom: number; left: number }): void;
  /** Put the camera where an address says (Back, Forward, a pasted link). */
  jumpTo(center: [number, number], zoom: number): void;
  /** Move the map by this many CSS pixels (to bring a clicked unit out from under its card). */
  panBy(dx: number, dy: number): void;
  /** Where a place is on the map now, in CSS pixels from the map's corner (null before the map
   * exists). */
  project(lngLat: [number, number]): [number, number] | null;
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
}

setWorkerUrl(maplibreWorkerUrl);

// --- the basemap ------------------------------------------------------------------------------

const MODULE_T0 = performance.now();
const styleCache: Partial<Record<Theme, StyleSpecification | "failed">> = {};
const styleRequests: Partial<Record<Theme, Promise<StyleSpecification | null>>> = {};

function loadBasemap(theme: Theme): Promise<StyleSpecification | null> {
  const asked = styleRequests[theme];
  if (asked) return asked;
  const req = (async () => {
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
  })();
  styleRequests[theme] = req;
  return req;
}

// Both styles, now: the first one is needed before the map can draw, the other on a theme switch.
loadBasemap("light");
loadBasemap("dark");

/** Positron's layer for the names of seas and lakes, also given to the dark style. */
const WATER_POINT_LABEL = "water_name_point_label";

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

function marker(id: string): LayerSpecification {
  return { id, type: "background", layout: { visibility: "none" }, paint: {} };
}

/** A basemap as the map uses it: its layers split at the place labels, which go above the frame's
 * fill and the hexagons, and everything else, which goes under them. */
interface BasemapParts {
  kind: "style" | "plain";
  theme: Theme;
  sources: Record<string, SourceSpecification>;
  sprite?: StyleSpecification["sprite"];
  glyphs?: string;
  below: LayerSpecification[];
  above: LayerSpecification[];
  hidden: string[];
}

function setPaint(layer: LayerSpecification, values: Record<string, unknown>) {
  (layer as { paint?: unknown }).paint = { ...((layer as { paint?: object }).paint ?? {}), ...values };
}

function setLayout(layer: LayerSpecification, values: Record<string, unknown>) {
  (layer as { layout?: unknown }).layout = { ...((layer as { layout?: object }).layout ?? {}), ...values };
}

/** A copy of the basemap style edited so it does not compete with the frame. */
function restrain(raw: StyleSpecification, theme: Theme): BasemapParts {
  const style = structuredClone(raw);
  const hidden: string[] = [];
  const dark = theme === "dark";
  const land = cssVar("--map-plain");
  for (const layer of style.layers) {
    const sl = sourceLayer(layer);
    const hide = (sl !== undefined && HIDDEN_SOURCE_LAYERS.has(sl))
      || (sl === "boundary" && selectsSubNational("filter" in layer ? layer.filter : undefined))
      || /state|disputed/.test(layer.id);
    if (hide) {
      setLayout(layer, { visibility: "none" });
      hidden.push(layer.id);
      continue;
    }
    if (layer.type === "symbol" && sl === "place" && /country/.test(layer.id)) {
      setPaint(layer, { "text-opacity": 0.55 });
    }
    if (!dark) continue;
    if (layer.type === "background") {
      if (land) setPaint(layer, { "background-color": land });
    } else if (layer.type === "fill" && sl === "water") {
      const water = cssVar("--map-water");
      if (water) setPaint(layer, { "fill-color": water });
    } else if (layer.type === "fill" && (sl === "landcover" || sl === "landuse")) {
      // The dark style draws glaciers near-black (darker than its water): over the Himalaya they
      // read as holes. Ice takes its own quiet blue-grey; other land cover takes the land colour.
      const ice = /(^|[_-])(glacier|ice)([_-]|$)/.test(layer.id)
        || /"(glacier|ice|ice_shelf)"/.test(JSON.stringify("filter" in layer ? layer.filter : ""));
      const colour = ice ? cssVar("--map-ice") : land;
      if (colour) setPaint(layer, { "fill-color": colour });
    } else if (layer.type === "symbol" && (sl === "place" || sl === "water_name")) {
      // The dark style's names are grey on black at about 1.6:1 over our land, and its sea names
      // are black: one readable colour with a halo in the land colour.
      const text = cssVar("--map-label");
      const halo = cssVar("--map-label-halo");
      if (text && halo) setPaint(layer, { "text-color": text, "text-halo-color": halo, "text-halo-width": 1.2, "text-halo-blur": 0 });
      if (sl === "place" && /city|town|village/.test(layer.id)) setLayout(layer, { "text-transform": "none" });
    }
  }
  if (dark && !style.layers.some((l) => l.id === WATER_POINT_LABEL)) {
    // The dark style labels only water drawn as lines; seas and lakes (points) get no name at all.
    // Positron's own layer for them, in the dark theme's label colours, after the dark style's
    // water names.
    const text = cssVar("--map-label");
    const halo = cssVar("--map-label-halo");
    const after = style.layers.findIndex((l) => sourceLayer(l) === "water_name");
    if (text && halo && after >= 0) {
      style.layers.splice(after + 1, 0, {
        id: WATER_POINT_LABEL, type: "symbol", source: BASEMAP_SOURCE, "source-layer": "water_name",
        filter: ["match", ["geometry-type"], ["MultiPoint", "Point"], true, false],
        layout: {
          "text-field": ["case", ["has", "name:nonlatin"], ["concat", ["get", "name:latin"], "\n", ["get", "name:nonlatin"]], ["coalesce", ["get", "name_en"], ["get", "name"]]],
          "text-font": ["Noto Sans Italic"], "text-letter-spacing": 0.2, "text-max-width": 5,
          "text-size": ["interpolate", ["linear"], ["zoom"], 0, 10, 8, 14],
        },
        paint: { "text-color": text, "text-halo-color": halo, "text-halo-width": 1.2, "text-halo-blur": 0 },
      });
    }
  }
  const at = firstPlaceLabel(style.layers);
  const i = at ? style.layers.findIndex((l) => l.id === at) : style.layers.length;
  return {
    kind: "style", theme,
    sources: style.sources as Record<string, SourceSpecification>,
    sprite: style.sprite, glyphs: style.glyphs,
    below: style.layers.slice(0, i), above: style.layers.slice(i), hidden,
  };
}

function plainParts(theme: Theme): BasemapParts {
  return {
    kind: "plain", theme, sources: {}, hidden: [], above: [],
    below: [{ id: "plain", type: "background", paint: { "background-color": cssVar("--map-plain") || "#eeeae0" } }],
  };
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

/** Two layer specs can be turned into each other by setting paint and layout properties. */
function sameShape(a: LayerSpecification, b: LayerSpecification): boolean {
  const keys = ["type", "source", "source-layer", "minzoom", "maxzoom", "filter"] as const;
  return keys.every((k) => JSON.stringify((a as Record<string, unknown>)[k]) === JSON.stringify((b as Record<string, unknown>)[k]));
}

/** Replace the basemap's layers (and, from the plain background, add its sources, sprite and
 * glyphs) without touching the frame's sources or layers. A layer the two basemaps share is
 * edited in place, so its tiles keep drawing; the others are removed or added. */
function applyBasemap(map: MlMap, from: BasemapParts, to: BasemapParts) {
  for (const [id, spec] of Object.entries(to.sources)) {
    if (!map.getSource(id)) map.addSource(id, spec);
  }
  const old = new Map([...from.below, ...from.above].map((l) => [l.id, l]));
  const next = new Map([...to.below, ...to.above].map((l) => [l.id, l]));
  for (const [id, l] of old) {
    const n = next.get(id);
    if ((!n || !sameShape(l, n)) && map.getLayer(id)) map.removeLayer(id);
  }
  const place = (list: LayerSpecification[], end: string) => {
    let before = end;
    for (let k = list.length - 1; k >= 0; k--) {
      const l = list[k]!;
      const was = old.get(l.id);
      if (was && map.getLayer(l.id) && sameShape(was, l)) {
        for (const kind of ["paint", "layout"] as const) {
          const a = ((was as Record<string, unknown>)[kind] ?? {}) as Record<string, unknown>;
          const b = ((l as Record<string, unknown>)[kind] ?? {}) as Record<string, unknown>;
          for (const key of new Set([...Object.keys(a), ...Object.keys(b)])) {
            if (JSON.stringify(a[key]) === JSON.stringify(b[key])) continue;
            if (kind === "paint") map.setPaintProperty(l.id, key as never, b[key] as never);
            else map.setLayoutProperty(l.id, key as never, b[key] as never);
          }
        }
        const order = map.getLayersOrder();
        if (order[order.indexOf(l.id) + 1] !== before) map.moveLayer(l.id, before);
      } else {
        map.addLayer(l, before);
      }
      before = l.id;
    }
  };
  place(to.below, M_BOTTOM);
  place(to.above, M_TOP);
  for (const id of Object.keys(from.sources)) {
    if (!(id in to.sources) && map.getSource(id)) map.removeSource(id);
  }
  // Last: these can start loads, and the layer edits above need the style to count as loaded.
  if (to.glyphs && to.glyphs !== from.glyphs) map.setGlyphs(to.glyphs);
  if (to.sprite && JSON.stringify(to.sprite) !== JSON.stringify(from.sprite)) map.setSprite(to.sprite as string);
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

// --- test hooks -------------------------------------------------------------------------------

/** Read by web/scripts/verify.cjs. Harmless in production: they only report. Points are CSS
 * pixels relative to the map's container. */
interface TestHooks {
  __anoraMapIdle?: () => Promise<boolean>;
  __anoraMapDebug?: {
    state(): unknown;
    /** The hexagon deck.gl picks at a point, or null. */
    cellAt(point: [number, number]): string | null;
    /** The id of the shown level's unit under a point, or null. */
    unitAt(point: [number, number]): string | null;
    /** MapLibre frames rendered since the map was made. */
    renderCount(): number;
    /** Which level's units are shown (fill layers visible) and whether the hexagons are. */
    visibleLevel(): { units: number[]; cells: boolean };
    inside(points: [number, number][]): boolean[];
    /** What a touch tap at this point would do at a unit level: zoom in, or select `id` (null:
     * nothing); `units` is how many distinct units lie within TAP_RADIUS of it. */
    underFinger(point: [number, number]): { zoom: boolean; id: string | null; units: number };
    toLngLat(points: [number, number][]): [number, number][];
    toPoint(lngLats: [number, number][]): [number, number][];
    /** Count, at every rendered frame from now, how many of these points show the frame: inside a
     * unit of the shown level, or, at the hexagons, 0 or all of them as the cells are drawn. */
    probeStart(points: [number, number][]): void;
    probeStop(): number[];
  };
}

// --- the component ----------------------------------------------------------------------------

export default function MapView(p: Props) {
  const container = useRef<HTMLDivElement>(null);
  const mapRef = useRef<MlMap | null>(null);
  const overlayRef = useRef<MapboxOverlay | null>(null);
  const attributionRef = useRef<AttributionControl | null>(null);
  const styleReady = useRef(false);
  /** The basemap as now applied to the map. */
  const applied = useRef<BasemapParts | null>(null);
  const basemapGen = useRef(0);
  const tileSeen = useRef(false);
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
  const latest = useRef(p);
  latest.current = p;
  /** Bumped after every basemap change, so deck.gl layers are rebuilt with the theme's colours. */
  const [styleVersion, setStyleVersion] = useState(0);
  /** The camera, rounded: deck.gl paint that depends on zoom is recomputed when this changes. */
  const [camera, setCamera] = useState<{ zoom: number; lat: number }>({ zoom: 5, lat: 30 });
  /** The cells layer may be built ahead of a first visit to the hexagons, in idle time. */
  const [prebuild, setPrebuild] = useState(false);

  const unitSelected = p.selection?.kind === "unit" ? p.selection.id : null;
  const unitSelectedLevel = p.selection?.kind === "unit" ? p.selection.level : null;
  const cellSelected = p.selection?.kind === "cell" ? p.selection.id : null;
  const isHex = p.level === "hexagons";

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
    project(lngLat) {
      const pt = mapRef.current?.project(lngLat);
      return pt ? [pt.x, pt.y] : null;
    },
    focus() {
      mapRef.current?.getCanvas().focus();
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
      map.setPaintProperty(fillOf(n), "fill-color", cssVar("--map-fill"));
      map.setPaintProperty(fillOf(n), "fill-opacity",
        ["case", HOVER, cssNum("--map-fill-hover-opacity", 0.2), cssNum("--map-fill-opacity", 0.07)]);
      map.setPaintProperty(lineOf(n), "line-color", line);
      map.setPaintProperty(lineOf(n), "line-opacity", lineOpacity(d.span));
      map.setPaintProperty(selCasingOf(n), "line-color", cssVar("--map-select-casing"));
      map.setPaintProperty(selOf(n), "line-color", cssVar("--map-select"));
    }
    for (const id of [L_CONTEXT1, L_CONTEXT0]) if (map.getLayer(id)) map.setPaintProperty(id, "line-color", line);
    map.setPaintProperty(L_RING_CASING, "circle-stroke-color", cssVar("--map-select-casing"));
    map.setPaintProperty(L_RING, "circle-stroke-color", cssVar("--map-select"));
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
        "fill-opacity": ["case", HOVER, cssNum("--map-fill-hover-opacity", 0.2), cssNum("--map-fill-opacity", 0.07)],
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

  /** Bring the basemap in line with the theme: now if its style is here, else when it arrives. */
  function syncBasemap(map: MlMap) {
    const cur = latest.current;
    const theme = cur.theme;
    const gen = ++basemapGen.current;
    const from = applied.current;
    if (!from || !styleReady.current) return;
    const cached = styleCache[theme];
    if (from.theme === theme && (from.kind === "style" || cached === "failed" || cached === undefined)) {
      if (cached === "failed" && from.kind === "plain") cur.onBasemap("unavailable");
      if (cached === undefined && from.kind === "plain") {
        loadBasemap(theme).then(() => {
          if (gen === basemapGen.current && mapRef.current === map) syncBasemap(map);
        });
      }
      return;
    }
    if (cached === undefined) {
      // The other theme's style is still on its way: the frame takes the theme's colours now and
      // the basemap follows when its style arrives.
      paintFrame(map);
      setStyleVersion((v) => v + 1);
      cur.onBasemap("loading");
      loadBasemap(theme).then(() => {
        if (gen === basemapGen.current && mapRef.current === map) syncBasemap(map);
      });
      return;
    }
    const to = cached === "failed" ? plainParts(theme) : restrain(cached, theme);
    const hadTiles = from.kind === "style" && tileSeen.current;
    if (from.kind !== "style") tileSeen.current = false;
    applyBasemap(map, from, to);
    applied.current = to;
    paintFrame(map);
    setStyleVersion((v) => v + 1);
    if (import.meta.env.DEV) console.info(`basemap (${theme}): hid ${to.hidden.length} layers:`, to.hidden.join(", "));
    if (to.kind === "style") {
      if (!attributionRef.current) {
        attributionRef.current = new AttributionControl({ compact: true });
        map.addControl(attributionRef.current, "bottom-left");
      }
      cur.onBasemap(hadTiles ? "loaded" : "loading");
    } else {
      if (attributionRef.current) {
        map.removeControl(attributionRef.current);
        attributionRef.current = null;
      }
      cur.onBasemap("unavailable");
    }
  }

  // --- the map --------------------------------------------------------------------------------

  // Create the map once: on the theme's basemap if its style is here within STYLE_WAIT_MS of this
  // module loading, else on the plain background (the basemap is then put in when it arrives).
  useEffect(() => {
    const el = container.current;
    if (!el) return;
    let cancelled = false;
    let map: MlMap | null = null;
    const w = window as unknown as TestHooks;
    let cleanup = () => {};

    // Test hook for web/scripts/verify.cjs (see TestHooks), from the start: the map itself may
    // wait for the basemap style before it is built.
    w.__anoraMapIdle = () => new Promise<boolean>((resolve) => {
      const step = () => {
        const mm = mapRef.current;
        if (cancelled) resolve(false);
        else if (!mm) window.setTimeout(step, 50);
        else if (frameDrawn() && mm.loaded() && !mm.isMoving()) resolve(true);
        else {
          mm.once("idle", step);
          mm.triggerRepaint();
        }
      };
      step();
    });

    const create = (raw: StyleSpecification | null) => {
      if (cancelled) return;
      const { project, initialView, theme } = latest.current;
      const parts = raw ? restrain(raw, theme) : plainParts(theme);
      applied.current = parts;
      const b = project.bounds;
      map = new MlMap({
        container: el,
        style: composeStyle(parts),
        attributionControl: false,
        dragRotate: false,
        pitchWithRotate: false,
        touchPitch: false,
        ...(initialView.center && initialView.zoom !== undefined
          ? { center: initialView.center, zoom: initialView.zoom }
          : b ? { bounds: [[b[0], b[1]], [b[2], b[3]]] as [[number, number], [number, number]], fitBoundsOptions: { padding: 32 } }
            : { center: [0, 20] as [number, number], zoom: 1.5 }),
      });
      const m = map;
      m.touchZoomRotate.disableRotation();
      m.keyboard.disableRotation();
      m.getCanvas().setAttribute("aria-label", "Map. Arrow keys pan, plus and minus zoom.");
      m.addControl(new NavigationControl({ showCompass: false }), "bottom-right");
      if (parts.kind === "style") {
        attributionRef.current = new AttributionControl({ compact: true });
        m.addControl(attributionRef.current, "bottom-left");
      }
      // deck.gl 9.4's interleaved mode reads `map.transform.height` (MapLibre 4–5 internals) to
      // scale the near and far planes MapLibre passes to custom layers; MapLibre 6 no longer has
      // a `transform` on the map, and without one every interleaved frame throws. The height it
      // wants is the map's height in CSS pixels. Remove this when @deck.gl/mapbox supports
      // MapLibre 6.
      if ((m as unknown as { transform?: unknown }).transform === undefined) {
        Object.defineProperty(m, "transform", {
          configurable: true,
          get: () => ({ height: m.getCanvas().clientHeight }),
        });
      }
      const overlay = new MapboxOverlay({ interleaved: true, layers: [] });
      m.addControl(overlay);
      overlayRef.current = overlay;
      mapRef.current = m;

      const noteCamera = () => {
        const z = Math.round(m.getZoom() * 20) / 20;
        const lat = Math.round(m.getCenter().lat);
        setCamera((c) => (c.zoom === z && c.lat === lat ? c : { zoom: z, lat }));
      };
      noteCamera();

      m.on("style.load", () => {
        styleReady.current = true;
        if (import.meta.env.DEV) console.info(`basemap (${parts.theme}, ${parts.kind}): hid ${parts.hidden.length} layers:`, parts.hidden.join(", "));
        if (parts.kind === "plain" && styleCache[parts.theme] === "failed") latest.current.onBasemap("unavailable");
        syncFrame(m);
        syncSelection(m);
        setStyleVersion((v) => v + 1);
        // The theme may have changed, or the basemap arrived, while the map was being built.
        syncBasemap(m);
      });
      m.on("sourcedata", (e) => {
        if (e.sourceId === BASEMAP_SOURCE && e.tile && !tileSeen.current) {
          tileSeen.current = true;
          latest.current.onBasemap("loaded");
        }
      });
      m.on("error", (e) => {
        const sourceId = (e as unknown as { sourceId?: string }).sourceId;
        if (sourceId === BASEMAP_SOURCE && !tileSeen.current) latest.current.onBasemap("unavailable");
        else if (sourceId !== BASEMAP_SOURCE) console.warn("map:", e.error?.message ?? e);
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
        cur.onHover({
          x: e.point.x, y: e.point.y,
          title: String(f.properties?.name ?? f.properties?.unit_id ?? ""),
          subtitle: cur.levelName(n),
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

      const zoomInAt = (e: MapMouseEvent) => {
        m.easeTo({
          zoom: Math.min(m.getMaxZoom(), m.getZoom() + TAP_ZOOM), around: e.lngLat,
          duration: prefersReducedMotion() ? 0 : 300,
        });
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
        const picks = overlay.pickObjects({ x: x - r, y: y - r, width: 2 * r, height: 2 * r, layerIds: ["cells"] });
        return [...new Set(picks.map((i) => i.index).filter((i) => i >= 0))];
      };
      // One click handler: a unit, a hexagon, or empty map (which clears the selection). deck.gl's
      // own onClick does not fire in interleaved mode on MapLibre 6 (hover does), so the map's
      // click asks deck.gl what is under the pointer.
      m.on("click", (e: MapMouseEvent) => {
        const cur = latest.current;
        const at: [number, number] = [e.point.x, e.point.y];
        const touch = lastPointer.current === "touch" && m.getZoom() < m.getMaxZoom() - 0.5;
        if (cur.level === "hexagons") {
          if (!cur.grid) return;
          const px = cellWidthPx(cur.project.grid.h3_res, m.getZoom(), e.lngLat.lat);
          if (touch && px < TAP_SURE_PX) {
            const near = cellsNear(e.point.x, e.point.y);
            if (near.length > 1 || (near.length === 1 && px < TAP_MIN_PX)) return zoomInAt(e);
            const id = near.length === 1 ? cur.grid.cells[near[0]!] : undefined;
            cur.onSelect(id ? { kind: "cell", id } : null, at);
            return;
          }
          const info = overlay.pickObject({ x: e.point.x, y: e.point.y, radius: 1, layerIds: ["cells"] });
          const id = info && info.index >= 0 ? cur.grid.cells[info.index] : undefined;
          cur.onSelect(id ? { kind: "cell", id } : null, at);
          return;
        }
        const n = shownLevel.current;
        if (n === null || n !== cur.level) return;
        if (touch) {
          const t = tapUnit(e.point.x, e.point.y);
          if (t.zoom) return zoomInAt(e);
          cur.onSelect(t.id ? { kind: "unit", id: t.id, level: n } : null, at);
          return;
        }
        const f = m.queryRenderedFeatures(e.point, { layers: [fillOf(n)] })[0];
        cur.onSelect(f ? { kind: "unit", id: String(f.properties?.unit_id), level: n } : null, at);
      });

      // Test hooks for web/scripts/verify.cjs (see TestHooks).
      const tokens = new WeakMap<object, number>();
      let nextToken = 1;
      const tokenOf = (o: object | undefined | null) => {
        if (!o) return null;
        if (!tokens.has(o)) tokens.set(o, nextToken++);
        return tokens.get(o)!;
      };
      let probe: { frames: number[]; fn: () => void } | null = null;
      const shownUnits = () => [...levels.current.keys()].filter((n) => m.getLayer(fillOf(n)) && m.getLayoutProperty(fillOf(n), "visibility") === "visible");
      w.__anoraMapDebug = {
        state() {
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
          const z = m.getZoom();
          // MapLibre's own evaluation of each level's outline opacity at this zoom (not hovered).
          const lineOpacityNow: Record<string, number | null> = {};
          const unitPx: Record<string, number> = {};
          for (const [n, d] of levels.current) {
            unitPx[n] = Math.round(((d.span * 512 * 2 ** z) / 360) * 10) / 10;
            try {
              const v = (m.getLayer(lineOf(n)) as unknown as { paint: { get(k: string): { evaluate?: (f: unknown, s: unknown) => number } | number } }).paint.get("line-opacity");
              lineOpacityNow[n] = typeof v === "number" ? v : v.evaluate ? v.evaluate({ type: 2, properties: {} }, {}) : null;
            } catch {
              lineOpacityNow[n] = null;
            }
          }
          // The basemap's land cover and labels, as the map now has them.
          const basemapPaint = order.flatMap((id) => {
            const l = m.getLayer(id) as unknown as { type: string; sourceLayer?: string } | undefined;
            const sl = l?.sourceLayer;
            if (!l || !sl || !["landcover", "landuse", "place", "water_name"].includes(sl)) return [];
            const get = (k: string) => { try { return m.getPaintProperty(id, k as never) ?? null; } catch { return null; } };
            return [{
              id, type: l.type, sourceLayer: sl,
              visible: m.getLayoutProperty(id, "visibility") !== "none",
              color: l.type === "fill" ? get("fill-color") : get("text-color"),
              halo: l.type === "symbol" ? get("text-halo-color") : null,
              transform: l.type === "symbol" ? m.getLayoutProperty(id, "text-transform") ?? null : null,
            }];
          });
          const deckLayers = ((overlay as unknown as { _deck?: { layerManager?: { getLayers(): { id: string; props: { visible: boolean }; internalState?: object }[] } } })._deck?.layerManager?.getLayers()) ?? [];
          const cellsLayer = deckLayers.find((l) => l.id === "cells");
          return {
            zoom: z, lat: c.lat, lng: c.lng,
            level: cur.level, layers,
            contextLevels: cur.context.map((x) => ({ level: x.level, features: x.geometry.features.length })),
            unitFeatures: cur.geometry?.features.length ?? 0,
            levelsGiven: [...levels.current.keys()],
            hiddenBasemapLayers: applied.current?.hidden ?? [],
            basemap: applied.current ? { theme: applied.current.theme, kind: applied.current.kind } : null,
            basemapPaint,
            lineOpacity: lineOpacityNow,
            medianUnitPx: unitPx,
            cells: { mounted: !!cellsLayer, visible: !!cellsLayer?.props.visible, token: tokenOf(cellsLayer?.internalState) },
            cellWidthPx: cellWidthPx(cur.project.grid.h3_res, z, c.lat),
            ring: ringShown.current,
          };
        },
        cellAt([x, y]) {
          const g = latest.current.grid;
          const info = overlay.pickObject({ x, y, radius: 1, layerIds: ["cells"] });
          return g && info && info.index >= 0 ? g.cells[info.index] ?? null : null;
        },
        unitAt([x, y]) {
          const n = shownLevel.current;
          if (n === null || !m.getLayer(fillOf(n))) return null;
          const f = m.queryRenderedFeatures([x, y], { layers: [fillOf(n)] })[0];
          return f ? String(f.properties?.unit_id) : null;
        },
        renderCount() {
          return renders.current;
        },
        visibleLevel() {
          return { units: shownUnits(), cells: cellsShown.current };
        },
        inside(points) {
          const n = shownLevel.current;
          if (n === null || !m.getLayer(fillOf(n))) return points.map(() => false);
          return points.map(([x, y]) => m.queryRenderedFeatures([x, y], { layers: [fillOf(n)] }).length > 0);
        },
        underFinger([x, y]) {
          return tapUnit(x, y);
        },
        toLngLat(points) {
          return points.map(([x, y]) => {
            const ll = m.unproject([x, y]);
            return [ll.lng, ll.lat];
          });
        },
        toPoint(lngLats) {
          return lngLats.map(([lng, lat]) => {
            const pt = m.project([lng, lat]);
            return [pt.x, pt.y];
          });
        },
        probeStart(points) {
          if (probe) m.off("render", probe.fn);
          const frames: number[] = [];
          const fn = () => {
            if (cellsShown.current) {
              frames.push(points.length);
              return;
            }
            const n = shownLevel.current;
            if (n === null || !m.getLayer(fillOf(n))) {
              frames.push(0);
              return;
            }
            frames.push(points.filter(([x, y]) => m.queryRenderedFeatures([x, y], { layers: [fillOf(n)] }).length > 0).length);
          };
          probe = { frames, fn };
          m.on("render", fn);
        },
        probeStop() {
          if (!probe) return [];
          m.off("render", probe.fn);
          const f = probe.frames;
          probe = null;
          return f;
        },
      };

      cleanup = () => {
        el.removeEventListener("pointerdown", notePointer, true);
        el.removeEventListener("touchstart", noteTouch, true);
        el.removeEventListener("touchend", noteTouch, true);
        el.removeEventListener("mousemove", dropTouchMouse, true);
        delete w.__anoraMapDebug;
        m.remove();
      };
    };

    const theme = latest.current.theme;
    const cached = styleCache[theme];
    if (cached !== undefined) {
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
      delete w.__anoraMapIdle;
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
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // A theme switch: edit the basemap in place. (The app sets the theme on the document in a layout
  // effect, before this effect runs; the colours are read from the document a microtask later.)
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
  }, [p.theme]);

  // The levels' data, and which level (and which context) is shown.
  useEffect(() => {
    const map = mapRef.current;
    if (map) syncFrame(map);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [p.allGeometry, p.geometry, p.context, p.level]);

  // The selected unit's outline, and the ring when it is small.
  useEffect(() => {
    const map = mapRef.current;
    if (map && styleReady.current) syncSelection(map);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [unitSelected, unitSelectedLevel, cellSelected, p.level]);

  // Hexagons, inserted under the basemap's place labels. The cells layer stays mounted once built
  // (hidden away from the hexagons), so coming back costs no tessellation; with the grid in hand
  // before the first visit, it is built in idle time.
  useEffect(() => {
    if (!p.grid || isHex || prebuild) return;
    return whenIdle(() => setPrebuild(true));
  }, [p.grid, isHex, prebuild]);
  const keepCells = useRef(false);
  if (isHex && p.grid) keepCells.current = true;
  const mountCells = !!p.grid && (isHex || prebuild || keepCells.current);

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
        overlay.setProps({ layers: [] });
        cellsFor.current = null;
        cellsShown.current = false;
        changeSeq.current++;
      }
      return;
    }
    // The cells' tint: a little stronger than a unit's fill, since there are no outlines to carry
    // the area at country zoom (light 0.12, dark 0.24).
    const op = cssNum("--map-fill-opacity", 0.07);
    const fill = rgb("--map-fill", Math.round(255 * Math.min(0.24, Math.max(op * 1.5, 0.12))));
    const line = rgb("--map-line", lineAlpha);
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
        getFillColor: fill,
        getLineColor: line,
        lineWidthUnits: "pixels",
        getLineWidth: 1,
        pickable: true,
        autoHighlight: true,
        highlightColor: rgb("--map-fill", 150),
        updateTriggers: { getFillColor: [styleVersion], getLineColor: [styleVersion, lineAlpha] },
        onHover: (info: PickingInfo<number>) => {
          const cur = latest.current;
          if (cur.level !== "hexagons") return;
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
        getLineColor: rgb("--map-select-casing", 255),
        lineWidthUnits: "pixels", getLineWidth: selCasingW,
        updateTriggers: { getLineColor: [styleVersion], getLineWidth: selCasingW },
      }),
      new H3HexagonLayer<string>({
        id: "cell-selected",
        visible: isHex,
        data: selected,
        getHexagon: (d) => d,
        extruded: false, filled: false, stroked: true,
        getLineColor: rgb("--map-select", 255),
        lineWidthUnits: "pixels", getLineWidth: selLineW,
        updateTriggers: { getLineColor: [styleVersion], getLineWidth: selLineW },
      }),
    ];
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
