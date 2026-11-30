// The map: MapLibre draws the basemap and the admin outlines; deck.gl draws the hexagons.
//
// The basemap is OpenFreeMap (Positron in the light theme, Dark in the dark theme; no key). Its
// style is fetched first with a time limit: if that fails the map runs on a plain background in
// the theme's colour, and everything else still works, because the frame comes from the local
// server and nothing else needs the network.
import { useEffect, useImperativeHandle, useMemo, useRef, type Ref } from "react";
import {
  AttributionControl,
  Map as MlMap,
  NavigationControl,
  setWorkerUrl,
  type FilterSpecification,
  type GeoJSONSource,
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
// string; verify.cjs checks the text is there whenever the basemap loaded.
const BASEMAP_SOURCE = "openmaptiles";
const STYLE_TIMEOUT_MS = 8000;

const SRC_UNITS = "anora-units";
const SRC_CONTEXT = "anora-context";
const L_FILL = "anora-fill";
const L_LINE = "anora-line";
const L_SEL_CASING = "anora-sel-casing";
const L_SEL = "anora-sel";
const L_CONTEXT = "anora-context-line";
const EMPTY: GeoJSON.FeatureCollection = { type: "FeatureCollection", features: [] };

export interface MapHandle {
  fitBounds(b: BBox, padding: { top: number; right: number; bottom: number; left: number }): void;
  focus(): void;
}

interface Props {
  handle: Ref<MapHandle>;
  project: Project;
  theme: Theme;
  level: LevelKey;
  geometry: UnitFeatureCollection | null;
  context: UnitFeatureCollection | null;
  grid: Grid | null;
  selection: Selection;
  initialView: { center?: [number, number]; zoom?: number };
  levelName: (level: number) => string;
  cellLabel: (index: number) => string;
  onHover: (h: HoverInfo | null) => void;
  onSelect: (s: Selection) => void;
  onView: (center: [number, number], zoom: number) => void;
  onBasemap: (s: BasemapStatus) => void;
}

setWorkerUrl(maplibreWorkerUrl);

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

function cssVar(name: string): string {
  return getComputedStyle(document.documentElement).getPropertyValue(name).trim();
}

function cssNum(name: string, fallback: number): number {
  const v = Number(cssVar(name));
  return Number.isFinite(v) ? v : fallback;
}

function rgb(name: string, alpha: number): [number, number, number, number] {
  const hex = cssVar(name).replace("#", "");
  const full = hex.length === 3 ? hex.split("").map((c) => c + c).join("") : hex;
  const n = parseInt(full, 16);
  if (!Number.isFinite(n) || full.length !== 6) return [128, 128, 128, alpha];
  return [(n >> 16) & 255, (n >> 8) & 255, n & 255, alpha];
}

function plainStyle(): StyleSpecification {
  return {
    version: 8,
    sources: {},
    layers: [{ id: "plain", type: "background", paint: { "background-color": cssVar("--map-plain") || "#eeeae0" } }],
  };
}

function selectedFilter(id: string | null): FilterSpecification {
  return ["==", ["get", "unit_id"], id ?? "\u0000none"];
}

export default function MapView(p: Props) {
  const container = useRef<HTMLDivElement>(null);
  const mapRef = useRef<MlMap | null>(null);
  const overlayRef = useRef<MapboxOverlay | null>(null);
  const attributionRef = useRef<AttributionControl | null>(null);
  const hovered = useRef<string | number | null>(null);
  const latest = useRef(p);
  latest.current = p;

  const unitSelected = p.selection?.kind === "unit" ? p.selection.id : null;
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
    focus() {
      mapRef.current?.getCanvas().focus();
    },
  }), []);

  // Draw (or re-draw after a style change) the frame's own sources and layers.
  function addOverlay(map: MlMap) {
    const cur = latest.current;
    const hex = cur.level === "hexagons";
    if (!map.getSource(SRC_UNITS)) {
      map.addSource(SRC_UNITS, { type: "geojson", data: (cur.geometry ?? EMPTY) as GeoJSON.FeatureCollection, promoteId: "unit_id" });
    }
    if (!map.getSource(SRC_CONTEXT)) {
      map.addSource(SRC_CONTEXT, { type: "geojson", data: (cur.context ?? EMPTY) as GeoJSON.FeatureCollection });
    }
    const vis = (on: boolean) => (on ? "visible" : "none") as "visible" | "none";
    const lineColor = cssVar("--map-line");
    const lineOpacity = cssNum("--map-line-opacity", 0.6);
    const sel = cur.selection?.kind === "unit" ? cur.selection.id : null;
    const outlineWidth = cur.level === 0 ? 1.6 : 0.9;
    for (const id of [L_FILL, L_LINE, L_SEL_CASING, L_SEL, L_CONTEXT]) {
      if (map.getLayer(id)) map.removeLayer(id);
    }
    map.addLayer({
      id: L_FILL, type: "fill", source: SRC_UNITS, layout: { visibility: vis(!hex) },
      paint: {
        "fill-color": cssVar("--map-fill"),
        "fill-opacity": ["case", ["boolean", ["feature-state", "hover"], false],
          cssNum("--map-fill-hover-opacity", 0.2), cssNum("--map-fill-opacity", 0.07)],
      },
    });
    map.addLayer({
      id: L_LINE, type: "line", source: SRC_UNITS, layout: { visibility: vis(!hex), "line-join": "round" },
      paint: {
        "line-color": lineColor,
        "line-opacity": ["case", ["boolean", ["feature-state", "hover"], false], 1, lineOpacity],
        "line-width": ["case", ["boolean", ["feature-state", "hover"], false], outlineWidth + 1, outlineWidth],
      },
    });
    map.addLayer({
      id: L_SEL_CASING, type: "line", source: SRC_UNITS, filter: selectedFilter(sel),
      layout: { visibility: vis(!hex), "line-join": "round" },
      paint: { "line-color": cssVar("--map-select-casing"), "line-width": 5.5 },
    });
    map.addLayer({
      id: L_SEL, type: "line", source: SRC_UNITS, filter: selectedFilter(sel),
      layout: { visibility: vis(!hex), "line-join": "round" },
      paint: { "line-color": cssVar("--map-select"), "line-width": 2.5 },
    });
    map.addLayer({
      id: L_CONTEXT, type: "line", source: SRC_CONTEXT, layout: { visibility: vis(hex), "line-join": "round" },
      paint: { "line-color": lineColor, "line-opacity": 0.7, "line-width": 1.2 },
    });
    hovered.current = null;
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
    const overlay = new MapboxOverlay({ interleaved: false, layers: [] });
    map.addControl(overlay);
    overlayRef.current = overlay;
    mapRef.current = map;

    let tileSeen = false;
    map.on("style.load", () => addOverlay(map));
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
    map.on("click", L_FILL, (e: MapLayerMouseEvent) => {
      const f = e.features?.[0];
      const cur = latest.current;
      if (!f || typeof cur.level !== "number") return;
      cur.onSelect({ kind: "unit", id: String(f.properties?.unit_id), level: cur.level });
    });

    return () => {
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
    loadBasemap(p.theme).then((style) => {
      if (cancelled || !mapRef.current) return;
      if (attributionRef.current) {
        map.removeControl(attributionRef.current);
        attributionRef.current = null;
      }
      if (style) {
        map.setStyle(style, { diff: false });
        const attribution = new AttributionControl({ compact: true });
        map.addControl(attribution, "bottom-left");
        attributionRef.current = attribution;
      } else {
        map.setStyle(plainStyle(), { diff: false });
        p.onBasemap("unavailable");
      }
    });
    return () => {
      cancelled = true;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [p.theme]);

  // The level's geometry and the hexagon-mode context lines.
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
    (map.getSource(SRC_CONTEXT) as GeoJSONSource).setData((p.context ?? EMPTY) as GeoJSON.FeatureCollection);
    const vis = (on: boolean) => (on ? "visible" : "none");
    for (const id of [L_FILL, L_LINE, L_SEL_CASING, L_SEL]) map.setLayoutProperty(id, "visibility", vis(!isHex));
    map.setLayoutProperty(L_CONTEXT, "visibility", vis(isHex));
    const w = p.level === 0 ? 1.6 : 0.9;
    map.setPaintProperty(L_LINE, "line-width", ["case", ["boolean", ["feature-state", "hover"], false], w + 1, w]);
  }, [p.geometry, p.context, isHex, p.level]);

  // The selected unit's outline.
  useEffect(() => {
    const map = mapRef.current;
    if (!map || !map.getLayer(L_SEL)) return;
    map.setFilter(L_SEL, selectedFilter(unitSelected));
    map.setFilter(L_SEL_CASING, selectedFilter(unitSelected));
  }, [unitSelected]);

  // Hexagons.
  const indices = useMemo(() => (p.grid ? p.grid.cells.map((_, i) => i) : []), [p.grid]);
  useEffect(() => {
    const overlay = overlayRef.current;
    if (!overlay) return;
    const grid = p.grid;
    if (!isHex || !grid) {
      overlay.setProps({ layers: [] });
      return;
    }
    const fill = rgb("--map-fill", Math.round(255 * Math.max(cssNum("--map-fill-opacity", 0.07) * 2.5, 0.15)));
    const line = rgb("--map-line", 110);
    const layers = [
      new H3HexagonLayer<number>({
        id: "cells",
        data: indices,
        getHexagon: (i) => grid.cells[i] ?? "",
        extruded: false,
        filled: true,
        stroked: true,
        getFillColor: fill,
        getLineColor: line,
        lineWidthUnits: "pixels",
        getLineWidth: 0.6,
        pickable: true,
        autoHighlight: true,
        highlightColor: rgb("--map-fill", 150),
        updateTriggers: { getFillColor: p.theme, getLineColor: p.theme },
        onHover: (info: PickingInfo<number>) => {
          const cur = latest.current;
          if (info.index >= 0) {
            cur.onHover({ x: info.x, y: info.y, title: grid.cells[info.index] ?? "", subtitle: cur.cellLabel(info.index) });
          } else {
            cur.onHover(null);
          }
        },
        onClick: (info: PickingInfo<number>) => {
          const id = info.index >= 0 ? grid.cells[info.index] : undefined;
          if (id) latest.current.onSelect({ kind: "cell", id });
        },
      }),
      new H3HexagonLayer<string>({
        id: "cell-selected-casing",
        data: cellSelected ? [cellSelected] : [],
        getHexagon: (d) => d,
        extruded: false, filled: false, stroked: true,
        getLineColor: rgb("--map-select-casing", 255),
        lineWidthUnits: "pixels", getLineWidth: 5.5,
        updateTriggers: { getLineColor: p.theme },
      }),
      new H3HexagonLayer<string>({
        id: "cell-selected",
        data: cellSelected ? [cellSelected] : [],
        getHexagon: (d) => d,
        extruded: false, filled: false, stroked: true,
        getLineColor: rgb("--map-select", 255),
        lineWidthUnits: "pixels", getLineWidth: 2.5,
        updateTriggers: { getLineColor: p.theme },
      }),
    ];
    overlay.setProps({ layers, getCursor: ({ isHovering }) => (isHovering ? "pointer" : "grab") });
  }, [isHex, p.grid, indices, cellSelected, p.theme]);

  return <div ref={container} className="map" />;
}
