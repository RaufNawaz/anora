// The basemap, as MapView uses it.
//
// By default the basemap is bundled with Anora (decision 11): Natural Earth's land, lakes and ice at
// 1:50m, three GeoJSON files served by Anora itself from /basemap/ (web/public/basemap, pinned in its
// SOURCE.md), drawn in the theme's --map-* tokens with no names, so the default map asks no other
// computer for anything (`bundledParts`). "None" in Settings, or the bundled files missing, draws the
// plain map (`plainParts`): a faint graticule and the coast in heavier ink on the land colour, with
// "Basemap: none" in the map's footer (MapView's attribution strip), never a pill.
//
// OpenFreeMap (Positron in the light theme, Dark in the dark theme; no key) is an opt-in in Settings
// ("basemapSource"), because every tile request shows tiles.openfreemap.org the area on screen. Only
// when it is chosen are its styles fetched, each with a time limit. The map is built on the theme's
// style if it arrives within STYLE_WAIT_MS, else on the bundled basemap, and OpenFreeMap is put in
// later. If a style cannot be fetched the map stays on the bundled basemap and says so in the footer. The fetched
// style is edited before use (see `restrain`): roads, buildings, airports and every border the
// basemap draws are hidden, country names are faded, and both styles' land, water, land cover and
// labels take the theme's colours (the --map-* tokens), so the frame is the strongest thing on the map.
//
// The basemap is never replaced with setStyle: that would discard the frame's sources and parse
// every level's GeoJSON again, leaving no frame on screen meanwhile. A theme switch (or the late
// arrival of the basemap) edits the basemap's own layers in place (`applyBasemap`); the two
// styles share their sources, sprite and glyphs, so the tiles stay and the frame is never touched.
import type { LayerSpecification, Map as MlMap, SourceSpecification, StyleSpecification } from "maplibre-gl";
import type { Theme } from "./theme";
import { shown } from "./settingsStore";
import { countRequest, pagePermitsOpenFreeMap } from "./ledger";

/** Where the basemap comes from: bundled with Anora (the default), OpenFreeMap (an opt-in), or none (the plain map). */
export type BasemapSource = "bundled" | "openfreemap" | "none";
/** The basemap the person chose in Settings (in safe mode, the bundled one). */
export function chosenSource(): BasemapSource {
  return shown().basemapSource;
}

/** OpenFreeMap's style per theme: fetched once each by loadBasemap. */
export const BASEMAP_URLS: Record<Theme, string> = {
  light: "https://tiles.openfreemap.org/styles/positron",
  dark: "https://tiles.openfreemap.org/styles/dark",
};
// The required attribution, "OpenFreeMap © OpenMapTiles Data from OpenStreetMap", comes with the
// basemap's own tile source (its TileJSON), so the attribution control shows it beside the
// boundaries' credit; verify.cjs checks the text is there, once, whenever the basemap loaded.
export const BASEMAP_SOURCE = "openmaptiles";
const STYLE_TIMEOUT_MS = 8000;
/** The map waits this long (from this module's load) for the basemap style before it starts on
 * the bundled basemap. */
export const STYLE_WAIT_MS = 1000;

/** The invisible layers MapView's frame goes between: the basemap's land, water and borders go
 * under M_BOTTOM, its place labels between MapView's ANCHOR and M_TOP. */
export const M_BOTTOM = "anora-bottom";
export const M_TOP = "anora-top";

/** This module's load time: STYLE_WAIT_MS counts from it. */
export const MODULE_T0 = performance.now();
/** Each theme's style once fetched, or "failed", for a synchronous look before the map starts. */
export const styleCache: Partial<Record<Theme, StyleSpecification | "failed">> = {};
const styleRequests: Partial<Record<Theme, Promise<StyleSpecification | null>>> = {};

/** A theme's basemap style, or null after a failure or the 8 s limit; one request per theme at a time. */
export function loadBasemap(theme: Theme): Promise<StyleSpecification | null> {
  const asked = styleRequests[theme];
  if (asked) return asked;
  const req = (async () => {
    // Until the page knows its Content-Security-Policy allows the host, nothing is asked; when it does not, a failure,
    // as if it could not be reached, without asking (ledger.ts reloads the page once the server permits it).
    if (!(await pagePermitsOpenFreeMap())) {
      styleCache[theme] = "failed";
      return null;
    }
    const ctl = new AbortController();
    const timer = window.setTimeout(() => ctl.abort(), STYLE_TIMEOUT_MS);
    try {
      const r = await fetch(countRequest(BASEMAP_URLS[theme]).url, { signal: ctl.signal });
      if (!r.ok) throw new Error(String(r.status));
      const style = (await r.json()) as StyleSpecification;
      styleCache[theme] = style;
      return style;
    } catch {
      styleCache[theme] = "failed";
      // Forgotten, so the next ask (a theme switch, coming back online) fetches again.
      delete styleRequests[theme];
      return null;
    } finally {
      window.clearTimeout(timer);
    }
  })();
  styleRequests[theme] = req;
  return req;
}

// When OpenFreeMap is chosen, both styles now: the first is needed before the map can draw, the
// other on a theme switch. Otherwise nothing is fetched.
if (chosenSource() === "openfreemap") for (const t of ["light", "dark"] as const) loadBasemap(t);

/** Positron's layer for the names of seas and lakes, also given to the dark style. */
const WATER_POINT_LABEL = "water_name_point_label";

/** Every border the basemap draws ("boundary") is hidden, in both themes: the frame draws its own
 * outline, and the basemap's choice of which lines are countries' borders is a position the app
 * does not take (the dark style drew OSM's claimed and disputed lines that Positron hides). */
const HIDDEN_SOURCE_LAYERS = new Set(["transportation", "transportation_name", "aeroway", "aerodrome_label", "building", "boundary"]);

function sourceLayer(l: LayerSpecification): string | undefined {
  return "source-layer" in l ? l["source-layer"] : undefined;
}

/** The first symbol layer drawing the `place` source-layer (city, state and country names). */
function firstPlaceLabel(layers: LayerSpecification[]): string | undefined {
  return layers.find((l) => l.type === "symbol" && sourceLayer(l) === "place")?.id;
}

/** An invisible layer that only marks a place in the layer order (M_BOTTOM, M_TOP, ANCHOR). */
export function marker(id: string): LayerSpecification {
  return { id, type: "background", layout: { visibility: "none" }, paint: {} };
}

/** A basemap as the map uses it: its layers split at the place labels, which go above the frame's
 * fill and the hexagons, and everything else, which goes under them. */
export interface BasemapParts {
  kind: "style" | "bundled" | "plain";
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
export function restrain(raw: StyleSpecification, theme: Theme): BasemapParts {
  const style = structuredClone(raw);
  const hidden: string[] = [];
  const land = cssVar("--map-plain");
  for (const layer of style.layers) {
    const sl = sourceLayer(layer);
    const hide = (sl !== undefined && HIDDEN_SOURCE_LAYERS.has(sl)) || /state|disputed/.test(layer.id);
    if (hide) {
      setLayout(layer, { visibility: "none" });
      hidden.push(layer.id);
      continue;
    }
    if (layer.type === "symbol" && sl === "place" && /country/.test(layer.id)) {
      setPaint(layer, { "text-opacity": 0.55 });
    }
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
  if (!style.layers.some((l) => l.id === WATER_POINT_LABEL)) {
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

/** The bundled Natural Earth files, served by Anora itself (web/public/basemap). */
const BUNDLED = ["land", "lakes", "ice"] as const;
/** Natural Earth is public domain; the credit is shown all the same, as the attribution line. */
export const BUNDLED_CREDIT = "Natural Earth";

/** The basemap bundled with Anora: water as the background, then land, ice and lakes from Natural
 * Earth, each in its --map-* token; no labels, so no font is needed. */
export function bundledParts(theme: Theme): BasemapParts {
  const sources: Record<string, SourceSpecification> = {};
  for (const name of BUNDLED) {
    // An absolute address: MapLibre's worker resolves a relative one against its own (blob) URL.
    const data = new URL(`basemap/${name}.geojson`, document.baseURI).href;
    sources[`anora-ne-${name}`] = name === "land" ? { type: "geojson", data, attribution: BUNDLED_CREDIT } : { type: "geojson", data };
  }
  const fill = (name: (typeof BUNDLED)[number], token: string, fallback: string): LayerSpecification => (
    { id: `anora-ne-${name}`, type: "fill", source: `anora-ne-${name}`, paint: { "fill-color": cssVar(token) || fallback } });
  return {
    kind: "bundled", theme, sources, hidden: [], above: [],
    below: [
      { id: "anora-ne-water", type: "background", paint: { "background-color": cssVar("--map-water") || "#d6dde6" } },
      fill("land", "--map-plain", "#f3f4f6"), fill("ice", "--map-ice", "#fafbfc"), fill("lakes", "--map-water", "#d6dde6"),
    ],
  };
}

/** Meridians and parallels every 10 degrees (straight lines in Web Mercator), for the plain map. */
function graticule(): GeoJSON.FeatureCollection {
  const line = (coordinates: [number, number][]): GeoJSON.Feature => ({ type: "Feature", properties: {}, geometry: { type: "LineString", coordinates } });
  const features: GeoJSON.Feature[] = [];
  for (let x = -180; x <= 180; x += 10) features.push(line([[x, -80], [x, 0], [x, 80]]));
  for (let y = -80; y <= 80; y += 10) features.push(line([[-180, y], [-90, y], [0, y], [90, y], [180, y]]));
  return { type: "FeatureCollection", features };
}

/** The plain map, when no basemap draws ("None" chosen, or the bundled files missing): the land colour
 * as the background, a faint graticule, and the coast (the outline of the bundled land) in heavier ink,
 * unless the bundled files are missing (`coast` false: then neither drawn nor credited). */
export function plainParts(theme: Theme, coast = true): BasemapParts {
  const ink = cssVar("--map-line") || "#2a2f37";
  const parts: BasemapParts = {
    kind: "plain", theme, hidden: [], above: [],
    sources: { "anora-graticule": { type: "geojson", data: graticule() } },
    below: [
      { id: "anora-plain", type: "background", paint: { "background-color": cssVar("--map-plain") || "#f3f4f6" } },
      { id: "anora-graticule", type: "line", source: "anora-graticule", paint: { "line-color": ink, "line-width": 0.5, "line-opacity": 0.15 } },
    ],
  };
  if (coast) {
    parts.sources["anora-ne-land"] = bundledParts(theme).sources["anora-ne-land"]!;
    parts.below.push({ id: "anora-coast", type: "line", source: "anora-ne-land", paint: { "line-color": ink, "line-width": 1.2, "line-opacity": 0.7 } });
  }
  return parts;
}

/** Two layer specs can be turned into each other by setting paint and layout properties. */
function sameShape(a: LayerSpecification, b: LayerSpecification): boolean {
  const keys = ["type", "source", "source-layer", "minzoom", "maxzoom", "filter"] as const;
  return keys.every((k) => JSON.stringify((a as Record<string, unknown>)[k]) === JSON.stringify((b as Record<string, unknown>)[k]));
}

/** Replace the basemap's layers (and, coming from the other kind, add its sources, sprite and
 * glyphs) without touching the frame's sources or layers. A layer the two basemaps share is
 * edited in place, so its tiles keep drawing; the others are removed or added. */
export function applyBasemap(map: MlMap, from: BasemapParts, to: BasemapParts) {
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

/** A CSS custom property's value as the page's current theme sets it (the map paints in plain colours). */
export function cssVar(name: string): string {
  return getComputedStyle(document.documentElement).getPropertyValue(name).trim();
}
