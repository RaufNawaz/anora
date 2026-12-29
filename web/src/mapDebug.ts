// Test hooks for web/scripts/verify.cjs, put on window by MapView.
import type { Map as MlMap } from "maplibre-gl";
import type { MapboxOverlay } from "@deck.gl/mapbox";
import type { Grid, Project, UnitFeatureCollection } from "./api";
import type { LevelKey } from "./hash";
import type { Choropleth, ContextLevel } from "./MapView";
import type { BasemapParts } from "./basemap";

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
    /** The hexagons layer's hover events since the map was made; the last one's point (CSS pixels in the map's canvas)
     * and the hexagon it named (null: none). */
    hexHovers(): { count: number; x: number; y: number; title: string | null };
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
    /** The class (0 = lowest) a unit is drawn in, "none" for a hatched unit, null when no
     * dataset is drawn or the unit is not in it. */
    choroplethClassOf(id: string): number | "none" | null;
    /** The shown level's units' boxes on screen ([left, top, right, bottom], CSS pixels in the map), with the map's
     * size: a refit leaves every one inside the map (verify_follow.cjs). */
    unitBoxes(): { width: number; height: number; level: number | null; boxes: { id: string; box: [number, number, number, number] }[] };
  };
}

/** What the hooks read from MapView (getters: its refs change as the map does). */
export interface DebugSource {
  map: MlMap;
  overlay(): MapboxOverlay | null;
  current(): { level: LevelKey; context: ContextLevel[]; geometry: UnitFeatureCollection | null; grid: Grid | null; project: Project };
  levels(): Map<number, { span: number; boxes: Map<string, [number, number, number, number]> }>;
  shownLevel(): number | null;
  cellsShown(): boolean;
  ringShown(): boolean;
  basemap(): BasemapParts | null;
  renders(): number;
  hexHovers(): { count: number; x: number; y: number; title: string | null };
  fillOf(n: number): string;
  lineOf(n: number): string;
  cellWidthPx(res: number, zoom: number, lat: number): number;
  underFinger(x: number, y: number): { zoom: boolean; id: string | null; units: number };
  choropleth(): Choropleth | null;
  noDataOf(n: number): string;
}

/** The hooks are installed only for a page opened with ?debug or driven by automation (Playwright sets
 * navigator.webdriver), so an ordinary session never carries them (council of 1 December 2026, item 25). */
export const HOOKS = typeof window !== "undefined" &&
  (new URLSearchParams(window.location.search).has("debug") || navigator.webdriver === true);

/** window.__anoraMapIdle: true once the frame the props describe is drawn and the map is still;
 * false when the map is gone (unmounted, or never made). Returns the remover. */
export function installMapIdle(map: () => MlMap | null, drawn: () => boolean, gone: () => boolean): () => void {
  if (!HOOKS) return () => {};
  const w = window as unknown as TestHooks;
  w.__anoraMapIdle = () => new Promise<boolean>((resolve) => {
    const step = () => {
      const mm = map();
      if (gone()) resolve(false);
      else if (!mm) window.setTimeout(step, 50);
      else if (drawn() && mm.loaded() && !mm.isMoving()) resolve(true);
      else {
        mm.once("idle", step);
        mm.triggerRepaint();
      }
    };
    step();
  });
  return () => {
    delete w.__anoraMapIdle;
  };
}

/** window.__anoraMapDebug, for the map now made. Returns the remover. */
export function installMapDebug(src: DebugSource): () => void {
  if (!HOOKS) return () => {};
  const w = window as unknown as TestHooks;
  const m = src.map;
  const tokens = new WeakMap<object, number>();
  let nextToken = 1;
  const tokenOf = (o: object | undefined | null) => {
    if (!o) return null;
    if (!tokens.has(o)) tokens.set(o, nextToken++);
    return tokens.get(o)!;
  };
  let probe: { frames: number[]; fn: () => void } | null = null;
  const shownUnits = () => [...src.levels().keys()].filter((n) => m.getLayer(src.fillOf(n)) && m.getLayoutProperty(src.fillOf(n), "visibility") === "visible");
  /** The dataset drawn (null: none): its classes as given and as the map paints them, and the
   * no-data hatch as the map has it. */
  const choroplethState = () => {
    const ch = src.choropleth();
    if (!ch) return null;
    const fill = m.getLayer(src.fillOf(ch.level)) ? m.getPaintProperty(src.fillOf(ch.level), "fill-color") : null;
    const hatch = src.noDataOf(ch.level);
    return {
      level: ch.level,
      palette: ch.palette ?? "data",
      steps: ch.steps,
      counts: ch.units.map((u) => u.length),
      noData: ch.noData.length,
      noDataIds: ch.noData.slice(0, 50),
      // The match expression's colours in class order (MapLibre keeps the expression as given).
      colours: Array.isArray(fill) ? fill.filter((_, i) => i >= 2 && i % 2 === 1 && i < fill.length - 1) : fill,
      fallback: Array.isArray(fill) ? fill[fill.length - 1] : fill,
      hatch: {
        layer: !!m.getLayer(hatch),
        visible: !!m.getLayer(hatch) && m.getLayoutProperty(hatch, "visibility") === "visible",
        pattern: m.getLayer(hatch) ? m.getPaintProperty(hatch, "fill-pattern") ?? null : null,
        image: m.hasImage("anora-hatch"),
      },
    };
  };
  w.__anoraMapDebug = {
    state() {
      const order = m.getLayersOrder();
      const layers = order.map((id) => {
        const l = m.getLayer(id);
        let visible = true;
        try {
          visible = m.getLayoutProperty(id, "visibility") !== "none";
        } catch { /* custom layers have no layout */ }
        return { id, type: l?.type ?? "?", visible, sourceLayer: (l as { sourceLayer?: string } | undefined)?.sourceLayer ?? null };
      });
      const cur = src.current();
      const c = m.getCenter();
      const z = m.getZoom();
      // MapLibre's own evaluation of each level's outline opacity at this zoom (not hovered).
      const lineOpacityNow: Record<string, number | null> = {};
      const unitPx: Record<string, number> = {};
      for (const [n, d] of src.levels()) {
        unitPx[n] = Math.round(((d.span * 512 * 2 ** z) / 360) * 10) / 10;
        try {
          const v = (m.getLayer(src.lineOf(n)) as unknown as { paint: { get(k: string): { evaluate?: (f: unknown, s: unknown) => number } | number } }).paint.get("line-opacity");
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
      const deckLayers = ((src.overlay() as unknown as { _deck?: { layerManager?: { getLayers(): { id: string; props: { visible: boolean }; internalState?: object }[] } } })._deck?.layerManager?.getLayers()) ?? [];
      const cellsLayer = deckLayers.find((l) => l.id === "cells");
      const basemap = src.basemap();
      return {
        zoom: z, lat: c.lat, lng: c.lng,
        level: cur.level, layers,
        contextLevels: cur.context.map((x) => ({ level: x.level, features: x.geometry.features.length })),
        unitFeatures: cur.geometry?.features.length ?? 0,
        levelsGiven: [...src.levels().keys()],
        hiddenBasemapLayers: basemap?.hidden ?? [],
        basemap: basemap ? { theme: basemap.theme, kind: basemap.kind } : null,
        basemapPaint,
        // The bundled basemap's colours, as the map now has them (layer id to colour).
        bundledPaint: basemap?.kind === "bundled"
          ? Object.fromEntries(basemap.below.map((l) => [l.id, m.getPaintProperty(l.id, (l.type === "background" ? "background-color" : "fill-color") as never) ?? null]))
          : null,
        // The plain map's lines, as the map now has them (layer id to colour, width and opacity).
        plainPaint: basemap?.kind === "plain"
          ? Object.fromEntries(basemap.below.filter((l) => l.type === "line").map((l) => [l.id, {
            color: m.getPaintProperty(l.id, "line-color") ?? null, width: m.getPaintProperty(l.id, "line-width") ?? null,
            opacity: m.getPaintProperty(l.id, "line-opacity") ?? null,
          }]))
          : null,
        lineOpacity: lineOpacityNow,
        medianUnitPx: unitPx,
        cells: { mounted: !!cellsLayer, visible: !!cellsLayer?.props.visible, token: tokenOf(cellsLayer?.internalState) },
        cellWidthPx: src.cellWidthPx(cur.project.grid.h3_res, z, c.lat),
        ring: src.ringShown(),
        choropleth: choroplethState(),
        // Each level's plain fill opacity when not hovered, as the map has it: 0 when the units are drawn as outlines.
        plainFill: Object.fromEntries([...src.levels().keys()].filter((n) => m.getLayer(src.fillOf(n))).map((n) => {
          const o = m.getPaintProperty(src.fillOf(n), "fill-opacity");
          return [n, Array.isArray(o) && o[0] === "case" ? o[o.length - 1] : o ?? null];
        })),
      };
    },
    cellAt([x, y]) {
      const g = src.current().grid;
      const info = src.overlay()?.pickObject({ x, y, radius: 1, layerIds: ["cells"] });
      return g && info && info.index >= 0 ? g.cells[info.index] ?? null : null;
    },
    unitAt([x, y]) {
      const n = src.shownLevel();
      if (n === null || !m.getLayer(src.fillOf(n))) return null;
      const f = m.queryRenderedFeatures([x, y], { layers: [src.fillOf(n)] })[0];
      return f ? String(f.properties?.unit_id) : null;
    },
    renderCount() {
      return src.renders();
    },
    hexHovers() {
      return { ...src.hexHovers() };
    },
    visibleLevel() {
      return { units: shownUnits(), cells: src.cellsShown() };
    },
    inside(points) {
      const n = src.shownLevel();
      if (n === null || !m.getLayer(src.fillOf(n))) return points.map(() => false);
      return points.map(([x, y]) => m.queryRenderedFeatures([x, y], { layers: [src.fillOf(n)] }).length > 0);
    },
    underFinger([x, y]) {
      return src.underFinger(x, y);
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
        if (src.cellsShown()) {
          frames.push(points.length);
          return;
        }
        const n = src.shownLevel();
        if (n === null || !m.getLayer(src.fillOf(n))) {
          frames.push(0);
          return;
        }
        frames.push(points.filter(([x, y]) => m.queryRenderedFeatures([x, y], { layers: [src.fillOf(n)] }).length > 0).length);
      };
      probe = { frames, fn };
      m.on("render", fn);
    },
    choroplethClassOf(id) {
      const ch = src.choropleth();
      if (!ch) return null;
      const k = ch.units.findIndex((u) => u.includes(id));
      return k >= 0 ? k : ch.noData.includes(id) ? "none" : null;
    },
    unitBoxes() {
      const n = src.shownLevel();
      const c = m.getCanvas();
      const boxes = n === null ? [] : [...(src.levels().get(n)?.boxes ?? new Map())].map(([id, [w, s, e, nn]]) => {
        const a = m.project([w, nn]);
        const b = m.project([e, s]);
        return { id, box: [a.x, a.y, b.x, b.y] as [number, number, number, number] };
      });
      return { width: c.clientWidth, height: c.clientHeight, level: n, boxes };
    },
    probeStop() {
      if (!probe) return [];
      m.off("render", probe.fn);
      const f = probe.frames;
      probe = null;
      return f;
    },
  };
  return () => {
    delete w.__anoraMapDebug;
  };
}
