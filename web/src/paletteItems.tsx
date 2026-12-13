// What the command palette (Ctrl/Cmd+K) lists: levels, sections and their tabs, map and page actions, columns and places.
import { Blend, Download, FileUp, Grid3x3, Hexagon, ImageDown, Layers, Link2, ListChecks, Map as MapIcon, Moon, Package, Route, Sun, TableProperties } from "lucide-react";
import { logExportUrl, type Dataset, type Project } from "./api";
import type { CjStart } from "./Conjecture";
import { downloadUrl } from "./figure";
import { columnTitle, count, datasetTitle } from "./format";
import type { LevelKey } from "./hash";
import type { ResidualMap } from "./Maps";
import type { PaletteItem } from "./Palette";
import { SECTIONS } from "./sections";

/** What the palette offers: the page's state it names, and the App's actions it runs. */
interface Offer {
  project: Project;
  section: string | null;
  residual: ResidualMap | null;
  figureOpen: boolean;
  exportOpen: boolean;
  checksOpen: boolean;
  checksText: string;
  theme: string;
  hasLayers: boolean;
  /** Why compare two or a composite cannot be had (null: it can). */
  modeWhy: { compare: string | null; composite: string | null };
  datasets: Dataset[] | null;
  /** A unit at every level, built by App when the palette opens. */
  places: PaletteItem[];
  tabText: (lv: LevelKey) => string;
  switchLevel: (lv: LevelKey) => void;
  toggleSection: (id: string) => void;
  openView: (view: string) => void;
  openCj: (start: Omit<CjStart, "n">) => void;
  mapResidual: (r: ResidualMap | null) => void;
  toggleFigure: () => void;
  copyLink: () => void;
  showMode: (mode: "compare" | "composite") => void;
  toggleExport: () => void;
  toggleChecks: () => void;
  toggleTheme: () => void;
  showLayer: (key: string, column: string) => void;
}

export function paletteItems(o: Offer): PaletteItem[] {
  const { project, residual, theme } = o;
  // The palette's actions that belong to a section, listed under its name after its tabs.
  const more: Record<string, PaletteItem[]> = {
    data: [{ id: "do:lines", group: "Data", label: "Add lines", hint: "roads, rivers, rail: density, distance, buffers", icon: <Route size={15} />, run: () => o.openView("add") }],
    test: [
      { id: "do:every", group: "Test", label: "Run the test at every unit", hint: "the test shown, or the latest", icon: <Grid3x3 size={15} />, run: () => o.openCj({ view: "result", action: "every" }) },
      residual
        ? { id: "do:resid", group: "Test", label: "Remove the residual map", hint: `test #${residual.id}`, icon: <MapIcon size={15} />, run: () => o.mapResidual(null) }
        : { id: "do:resid", group: "Test", label: "Residual map", hint: "of the test shown, or the latest", icon: <MapIcon size={15} />, run: () => o.openCj({ view: "result", action: "residual" }) },
      { id: "do:rerun", group: "Test", label: "Re-run a JSON file", hint: "a specification, a list or an export", icon: <FileUp size={15} />, run: () => o.openCj({ view: "log", action: "rerun" }) },
      { id: "do:log-csv", group: "Test", label: "Export the log as CSV", icon: <Download size={15} />, run: () => downloadUrl(logExportUrl("csv")) },
      { id: "do:log-md", group: "Test", label: "Export the log as Markdown", icon: <Download size={15} />, run: () => downloadUrl(logExportUrl("md")) },
      { id: "do:log-json", group: "Test", label: "Export the log as JSON", icon: <Download size={15} />, run: () => downloadUrl(logExportUrl("json")) },
    ],
  };
  return [
    ...project.levels.map((l) => ({
      id: `level:${l.level}`, group: "Levels", label: o.tabText(l.level), hint: l.level ? `${count(l.n_units)}` : undefined,
      icon: <Layers size={15} />, run: () => o.switchLevel(l.level),
    })),
    { id: "level:hexagons", group: "Levels", label: "Hexagons", hint: count(project.grid.n_cells), icon: <Hexagon size={15} />, run: () => o.switchLevel("hexagons") },
    ...SECTIONS.flatMap((x) => [
      { id: `section:${x.id}`, group: x.label, label: o.section === x.id ? `Close ${x.label}` : x.label, hint: x.hint,
        icon: <x.icon size={15} />, run: () => o.toggleSection(x.id) },
      ...(x.tabs ?? []).map((t) => ({ id: `tab:${t.id}`, group: x.label, label: t.label, hint: t.hint, icon: <x.icon size={15} />, run: () => o.openView(t.id) })),
      ...(more[x.id] ?? []),
    ]),
    { id: "do:figure", group: "Maps", label: o.figureOpen ? "Close the figure sheet" : "Export the map as a figure", hint: "PNG at 300 dpi, SVG or PDF", icon: <ImageDown size={15} />, run: o.toggleFigure },
    { id: "do:link", group: "Maps", label: "Copy a link to this map", hint: "the level, view, selection, data and open section", icon: <Link2 size={15} />, run: o.copyLink },
    ...(o.hasLayers ? [
      { id: "do:compare", group: "Maps", label: "Compare two columns", hint: o.modeWhy.compare ?? "tertiles of each, 3 × 3 classes", icon: <Blend size={15} />, run: () => o.showMode("compare") },
      { id: "do:composite", group: "Maps", label: "Composite of columns", hint: o.modeWhy.composite ?? "mean percentile rank", icon: <Blend size={15} />, run: () => o.showMode("composite") },
    ] : []),
    { id: "do:export", group: "Actions", label: o.exportOpen ? "Close the export sheet" : "Export a replication package", icon: <Package size={15} />, run: o.toggleExport },
    { id: "do:checks", group: "Actions", label: o.checksOpen ? "Close the frame checks" : "Frame checks", hint: o.checksText, icon: <ListChecks size={15} />, run: o.toggleChecks },
    { id: "do:theme", group: "Actions", label: theme === "dark" ? "Use the light theme" : "Use the dark theme", icon: theme === "dark" ? <Sun size={15} /> : <Moon size={15} />, run: o.toggleTheme },
    ...(o.datasets ?? []).filter((d) => d.layer).flatMap((d) => d.columns.map((c) => ({
      id: `col:${d.key}:${c.name}`, group: "Data on the map", label: columnTitle(c, c.name), hint: datasetTitle(d),
      icon: <TableProperties size={15} />, run: () => o.showLayer(d.key, c.name),
    }))),
    ...o.places,
  ];
}
