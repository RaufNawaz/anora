import { lazy, Suspense, useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState, type FormEvent, type ReactNode } from "react";
import { Blend, Bot, ChartScatter, Check, ClipboardList, CodeXml, Database, Download, FileText, FileUp, Grid3x3, Hexagon, ImageDown, Layers, Link2, ListChecks, Map as MapIcon, MapPin, Maximize2, Moon, Package, Route, ScrollText, Search, Settings, Sigma, Sun, TableProperties, Users, X } from "lucide-react";
import { cellToBoundary, cellToParent, getResolution, isValidCell } from "h3-js";
import { api, logExportUrl, SERVER_DID_NOT_ANSWER, type Analyses, type CheckRow, type Grid, type Project, type UnitCard, type UnitFeatureCollection, type UnitRow } from "./api";
import { aiApi } from "./aiApi";
import { ConjectureSheet, type CjStart, type View } from "./Conjecture";
import { kindsFigureKey, KindsLegend, type KindsMap } from "./Crosswalk";
import { columnTitle, DataPicker, DataSheet, DataValue, Legend, useDataLayer, type DataStart, type DataTab } from "./Data";
import { MapDrop } from "./DropZone";
import { ExportSheet } from "./Export";
import { FollowLine, followKey, notDrawn, stillShown, useRefit, type Follow } from "./Follow";
import { AiPanel } from "./Ai";
import { over, type VectorLevel } from "./figure";
import ChainBadge from "./ChainBadge";
import { FigureSheet, type FigureSource } from "./FigureSheet";
import { defaultKey, multiFigureKey, multiHover, MultiLegend, MultiValue, singleFigureKey, useMulti, type FigureKey } from "./Maps";
import { CLASS_TEXT, ResidualLegend, residualChoropleth, type ResidualMap } from "./ResultExtras";
import { altNames, areaName, capitalise, count, folded, level0Rows, levelLabel, plural, withArticle } from "./format";
import { readHash, sameMap, writeHash, type Col, type LevelKey, type MapKey } from "./hash";
import MapView, { type ContextLevel, type MapHandle } from "./MapView";
import { CellCardView, ChecksPanel, Skeleton, StatusIcon, UnitCardView, summariseChecks, type LineageItem } from "./Panels";
import Palette, { MAC, type PaletteItem } from "./Palette";
import { checkItems, useChecks } from "./checks";
import { Rail, RailHead, type RailMark, type RailReaderItem, type RailSection } from "./Rail";
import { courseTabs, useCourse } from "./Course";
import { safe, setSettings, shown, useSettings } from "./settingsStore";
import { SettingsSheet } from "./Settings";
import { SNAPS, snapHeights, type Snap } from "./sheet";
import Toasts from "./Toasts";
import { UpdatesLine } from "./Updates";
import Tooltip, { type TooltipHandle } from "./Tooltip";
import { prefersReducedMotion, useTheme } from "./theme";
import { cssVar } from "./basemap";
import { toast } from "./Toasts";
import type { BasemapStatus, BBox, HoverInfo, Selection } from "./types";

/** The Code view, with Monaco: loaded the first time it opens, so the map's first paint does not pay for it. */
const CodeSheet = lazy(() => import("./Code"));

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
 * takes seconds. Rauf, 1 December 2026: a notice, not a fallback layer; PLAN_1_0 0.3 (decision of
 * VISION_1_0 Move 5): the hexagons start off and the units are outlines, unless Settings turns them on. */
const SOFTWARE_GL = /swiftshader|llvmpipe|softpipe|basic render/i.test(webglRenderer());
const hexagonsOff = () => SOFTWARE_GL && shown().hexagons !== "on";

/** The boundaries' credit for the map's credit line, on every screenshot: the source and version,
 * and the licence's short name, or that the project records them as not redistributable. */
function boundaryCredit(project: Project, provider: string): string {
  const b = project.boundaries;
  const terms = !b ? "" : !b.redistributable ? ", not for redistribution"
    : `, ${b.licence.match(/\(([^()]+)\)\s*$/)?.[1] ?? b.licence}`;
  return `Boundaries: ${[provider, project.version].filter(Boolean).join(" ")}${terms}`;
}

const PROVIDER_LABEL: Record<string, string> = { gadm: "GADM", ocha: "OCHA COD-AB", local: "local files" };
/** Below this width the sheets dock to the bottom (app.css). */
const NARROW = "(max-width: 719px)";
/** Below this width only one sheet is open at a time: opening one closes the other. */
const SINGLE = "(max-width: 1023px)";
/** How many matches the find box lists when a name is not unique. */
const FIND_LIST_LIMIT = 8;
/** A clicked point kept at least this far (px) from the edge of a sheet that covers the map. */
const REVEAL_MARGIN = 72;
/** The Loading pill shows only after this long (ms) waiting for the pressed level to be drawn, so
 * a level that is drawn at once never flickers it. */
const PILL_DELAY_MS = 150;

function isNarrow(): boolean {
  return window.matchMedia?.(NARROW).matches ?? false;
}

function isSingle(): boolean {
  return window.matchMedia?.(SINGLE).matches ?? false;
}

/** How long the phone's sheet takes to glide to a new height (app.css: --dur-3), else 0. */
function glideMs(): number {
  return isNarrow() && !prefersReducedMotion() ? 280 : 0;
}

/** Run `fn` when the browser is idle (or after a short wait where it cannot say); returns a cancel. */
function whenIdle(fn: () => void): () => void {
  const w = window as unknown as {
    requestIdleCallback?: (cb: () => void, o?: { timeout: number }) => number;
    cancelIdleCallback?: (id: number) => void;
  };
  if (w.requestIdleCallback && w.cancelIdleCallback) {
    const id = w.requestIdleCallback(fn, { timeout: 3000 });
    return () => w.cancelIdleCallback!(id);
  }
  const id = window.setTimeout(fn, 200);
  return () => window.clearTimeout(id);
}

function message(e: unknown): string {
  return e instanceof Error ? e.message : String(e);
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

/** Level and selection, as one comparable key: a change of it is a step in the history. */
function navKey(level: LevelKey | null, s: Selection): string {
  const sel = s === null ? "" : s.kind === "unit" ? `u:${s.level}:${s.id}` : `c:${s.id}`;
  return `${level}|${sel}`;
}

/** What the map draws, as the address writes it ("" before the datasets are known). */
function mapText(m: MapKey | null | undefined): string {
  return m === undefined ? "" : m === null ? "none" : `${m.mode}:${m.cols.map((c) => `${c.key}\u0000${c.column}`).join("\u0001")}`;
}

function sameSelection(a: Selection, b: Selection): boolean {
  return navKey(0, a) === navKey(0, b);
}

/** The rail's sections, top to bottom in the order of a study, AI and Settings apart at the foot (docs/SPEC_NAVIGATION.md).
 * Adding a section is one entry here and its sheet in App's `panels`. A tab's id is its address (`view=`). */
const SECTIONS: Omit<RailSection, "panel" | "mark">[] = [
  {
    id: "data", label: "Data", icon: Database, width: "420px", hint: "the datasets, adding one, boundary years",
    tabs: [
      { id: "home", label: "Study home", hint: "the frame, each dataset's health, the log, stale tests, backups" },
      { id: "datasets", label: "Datasets", hint: "the project's datasets; browse their tables" },
      { id: "add", label: "Add data", hint: "a CSV or Stata file, or lines: roads, rivers, rail" },
      { id: "boundary", label: "Boundary years", hint: "old boundaries, a crosswalk, a table bridged" },
    ],
  },
  { id: "explore", label: "Explore", icon: ChartScatter, width: "720px", host: "cj", hint: "a distribution, or two variables against each other; no test" },
  { id: "plan", label: "Plan", icon: ClipboardList, width: "720px", host: "cj", hint: "the pre-registration plan: draft, seal, run, deviations report, export for OSF" },
  {
    id: "test", label: "Test", icon: Sigma, width: "720px", host: "cj", hint: "test a conjecture; its result, its curve, the analysis log",
    tabs: [
      { id: "test", label: "New test", hint: "write a conjecture and the sign you expect, then run it" },
      { id: "result", label: "Result", hint: "of the test shown, or the latest" },
      { id: "curve", label: "Specification curve", hint: "of the test shown, or the latest" },
      { id: "log", label: "Analysis log", hint: "every test run, in order" },
      { id: "tasks", label: "Tasks", hint: "the course's tasks (a student's project)" },
    ],
  },
  { id: "code", label: "Code", icon: CodeXml, width: "60vw", hint: "the project's files: edit, run, keep the variables a script makes" },
  {
    id: "paper", label: "Paper", icon: FileText, width: "720px", host: "cj", hint: "paper outputs and referee rounds",
    tabs: [
      { id: "paper", label: "Paper outputs", hint: "table, appendix, methods, numbers: LaTeX, Markdown, Word" },
      { id: "rounds", label: "Referee rounds", hint: "requests, the tests that answer them, the response table" },
      { id: "handin", label: "Hand in", hint: "the course's zip, verified before it is handed in (a student's project)" },
      { id: "course", label: "Course", hint: "tasks from logged tests, the students' sheet, Grade by refitting" },
    ],
  },
  { id: "ai", label: "AI", icon: Bot, width: "720px", foot: true, hint: "connect an AI: optional, with your own key" },
  { id: "settings", label: "Settings", icon: Settings, width: "420px", foot: true, hint: "theme, text size, layout, your own CSS" },
];
/** The phone is a reader (decision 12): its bar's items; any other view opens on a larger screen (Rail.tsx). */
const READER: RailReaderItem[] = [
  { id: "result", label: "Result", icon: Sigma, view: "result" },
  { id: "log", label: "Log", icon: ScrollText, view: "log" },
  { id: "map", label: "Map", icon: MapIcon, view: null },
  { id: "review", label: "Review", icon: Users, view: "log" },
  { id: "settings", label: "Settings", icon: Settings, view: "settings", foot: true },
];

/** The section a tab (or a section's own id) belongs to. */
const sectionOfTab = (tab: string) => SECTIONS.find((x) => x.id === tab || x.tabs?.some((t) => t.id === tab));

interface FindOption {
  id: string;
  label: string;
  display: string;
  name: string;
  alts: string[];
}

/** The app shell: project (GET /api/project), map, level switcher, find box, sheets, palette and the address hash. */
export default function App() {
  const [initial] = useState(readHash);
  const [theme, toggleTheme] = useTheme();
  const [project, setProject] = useState<Project | null>(null);
  const [projectError, setProjectError] = useState<string | null>(null);
  const [projectAttempt, setProjectAttempt] = useState(0);
  /** The level asked for (the pressed tab) and the level drawn: the map keeps the previous level
   * until everything the next one needs has arrived. */
  const [level, setLevel] = useState<LevelKey | null>(null);
  useSettings();
  const course = useCourse();
  const hexOff = hexagonsOff();
  const [softwareSeen, setSoftwareSeen] = useState(false);
  const [mapLevel, setMapLevel] = useState<LevelKey | null>(null);
  const [names, setNames] = useState<Record<number, Map<string, UnitRow>>>({});
  const [geometry, setGeometry] = useState<Record<number, UnitFeatureCollection>>({});
  const [geometryErrors, setGeometryErrors] = useState<Record<number, string>>({});
  const [grid, setGrid] = useState<Grid | null>(null);
  const [gridError, setGridError] = useState<string | null>(null);
  /** The level the map last reported drawn (MapView's onDrawn). */
  const [drawn, setDrawn] = useState<LevelKey | null>(null);
  const [pillShown, setPillShown] = useState(false);
  const [selection, setSelection] = useState<Selection>(null);
  const [card, setCard] = useState<UnitCard | null>(null);
  const [cardError, setCardError] = useState<string | null>(null);
  const [cardLoading, setCardLoading] = useState(false);
  const [cardAttempt, setCardAttempt] = useState(0);
  const [checks, setChecks] = useState<CheckRow[] | null>(null);
  const [checksError, setChecksError] = useState<string | null>(null);
  const [checksOpen, setChecksOpen] = useState(false);
  /** The bottom sheet's height on a narrow screen. */
  const [snap, setSnap] = useState<Snap>("half");
  const [basemap, setBasemap] = useState<BasemapStatus>("loading");
  /** The map could not be made (no WebGL): its sentence replaces the Loading pill. */
  const [mapFatal, setMapFatal] = useState<string | null>(null);
  /** Build the hexagon layer once the reader reaches for its tab (council 3, item 8). */
  const [wantHexagons, setWantHexagons] = useState(false);
  const [find, setFind] = useState("");
  const [findNote, setFindNote] = useState<string | null>(null);
  const [findMatches, setFindMatches] = useState<{ options: FindOption[]; more: number } | null>(null);
  /** The text of the polite live region. */
  const [said, setSaid] = useState("");
  /** The rail's open section (null: none, the map whole), and the tab each section is at (absent: its first). */
  const [section, setSection] = useState<string | null>(null);
  const [tabs, setTabs] = useState<Record<string, string>>({});
  /** The Code view over the whole width, the map hidden. */
  const [codeWhole, setCodeWhole] = useState(false);
  /** The rail's marks: tests in the log, outcomes blinded by the plan, an AI connected. */
  const [nTests, setNTests] = useState(0);
  const [blinded, setBlinded] = useState<string[] | null>(null);   // the variables the plan blinds; null until read
  const [aiOn, setAiOn] = useState(false);
  /** What the rail, the palette or an address asked the data sheet to show. */
  const [dataStart, setDataStart] = useState<DataStart | null>(null);
  /** A crosswalk's kinds on the map, in place of any other layer until removed. */
  const [kindsSet, setKinds] = useState<KindsMap | null>(null);
  /** With rest set, the level's units in no step are its noData (units outside a test). */
  const kinds = useMemo(() => {
    const ids = kindsSet?.rest ? names[kindsSet.level] : undefined;
    if (!kindsSet || !ids) return kindsSet;
    const ch = kindsSet.choropleth;
    const seen = new Set([...ch.units.flat(), ...ch.noData]);
    return { ...kindsSet, choropleth: { ...ch, noData: [...ch.noData, ...[...ids.keys()].filter((id) => !seen.has(id))] } };
  }, [kindsSet, names]);
  /** What the palette or an address asked the conjectures sheet to show or do. */
  const [cjStart, setCjStart] = useState<CjStart | null>(null);
  const [exportOpen, setExportOpen] = useState(false);
  const [figureOpen, setFigureOpen] = useState(false);
  /** Compare two or a composite on the map, in place of the one column (null: not). */
  const [multiKey, setMultiKey] = useState<MapKey | null>(() => (initial.map && initial.map.mode !== "one" ? initial.map : null));
  /** "Copy link" says "Copied" for a moment. */
  const [copied, setCopied] = useState(false);
  /** A test's residuals on the map, drawn in place of the dataset column until removed. */
  const [residual, setResidual] = useState<ResidualMap | null>(null);
  /** What Explore and the result shown ask the map to follow, what it follows now, and the pin (Follow.tsx). */
  const [followAsk, setFollowAsk] = useState<Record<Follow["from"], Follow | null>>({ explore: null, result: null });
  const [following, setFollowing] = useState<Follow | null>(null);
  const [pinned, setPinned] = useState(false);
  const [paletteOpen, setPaletteOpen] = useState(false);
  const checkReg = useChecks(paletteOpen);           // the palette's checks (the registry), asked for when it opens
  /** A line from the Data sheet's formula box, waiting in the Code view to be inserted. */
  const [codeLine, setCodeLine] = useState<{ line: string; unit: string } | null>(null);
  /** A render with nothing else changed, so the effect that fits to the selection runs. */
  const [, nudge] = useState(0);

  const mapHandle = useRef<MapHandle>(null);
  const tooltip = useRef<TooltipHandle>(null);
  const cardTitle = useRef<HTMLHeadingElement>(null);
  const checksTitle = useRef<HTMLHeadingElement>(null);
  const checksButton = useRef<HTMLButtonElement>(null);
  const exportTitle = useRef<HTMLHeadingElement>(null);
  const figureTitle = useRef<HTMLHeadingElement>(null);
  const figureButton = useRef<HTMLButtonElement>(null);
  const findInput = useRef<HTMLInputElement>(null);
  const stage = useRef<HTMLElement>(null);
  const levelsEl = useRef<HTMLDivElement>(null);
  const view = useRef<{ center?: [number, number]; zoom?: number }>({ center: initial.center, zoom: initial.zoom });
  /** Fit the map to the selection once its card is ready; move focus to the card's title then. */
  const pendingFit = useRef(false);
  const pendingFocus = useRef(false);
  /** A point clicked on the map, to be moved out from under the card that opens for it. */
  const pendingReveal = useRef<[number, number] | null>(null);
  /** Requests for geometry and the grid under way, by key ("geometry:2", "grid"), so that none is
   * made twice (a prefetch and the level asked for). */
  const inflight = useRef(new Map<string, Promise<void>>());
  const lastOpened = useRef<"card" | "checks" | null>(null);
  const lastHash = useRef<string | null>(null);
  const lastNav = useRef<string | null>(null);
  /** The next level or selection change comes from Back, Forward or a pasted link: no new entry. */
  const fromHistory = useRef(false);
  /** While an address is being applied to the camera, the camera does not write the address. */
  const applyingAddress = useRef(false);
  const announceTimer = useRef<number | undefined>(undefined);
  /** The conjectures section last open: the shared sheet keeps showing it while hidden. */
  const lastCj = useRef("test");

  /** Say something through the live region (cleared first, so a repeated message is said again). */
  const announce = useCallback((text: string) => {
    window.clearTimeout(announceTimer.current);
    setSaid("");
    announceTimer.current = window.setTimeout(() => setSaid(text), 60);
  }, []);

  // --- loading --------------------------------------------------------------------------------
  const startLevel = useCallback((p: Project, asked: LevelKey | undefined): LevelKey => {
    const numbers = p.levels.map((l) => l.level);
    if ((asked === "hexagons" && !hexagonsOff()) || (typeof asked === "number" && numbers.includes(asked))) return asked;
    return numbers.includes(1) ? 1 : (numbers[0] ?? 0);
  }, []);

  // cancelled: a retry (projectAttempt) or an unmount drops the earlier answer.
  useEffect(() => {
    let cancelled = false;
    setProjectError(null);
    api.project().then((p) => {
      if (cancelled) return;
      setProject(p);
      const start = startLevel(p, initial.level);
      setLevel(start);
      if (start === "hexagons" && initial.cell) setSelection({ kind: "cell", id: initial.cell });
      else if (typeof start === "number" && initial.unit) setSelection({ kind: "unit", id: initial.unit, level: start });
      // A link that names a unit or a cell but no view fits the map to it.
      if ((initial.unit || initial.cell) && !(initial.center && initial.zoom !== undefined)) pendingFit.current = true;
      if (initial.view) openView(initial.view);
      document.title = `${areaName(p)}, Anora`;
    }).catch((e) => {
      if (!cancelled) setProjectError(message(e));
    });
    return () => {
      cancelled = true;
    };
  }, [initial, projectAttempt, startLevel]);

  const loadChecks = useCallback(() => {
    setChecksError(null);
    setChecks(null);
    api.checks().then(setChecks).catch((e) => setChecksError(message(e)));
  }, []);

  // Datasets (Data.tsx): the list, the column on the map, its values and classes.
  const data = useDataLayer(project !== null,
    initial.map === null ? null : initial.map?.mode === "one" ? initial.map.cols[0] : undefined, typeof level === "number" ? level : null, blinded);
  const multi = useMulti(data.datasets, multiKey, blinded);
  // A compare or composite whose columns are gone (or never were) is dropped.
  useEffect(() => {
    if (data.datasets && multiKey && !multi.valid) setMultiKey(null);
  }, [data.datasets, multiKey, multi.valid]);
  const hasLayers = !!data.datasets?.some((d) => d.layer);
  // A project with no dataset opens on Data, unless its address names a section or a place: a link to a unit opens
  // as before (on a phone, opening a section would close its card).
  const openedOnData = useRef(false);
  useEffect(() => {
    if (openedOnData.current || !data.datasets) return;
    openedOnData.current = true;
    if (!data.datasets.length && !initial.view && !initial.unit && !initial.cell && !isNarrow()) openView("add");
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [data.datasets]);
  /** What the map draws, for the address: undefined until the datasets are known. */
  const mapKey: MapKey | null | undefined = multiKey
    ?? (data.drawn ? { mode: "one", cols: [data.drawn.shown] } : data.datasets ? (hasLayers ? null : undefined) : undefined);
  const residualLevelIds = residual ? names[residual.level] : undefined;
  const residualMap = useMemo(() => (residual ? residualChoropleth(residual, residualLevelIds?.keys() ?? []) : null),
    [residual, residualLevelIds]);

  useEffect(() => {
    if (!project) return;
    loadChecks();
    // Names are a convenience (tooltips fall back to ids), but find needs them: two more tries.
    const loadNames = (level: number, tries: number) => api.units(level).then((rows) => {
      setNames((prev) => ({ ...prev, [level]: new Map(rows.map((r) => [r.unit_id, r])) }));
    }).catch(() => { if (tries > 0) setTimeout(() => loadNames(level, tries - 1), 5000); });
    for (const lv of project.levels) loadNames(lv.level, 2);
  }, [project, loadChecks]);

  // The rail's marks, read once here and then kept up by the views as they change them. A mark
  // that cannot be read is left off: its section says what went wrong when it is opened.
  const readPlanMark = useCallback(() => {
    api.plan().then((p) => setBlinded(p.state.blinded)).catch(() => setBlinded([]));
  }, []);
  useEffect(() => {
    if (!project) return;
    api.analyses().then((l) => setNTests(l.n)).catch(() => {});
    readPlanMark();
    aiApi.state().then((a) => setAiOn(a.connection !== null)).catch(() => {});
  }, [project, readPlanMark]);
  const onLog = useCallback((l: Analyses) => {
    setNTests(l.n);
    readPlanMark();
  }, [readPlanMark]);
  const onDataTab = useCallback((tab: DataTab) => setTabs((t) => (t.data === tab ? t : { ...t, data: tab })), []);
  const onFollow = useCallback((from: Follow["from"], f: Follow | null) =>
    setFollowAsk((a) => (followKey(a[from]) === followKey(f) ? a : { ...a, [from]: f })), []);

  // Levels 0 and 1 are drawn as context over the hexagons and over any level finer than 1.
  const contextOf = useCallback((lv: LevelKey | null): number[] => {
    if (lv === null || !project || (typeof lv === "number" && lv < 2)) return [];
    return project.levels.map((l) => l.level).filter((l) => l <= 1);
  }, [project]);
  const needGeometry: number[] = useMemo(() => {
    if (level === null) return [];
    return level === "hexagons" ? contextOf(level) : [level, ...contextOf(level)];
  }, [level, contextOf]);

  const needGrid = level === "hexagons" || selection?.kind === "cell";

  // What is loaded, and what the page needs now, as of this render (read by the loaders below,
  // which also run from the idle-time prefetch).
  const have = useRef({ geometry, geometryErrors, grid, gridError });
  have.current = { geometry, geometryErrors, grid, gridError };
  const needed = useRef(new Set<string>());
  needed.current = new Set([...needGeometry.map((l) => `geometry:${l}`), ...(needGrid ? ["grid"] : [])]);

  /** Fetch a level's geometry unless it is here, has failed, or is on its way (then its request
   * is returned). A failure is kept (and shown) only if the level is needed when it fails; a
   * prefetch that fails is dropped, and the level is asked for again when it is needed. */
  const loadGeometry = useCallback((l: number): Promise<void> | null => {
    const key = `geometry:${l}`;
    const running = inflight.current.get(key);
    if (running) return running;
    if (have.current.geometry[l] || have.current.geometryErrors[l]) return null;
    const p = api.geometry(l)
      .then((fc) => setGeometry((prev) => ({ ...prev, [l]: fc })))
      .catch((e) => {
        if (needed.current.has(key)) setGeometryErrors((prev) => ({ ...prev, [l]: message(e) }));
      })
      .finally(() => inflight.current.delete(key));
    inflight.current.set(key, p);
    return p;
  }, []);

  const loadGrid = useCallback((): Promise<void> | null => {
    const running = inflight.current.get("grid");
    if (running) return running;
    if (have.current.grid || have.current.gridError) return null;
    const p = api.grid()
      .then(setGrid)
      .catch((e) => {
        if (needed.current.has("grid")) setGridError(message(e));
      })
      .finally(() => inflight.current.delete("grid"));
    inflight.current.set("grid", p);
    return p;
  }, []);

  useEffect(() => {
    for (const l of needGeometry) void loadGeometry(l);
  }, [needGeometry, geometry, geometryErrors, loadGeometry]);

  useEffect(() => {
    if (needGrid) void loadGrid();
  }, [needGrid, grid, gridError, loadGrid]);

  // Once the first level is drawn: every other level's geometry and the grid, one request at a
  // time, each in idle time, so that a later switch is only a switch. No pill for these.
  const firstDrawn = drawn !== null;
  useEffect(() => {
    if (!firstDrawn || !project) return;
    const queue: (() => Promise<void> | null)[] = [
      ...project.levels.map((l) => () => loadGeometry(l.level)),
      () => loadGrid(),
    ];
    let stopped = false;
    let cancel = () => {};
    const step = () => {
      if (stopped) return;
      cancel = whenIdle(() => {
        while (!stopped && queue.length) {
          const p = queue.shift()!();
          if (p) {
            void p.finally(step);
            return;
          }
        }
      });
    };
    step();
    return () => {
      stopped = true;
      cancel();
    };
  }, [firstDrawn, project, loadGeometry, loadGrid]);

  const levelReady = level !== null && needGeometry.every((l) => geometry[l]) && (level !== "hexagons" || grid !== null);
  useEffect(() => {
    if (levelReady && level !== mapLevel) setMapLevel(level);
  }, [levelReady, level, mapLevel]);
  const levelError = level === null ? null
    : (level === "hexagons" ? gridError : null) ?? needGeometry.map((l) => geometryErrors[l]).find(Boolean) ?? null;
  // Waiting: the pressed level is not yet on the map (as MapView reports it drawn), not merely
  // "its data has arrived". The pill says so only after PILL_DELAY_MS.
  const waiting = level !== null && drawn !== level && !levelError && !mapFatal;
  useEffect(() => {
    if (!waiting) {
      setPillShown(false);
      return;
    }
    const t = window.setTimeout(() => setPillShown(true), PILL_DELAY_MS);
    return () => window.clearTimeout(t);
  }, [waiting]);
  // The level the map shows: the pressed one as soon as its data is all here (in this render, so
  // no frame shows the previous level under the new tab), else the last one drawn.
  const drawLevel: LevelKey | null = levelReady ? level : mapLevel ?? level;

  // The card for a selected unit.
  const selUnitId = selection?.kind === "unit" ? selection.id : null;
  const selUnitLevel = selection?.kind === "unit" ? selection.level : null;
  // GET /api/units/{id}; cancelled drops the answer for a unit no longer selected.
  useEffect(() => {
    if (selUnitId === null || selUnitLevel === null) {
      setCard(null);
      setCardError(null);
      return;
    }
    let cancelled = false;
    setCardLoading(true);
    setCardError(null);
    api.unit(selUnitId, selUnitLevel).then((c) => {
      if (!cancelled) setCard(c);
    }).catch((e) => {
      if (cancelled) return;
      setCard(null);
      setCardError(message(e));
    }).finally(() => {
      if (!cancelled) setCardLoading(false);
    });
    return () => {
      cancelled = true;
    };
  }, [selUnitId, selUnitLevel, cardAttempt]);

  // --- the address --------------------------------------------------------------------------
  /** The tab a section is at: its own id where it has no tabs. */
  const tabOf = (id: string) => tabs[id] ?? SECTIONS.find((x) => x.id === id)?.tabs?.[0]?.id ?? id;
  const viewText = section ? tabOf(section) : undefined;
  const writeAddress = useCallback((mode: "push" | "replace") => {
    if (level === null) return;
    lastHash.current = writeHash({
      level,
      center: view.current.center,
      zoom: view.current.zoom,
      unit: selection?.kind === "unit" ? selection.id : undefined,
      cell: selection?.kind === "cell" ? selection.id : undefined,
      map: mapKey,
      view: viewText,
    }, mode);
    // mapKey is compared by what it says (mapText), not by identity.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [level, selection, mapText(mapKey), viewText]);

  useEffect(() => {
    if (level === null) return;
    const key = `${navKey(level, selection)}|${mapText(mapKey)}`;
    // The map's data first becoming known is not a step of its own.
    const known = mapText(mapKey) !== "" && lastNav.current?.endsWith("|") === true;
    const mode = lastNav.current === null || lastNav.current === key || fromHistory.current || known ? "replace" : "push";
    fromHistory.current = false;
    lastNav.current = key;
    writeAddress(mode);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [level, selection, mapText(mapKey), writeAddress]);

  // Back, Forward, and a link pasted into this tab: read the address back in.
  // A ref, so the listeners added once below always call this render's closure.
  const applyAddress = useRef<() => void>(() => {});
  applyAddress.current = () => {
    if (!project || window.location.hash === lastHash.current) return;
    lastHash.current = window.location.hash;
    const h = readHash();
    const lv = startLevel(project, h.level ?? level ?? undefined);
    const sel: Selection = lv === "hexagons"
      ? (h.cell ? { kind: "cell", id: h.cell } : null)
      : (h.unit ? { kind: "unit", id: h.unit, level: lv } : null);
    // An address without the map's fields keeps what the map draws.
    const nextMap = h.map === undefined ? mapKey : h.map;
    if (`${navKey(lv, sel)}|${mapText(nextMap)}` !== lastNav.current) fromHistory.current = true;
    if (h.map !== undefined && !sameMap(h.map, mapKey)) {
      setResidual(null);
      if (h.map === null) {
        setMultiKey(null);
        data.choose(null);
      } else if (h.map.mode === "one") {
        setMultiKey(null);
        data.choose(h.map.cols[0].key, h.map.cols[0].column);
      } else setMultiKey(h.map);
    }
    tooltip.current?.show(null);
    pendingFocus.current = false;
    // A link naming a section opens it; one without (every link made before the rail) leaves the panel as it is.
    // Only a view other than the one shown: reopening it would start a Data tab or a test afresh.
    if (h.view && h.view !== viewText) openView(h.view);
    if (h.center && h.zoom !== undefined) {
      pendingFit.current = false;
      view.current = { center: h.center, zoom: h.zoom };
      applyingAddress.current = true;
      try {
        mapHandle.current?.jumpTo(h.center, h.zoom);
      } finally {
        applyingAddress.current = false;
      }
    } else if (sel) {
      pendingFit.current = true;
    }
    setLevel(lv);
    setSelection((prev) => (sameSelection(prev, sel) ? prev : sel));
    nudge((n) => n + 1);
  };
  useEffect(() => {
    const on = () => applyAddress.current();
    window.addEventListener("popstate", on);
    window.addEventListener("hashchange", on);
    return () => {
      window.removeEventListener("popstate", on);
      window.removeEventListener("hashchange", on);
    };
  }, []);

  // --- placing the map around the sheets ------------------------------------------------------
  /** Map padding that keeps a fitted box clear of the open sheets. */
  function clearOfSheets(): { top: number; right: number; bottom: number; left: number } {
    const s = stage.current;
    if (!s) return { top: 32, right: 32, bottom: 32, left: 32 };
    const r = s.getBoundingClientRect();
    const pad = { top: 32, right: 32, bottom: 32, left: 32 };
    if (isNarrow()) {
      Object.assign(pad, { top: 24, right: 24, left: 24, bottom: 24 });
      // The dock, not the sheet: the sheet may still be sliding in (a transform). The open
      // section's panel stands over the map too, from outside it.
      const sheet = document.querySelector("#section-panel:not([hidden])") ?? s.querySelector(".dock");
      if (sheet) pad.bottom = Math.round(r.bottom - sheet.getBoundingClientRect().top) + 24;
    } else {
      const right = s.querySelector(".dock-right");
      const left = s.querySelector(".dock-left");
      if (right) pad.right = Math.round(r.right - right.getBoundingClientRect().left) + 24;
      if (left) pad.left = Math.round(left.getBoundingClientRect().right - r.left) + 24;
      // Panels floating over the map (Settings, Layout): the open section's card covers its left side.
      const card = document.querySelector("#section-panel:not([hidden])")?.getBoundingClientRect();
      if (card && card.right > r.left && card.left < r.left + r.width / 2) pad.left = Math.max(pad.left, Math.round(card.right - r.left) + 24);
    }
    // MapLibre refuses a fit whose padding leaves no room; keep at least 40 px of map.
    if (pad.top + pad.bottom > r.height - 40) pad.bottom = Math.max(0, r.height - 40 - pad.top);
    if (pad.left + pad.right > r.width - 40) pad.left = Math.max(0, r.width - 40 - pad.right);
    return pad;
  }

  function fit(b: BBox, keep = false) {
    mapHandle.current?.fitBounds(b, clearOfSheets(), keep);
  }

  // After each render: once the selection's card is on screen, fit to it and move focus to its
  // title (never while the title still reads "Loading"; a failed card takes focus too, so its
  // message is read).
  useEffect(() => {
    if (!pendingFit.current && !pendingFocus.current) return;
    let box: BBox | null = null;
    let settled = false;
    if (selection?.kind === "unit") {
      if (card && card.unit.unit_id === selection.id && card.unit.level === selection.level) {
        box = card.unit.bbox;
        settled = true;
      } else if (cardError) {
        settled = true;
      }
    } else if (selection?.kind === "cell") {
      if (grid) {
        box = cellBBox(selection.id);
        settled = true;
      } else if (gridError) {
        settled = true;
      }
    } else {
      pendingFit.current = false;
      pendingFocus.current = false;
      return;
    }
    if (!settled) return;
    if (pendingFit.current && box) fit(box);
    pendingFit.current = false;
    if (pendingFocus.current) cardTitle.current?.focus();
    pendingFocus.current = false;
  });

  // A unit clicked on the map: if its card now covers the clicked point, move the map so the
  // point is clear of it.
  useEffect(() => {
    const pt = pendingReveal.current;
    pendingReveal.current = null;
    const s = stage.current;
    if (!pt || !selection || !s) return;
    const r = s.getBoundingClientRect();
    let dx = 0;
    let dy = 0;
    if (isNarrow()) {
      const coverTop = r.height - snapHeights(r.height)[snap];
      if (pt[1] > coverTop - REVEAL_MARGIN) dy = pt[1] - Math.max(REVEAL_MARGIN, coverTop - REVEAL_MARGIN);
    } else {
      const dock = s.querySelector(".dock-right");
      if (dock) {
        const edge = dock.getBoundingClientRect().left - r.left;
        if (pt[0] > edge - REVEAL_MARGIN) dx = pt[0] - Math.max(REVEAL_MARGIN, edge - REVEAL_MARGIN);
      }
    }
    if (dx || dy) mapHandle.current?.panBy(Math.round(dx), Math.round(dy));
    // Only when the selection changes; a sheet that grows, opens or closes is the next effect's.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [selection]);

  /** The selection's centre (its box's), when it is known. */
  function selectionCentre(): [number, number] | null {
    let b: BBox | null = null;
    if (selection?.kind === "unit") {
      if (card && card.unit.unit_id === selection.id && card.unit.level === selection.level) b = card.unit.bbox;
    } else if (selection?.kind === "cell") {
      b = cellBBox(selection.id);
    }
    return b && b.every(Number.isFinite) ? [(b[0] + b[2]) / 2, (b[1] + b[3]) / 2] : null;
  }

  /** Move the map so the selection's centre is in the middle of the map left uncovered by the
   * sheets (the same room clearOfSheets gives a fit). */
  function centreSelection() {
    const c = selectionCentre();
    const s = stage.current;
    const pt = c ? mapHandle.current?.project(c) : null;
    if (!pt || !s) return;
    const r = s.getBoundingClientRect();
    const pad = clearOfSheets();
    const tx = pad.left + (r.width - pad.left - pad.right) / 2;
    const ty = pad.top + (r.height - pad.top - pad.bottom) / 2;
    const dx = Math.round(pt[0] - tx);
    const dy = Math.round(pt[1] - ty);
    if (Math.abs(dx) > 1 || Math.abs(dy) > 1) mapHandle.current?.panBy(dx, dy);
  }

  // A bottom sheet grown, or a sheet opened or closed, with the same selection present: the
  // selection is centred in the map left uncovered. (A new selection is fitted or revealed above.)
  const sheetsBefore = useRef<{ checksOpen: boolean; snap: Snap; selection: Selection }>({ checksOpen, snap, selection });
  useEffect(() => {
    const prev = sheetsBefore.current;
    sheetsBefore.current = { checksOpen, snap, selection };
    if (!selection || !sameSelection(prev.selection, selection) || pendingFit.current) return;
    const grew = isNarrow() && SNAPS.indexOf(snap) > SNAPS.indexOf(prev.snap);
    if (!grew && prev.checksOpen === checksOpen) return;
    // Measured once the phone's sheet has glided to its new height.
    const wait = grew ? glideMs() : 0;
    if (!wait) {
      centreSelection();
      return;
    }
    const t = window.setTimeout(centreSelection, wait);
    return () => window.clearTimeout(t);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [checksOpen, snap, selection]);

  // --- actions ------------------------------------------------------------------------------
  const levelName = useCallback((lv: number) => {
    const info = project?.levels.find((l) => l.level === lv);
    return capitalise(info?.name ?? `level ${lv}`);
  }, [project]);

  /** Select a unit from a card, the find box or the hexagon card: show its level, fit, focus. */
  function goToUnit(id: string, lv: number) {
    if (isSingle()) setChecksOpen(false);
    setFindMatches(null);
    const already = selection?.kind === "unit" && selection.id === id && selection.level === lv;
    pendingFit.current = true;
    pendingFocus.current = true;
    if (already && level === lv) {
      // Nothing changes, so nothing re-renders: fit and focus now if the card is here.
      if (card && card.unit.unit_id === id && card.unit.level === lv) {
        if (card.unit.bbox) fit(card.unit.bbox);
        cardTitle.current?.focus();
        pendingFit.current = false;
        pendingFocus.current = false;
      }
      return;
    }
    tooltip.current?.show(null);
    setLevel(lv);
    setSelection({ kind: "unit", id, level: lv });
  }

  function goToCell(id: string) {
    if (isSingle()) setChecksOpen(false);
    pendingFit.current = true;
    pendingFocus.current = true;
    if (selection?.kind === "cell" && selection.id === id) {
      const b = cellBBox(id);
      if (b) fit(b);
      cardTitle.current?.focus();
      pendingFit.current = false;
      pendingFocus.current = false;
      return;
    }
    setSelection({ kind: "cell", id });
  }

  function onMapSelect(s: Selection, point: [number, number]) {
    pendingFit.current = false;
    pendingFocus.current = false;
    if (s === null) {
      // A click on empty map clears the selection.
      if (selection) {
        setSelection(null);
        setSnap("half");
      }
      return;
    }
    // While the next level loads the map still shows the previous one: a click on it would
    // select a unit of a level other than the pressed tab, so it is ignored.
    if ((s.kind === "unit" && s.level !== level) || (s.kind === "cell" && level !== "hexagons")) return;
    if (isSingle()) setChecksOpen(false);
    if (!sameSelection(s, selection)) pendingReveal.current = point;
    setSelection(s);
    // Focus stays on the map, so a screen reader is told what was chosen and where the card is.
    if (!sameSelection(s, selection)) {
      const what = s.kind === "cell" ? `Hexagon ${s.id}` : `${names[s.level]?.get(s.id)?.name ?? s.id}, ${levelName(s.level)}`;
      announce(`${what}. Card opened; press Tab to reach it.`);
    }
  }

  function switchLevel(next: LevelKey) {
    if (next === level || (next === "hexagons" && hexOff)) return;
    let keep: Selection = null;
    if (selection?.kind === "unit" && typeof next === "number") {
      if (next === selection.level) keep = selection;
      else if (next < selection.level && card) {
        const a = card.ancestors.find((x) => x.level === next);
        if (a) keep = { kind: "unit", id: a.unit_id, level: next };
      }
    } else if (selection?.kind === "cell" && typeof next === "number" && grid) {
      const i = grid.cells.indexOf(selection.id);
      const id = next === 0 ? level0Of(i) : grid.units[`l${next}`]?.[i];
      if (i >= 0 && id) keep = { kind: "unit", id, level: next };
    }
    tooltip.current?.show(null);
    pendingFit.current = false;
    pendingFocus.current = false;
    setFind("");
    setFindNote(null);
    setFindMatches(null);
    setLevel(next);
    setSelection(keep);
  }

  function closeCard() {
    setSelection(null);
    setSnap("half");
    mapHandle.current?.focus();
  }

  function closeChecks() {
    setChecksOpen(false);
    setSnap("half");
    checksButton.current?.focus();
  }

  function toggleChecks() {
    if (checksOpen) {
      closeChecks();
      return;
    }
    if (isSingle()) {
      setSelection(null);
      setSection(null);
    }
    setExportOpen(false);
    setFigureOpen(false);
    setChecksOpen(true);
  }

  // Focus goes to an opened sheet's title, so keyboard and screen-reader users start inside it.
  useEffect(() => {
    if (checksOpen) {
      lastOpened.current = "checks";
      checksTitle.current?.focus();
    }
  }, [checksOpen]);
  const hasSelection = selection !== null;
  useEffect(() => {
    if (hasSelection) lastOpened.current = "card";
    // One sheet at a time on a narrow screen: a selection closes the open section.
    if (hasSelection && isSingle()) {
      setSection(null);
      setExportOpen(false);
      setFigureOpen(false);
    }
  }, [hasSelection]);

  // --- the rail's sections -------------------------------------------------------------------
  /** Open a section (one at a time; the rail moves focus to its heading). The small sheets over the
   * map close; on a narrow screen the card too, and the sheet rises. */
  function openSection(id: string) {
    setChecksOpen(false);
    setExportOpen(false);
    setFigureOpen(false);
    if (isSingle()) setSelection(null);
    if (isNarrow()) setSnap("full");
    setSection(id);
  }

  /** Close the open section, leaving the map whole (the rail moves focus back to its item). */
  function closeSection() {
    setSection(null);
    // The palette's action is done with (the sheet stays mounted, so it would not be dropped otherwise).
    setCjStart(null);
    setSnap("half");
  }

  function toggleSection(id: string) {
    if (section === id) closeSection();
    else openSection(id);
  }

  /** Show a tab (or a section, at the tab it was at), opening its section. A data tab starts that tab afresh. */
  function openTab(tab: string) {
    const sec = sectionOfTab(tab);
    if (!sec) return;
    // A section's own id is "where it was", unless it is also one of its tabs (Test's "test", Paper's "paper").
    const t = tab === sec.id && !sec.tabs?.some((x) => x.id === tab) ? tabOf(sec.id) : tab;
    setTabs((ts) => ({ ...ts, [sec.id]: t }));
    if (sec.id === "data") setDataStart({ step: t as DataTab, n: Date.now() });
    if (section !== sec.id) openSection(sec.id);
  }

  /** A conjectures view, with an action there (from the palette or an address): the sheet picks the test. */
  function openCj(start: Omit<CjStart, "n">) {
    setCjStart({ ...start, n: Date.now() });
    openTab(start.view);
  }

  /** Browse every variable at the level on the map (the key "b", the palette): Data's Datasets tab opened on it. */
  function openBrowse() {
    openTab("datasets");
    setDataStart({ step: "datasets", n: Date.now(), browse: typeof level === "number" ? level : null });
  }

  /** What an address or the palette names (`view=`): a conjectures view through openCj, else a tab. Unknown: nothing. */
  function openView(view: string) {
    if (sectionOfTab(view)?.host === "cj") openCj({ view: view as View });
    else openTab(view);
  }

  /** Draw a crosswalk's kinds (null: remove them), switching to its level. */
  function showKinds(k: KindsMap | null) {
    setKinds(k);
    if (!k) return;
    setResidual(null);
    if (k.level !== level) switchLevel(k.level);
    announce(k.legend ? `${k.legend.title} drawn on the map.` : `The kinds of crosswalk ${k.key} drawn on the map.`);
  }

  function closeExport() {
    setExportOpen(false);
    setSnap("half");
    // Back to where it is opened from: the log, under Test (a phone's bar has the Log itself).
    document.querySelector<HTMLElement>('.rail-item[data-section="test"], .rail-item[data-section="log"]')?.focus();
  }

  function openExport() {
    setChecksOpen(false);
    if (isSingle()) setSection(null);
    setFigureOpen(false);
    if (isSingle()) setSelection(null);
    if (isNarrow()) setSnap("full");
    setExportOpen(true);
  }

  useEffect(() => {
    if (exportOpen) exportTitle.current?.focus();
  }, [exportOpen]);

  function closeFigure() {
    setFigureOpen(false);
    setSnap("half");
    figureButton.current?.focus();
  }

  function openFigure() {
    setChecksOpen(false);
    if (isSingle()) setSection(null);
    setExportOpen(false);
    if (isSingle()) setSelection(null);
    // On a phone the sheet stays low, so the map it draws is in sight.
    if (isNarrow()) setSnap("half");
    setFigureOpen(true);
  }

  useEffect(() => {
    if (figureOpen) figureTitle.current?.focus();
  }, [figureOpen]);

  /** The address, which reopens this map, on the clipboard. */
  async function copyLink() {
    try {
      await navigator.clipboard.writeText(window.location.href);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 2000);
      announce("Link copied. It reopens this map: the level, the view, the selection and the data drawn.");
      toast("Link copied");
    } catch {
      announce(`The link could not be copied; it is the page's address: ${window.location.href}`);
      toast("The link could not be copied", false);
    }
  }

  /** The Explore view's variables on the map at its unit's level: one as a layer, two compared. */
  function showExplored(cols: Col[], lv: LevelKey) {
    if (cols.length === 2) showMode("compare", { mode: "compare", cols: [cols[0]!, cols[1]!] });
    else if (cols[0]) showLayer(cols[0].key, cols[0].column);
    switchLevel(lv);
  }

  /** Draw two columns compared, or a composite, choosing its first columns; the level follows. */
  function showMode(mode: "compare" | "composite", key: MapKey | null = null) {
    const k = key ?? defaultKey(data.datasets, mode, data.drawn?.shown ?? null);
    if (!k) {
      announce(mode === "compare" ? "Compare two needs two columns at one level." : "A composite needs two columns at one level whose codebook states a direction.");
      return;
    }
    setResidual(null);
    setKinds(null);
    setMultiKey(k);
    const lv = data.datasets?.find((d) => d.key === k.cols[0]!.key)?.level;
    if (lv !== undefined && lv !== level) switchLevel(lv);
    announce(`${mode === "compare" ? "Two columns compared" : "A composite"} drawn on the map.`);
  }

  /** Draw a test's residuals (null: remove them; the dataset column, if any, shows again). */
  function mapResidual(r: ResidualMap | null) {
    setResidual(r);
    if (!r) return;
    setKinds(null);
    if (r.level !== level) switchLevel(r.level);
    // On a phone the sheet covers the map: lowered, so the map shows.
    if (isNarrow()) setSnap("peek");
    // The test's units fitted in the map left clear of the sheets, once the phone's sheet has lowered.
    const fc = geometry[r.level];
    if (!fc) return;
    const want = new Set(r.ids);
    const b: BBox = [180, 90, -180, -90];
    const walk = (c: unknown): void => {
      if (typeof (c as number[])[0] === "number") {
        const [x, y] = c as number[];
        b[0] = Math.min(b[0], x!); b[1] = Math.min(b[1], y!); b[2] = Math.max(b[2], x!); b[3] = Math.max(b[3], y!);
      } else (c as unknown[]).forEach(walk);
    };
    for (const f of fc.features) if (want.has(f.properties.unit_id)) walk(f.geometry.coordinates);
    if (b[0] <= b[2]) window.setTimeout(() => fit(b, true), glideMs() + 20);
  }

  function download(href: string) {
    const a = document.createElement("a");
    a.href = href;
    a.download = "";
    a.click();
  }

  /** Draw a dataset's column (null: none), switching to its level. */
  function showLayer(key: string | null, column = "") {
    setResidual(null);
    setKinds(null);
    setMultiKey(null);
    const d = data.choose(key, column);
    if (d && d.level !== level) switchLevel(d.level);
    if (d) announce(`${columnTitle(d.columns.find((c) => c.name === column), column)} drawn on the map.`);
    else announce("No data drawn on the map.");
  }

  // Keys for the whole page: Esc closes the sheet that has focus (else the one opened last);
  // "/" goes to the find box; "b" opens Browse. The find box handles its own Esc (it clears the box).
  const onKey = useRef<(e: KeyboardEvent) => void>(() => {});
  onKey.current = (e) => {
    if (e.defaultPrevented) return;
    const t = e.target instanceof Element ? e.target : null;
    if ((e.ctrlKey || e.metaKey) && !e.altKey && e.key.toLowerCase() === "k") {
      e.preventDefault();
      setPaletteOpen((o) => !o);
      return;
    }
    // The palette is a modal dialog: its keys are its own.
    if (t?.closest("dialog")) return;
    if (e.key === "/" && !e.ctrlKey && !e.metaKey && !e.altKey) {
      const typing = t?.closest("input, textarea, select, [contenteditable='true']");
      if (!typing && findInput.current) {
        e.preventDefault();
        findInput.current.focus();
        findInput.current.select();
      }
      return;
    }
    // "b" opens Browse, the map's text alternative, from the map and the page around it (not in a field or a sheet).
    if ((e.key === "b" || e.key === "B") && !e.ctrlKey && !e.metaKey && !e.altKey && !t?.closest("input, textarea, select, [contenteditable='true'], #section-panel")) {
      e.preventDefault();
      openBrowse();
      return;
    }
    if (e.key !== "Escape") return;
    // Esc in a search box (find, or choosing a unit for a key) belongs to the box.
    if (t?.closest(".find, .unit-pick")) return;
    // The open section: an Esc inside it. Keys inside the editor never reach here (Code.tsx keeps
    // them), so Esc in it is the editor's.
    if (t?.closest("#section-panel")) {
      e.preventDefault();
      closeSection();
      return;
    }
    if (t?.closest("#export-panel") || (exportOpen && !selection && !checksOpen)) {
      e.preventDefault();
      closeExport();
      return;
    }
    if (t?.closest("#figure-panel") || (figureOpen && !selection && !checksOpen)) {
      e.preventDefault();
      closeFigure();
      return;
    }
    // Elsewhere, while it is the only thing open.
    if (section && !selection && !checksOpen) {
      e.preventDefault();
      closeSection();
      return;
    }
    let target: "card" | "checks" | null = null;
    if (t?.closest("#checks-panel")) target = "checks";
    else if (t?.closest(".dock-right")) target = "card";
    else if (selection && checksOpen) target = lastOpened.current ?? "card";
    else if (selection) target = "card";
    else if (checksOpen) target = "checks";
    if (target === "card" && selection) {
      e.preventDefault();
      closeCard();
    } else if (target === "checks" && checksOpen) {
      e.preventDefault();
      closeChecks();
    }
  };
  useEffect(() => {
    const on = (e: KeyboardEvent) => onKey.current(e);
    window.addEventListener("keydown", on);
    return () => window.removeEventListener("keydown", on);
  }, []);

  useEffect(() => {
    // For web/scripts/verify.cjs, which waits on the basemap's state; no CSS reads it.
    document.documentElement.dataset.basemap = basemap;
  }, [basemap]);

  // Where the pressed level is, which CSS cannot measure: the switcher's pill slides there.
  const shell = project !== null && level !== null;
  useLayoutEffect(() => {
    const box = levelsEl.current;
    if (!box) return;
    const place = () => {
      const b = box.querySelector<HTMLElement>('.level-btn[aria-pressed="true"]');
      if (!b) return;
      box.style.setProperty("--pill-x", `${b.offsetLeft}px`);
      box.style.setProperty("--pill-y", `${b.offsetTop}px`);
      box.style.setProperty("--pill-w", `${b.offsetWidth}px`);
      box.style.setProperty("--pill-h", `${b.offsetHeight}px`);
      // The pressed level kept in sight when the levels scroll sideways (the nearest edge; never the page).
      const pad = 24;
      if (b.offsetLeft < box.scrollLeft + pad) box.scrollLeft = b.offsetLeft - pad;
      else if (b.offsetLeft + b.offsetWidth > box.scrollLeft + box.clientWidth - pad) box.scrollLeft = b.offsetLeft + b.offsetWidth - box.clientWidth + pad;
      edges();
      // Placed at once the first time; it slides from then on.
      if (box.dataset.pill === undefined) {
        box.dataset.pill = "";
        requestAnimationFrame(() => requestAnimationFrame(() => { box.dataset.slide = ""; }));
      }
    };
    // Which edges have levels scrolled past them, for the fade that says so (app.css).
    const edges = () => {
      box.toggleAttribute("data-more-start", box.scrollLeft > 1);
      box.toggleAttribute("data-more-end", box.scrollLeft + box.clientWidth < box.scrollWidth - 1);
    };
    place();
    // A segment moves without the box changing size (the Hexagons segment turning up once the settings are read, a
    // name wrapping on a phone): each segment is watched too, and the box's children.
    const ro = new ResizeObserver(place);
    const watch = () => { ro.disconnect(); ro.observe(box); box.querySelectorAll(".level-btn").forEach((b) => ro.observe(b)); };
    watch();
    const mo = new MutationObserver(() => { watch(); place(); });
    mo.observe(box, { childList: true, subtree: true, characterData: true });
    box.addEventListener("scroll", edges, { passive: true });
    void document.fonts?.ready.then(place);
    return () => { ro.disconnect(); mo.disconnect(); box.removeEventListener("scroll", edges); };
  }, [shell, level, project, hexOff]);

  // --- hexagon helpers ------------------------------------------------------------------------
  const cellIndex = useMemo(() => {
    const m = new Map<string, number>();
    grid?.cells.forEach((c, i) => m.set(c, i));
    return m;
  }, [grid]);

  const finestLevel = project ? Math.max(...project.levels.map((l) => l.level)) : 0;

  const contextGeometry: ContextLevel[] = useMemo(() => contextOf(drawLevel).flatMap((l) => {
    const g = geometry[l];
    return g ? [{ level: l, geometry: g }] : [];
  }), [contextOf, drawLevel, geometry]);

  /** The level-0 row holding cell i: the parent of its level-1 unit (the crosswalk has no level-0
   * column, and a study area can keep several level-0 rows). */
  const level0Of = useCallback((i: number): string | undefined => {
    const l1 = grid?.units.l1?.[i];
    if (l1) return names[1]?.get(l1)?.parent_id ?? undefined;
    const only = [...(names[0]?.keys() ?? [])];
    return only.length === 1 ? only[0] : undefined;
  }, [grid, names]);
  const unitName = useCallback((lv: number, id: string | null | undefined) =>
    (id ? names[lv]?.get(id)?.name ?? id : "none"), [names]);

  const cellLabel = useCallback((i: number) => {
    if (!grid || finestLevel < 1) return "Hexagon";
    const name = unitName(finestLevel, grid.units[`l${finestLevel}`]?.[i]);
    return grid.assigned_by_nearest[i] === 1 ? `Hexagon assigned to ${name} (nearest unit)` : `Hexagon in ${name}`;
  }, [grid, finestLevel, unitName]);

  const cellCard = useMemo(() => {
    if (selection?.kind !== "cell" || !project) return null;
    const i = cellIndex.get(selection.id);
    if (!grid) return { units: [] as LineageItem[], nearest: null, loading: true };
    if (i === undefined) return { units: [] as LineageItem[], nearest: null, loading: false };
    const units: LineageItem[] = project.levels.map((l) => {
      const id = l.level === 0 ? level0Of(i) ?? null : grid.units[`l${l.level}`]?.[i] ?? null;
      return { level: l.level, levelName: levelName(l.level), id, name: id ? unitName(l.level, id) : "not assigned" };
    });
    return { units, nearest: grid.assigned_by_nearest[i] === 1, loading: false };
  }, [selection, project, cellIndex, grid, levelName, unitName, level0Of]);

  // --- names on the tabs ----------------------------------------------------------------------
  const tabText = useCallback((lv: LevelKey): string => {
    if (lv === "hexagons" || !project) return "Hexagons";
    const info = project.levels.find((l) => l.level === lv);
    if (lv === 0) return areaName(project);
    return levelLabel(info?.name ?? null, info?.name_plural ?? null, info?.n_units ?? 2);
  }, [project]);

  // Announce a level once the map has drawn it (not the first one drawn).
  const shownBefore = useRef<LevelKey | null>(null);
  useEffect(() => {
    if (drawn === null) return;
    if (shownBefore.current !== null && shownBefore.current !== drawn) announce(`${tabText(drawn)} shown on the map.`);
    shownBefore.current = drawn;
  }, [drawn, tabText, announce]);

  // Announce the checks when they arrive while the panel is open, or when one needs attention.
  useEffect(() => {
    if (!checks) return;
    const s = summariseChecks(checks);
    if (checksOpen || s.worst !== "pass") announce(`Frame checks finished. ${s.worst === "pass" ? s.text : `${s.text}. ${s.tally}`}.`);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [checks]);

  useEffect(() => {
    if (levelError) announce(`The map could not load this level: ${levelError}`);
  }, [levelError, announce]);

  // --- find ---------------------------------------------------------------------------------
  const findOptions: FindOption[] = useMemo(() => {
    if (typeof level !== "number") return [];
    return [...(names[level]?.values() ?? [])]
      .map((r) => ({
        id: r.unit_id,
        label: `${r.name ?? r.unit_id} (${r.unit_id})`,
        display: r.name ?? r.unit_id,
        name: folded(r.name ?? ""),
        alts: altNames(r.name_alt).map(folded),
      }))
      .sort((a, b) => a.label.localeCompare(b.label));
  }, [names, level]);

  // The option list is the same element between renders unless the options change, so React
  // does not walk 2,347 options on every render of the app.
  const datalist = useMemo(() => (
    <datalist id="find-options">
      {findOptions.map((o) => <option key={o.id} value={o.label} />)}
    </datalist>
  ), [findOptions]);

  /** Units whose name (or recorded other name, or id) matches: exactly, else by its start, else
   * anywhere in it. Accents and case are ignored. */
  function matchUnits(value: string): FindOption[] {
    const v = value.trim();
    const f = folded(v);
    if (!f) return [];
    const exact = findOptions.filter((o) => o.label === v || o.name === f || o.id.toLowerCase() === f || o.alts.includes(f));
    if (exact.length) return exact;
    const start = findOptions.filter((o) => o.name.startsWith(f) || o.alts.some((a) => a.startsWith(f)));
    if (start.length) return start;
    return findOptions.filter((o) => o.name.includes(f) || o.alts.some((a) => a.includes(f)));
  }

  function noteFind(text: string) {
    setFindNote(text);
    announce(text);
  }

  function findUnit(value: string) {
    if (typeof level !== "number") return;
    const v = value.trim();
    if (!v) return;
    const lname = levelName(level).toLowerCase();
    const info = project?.levels.find((l) => l.level === level);
    const many = levelLabel(info?.name ?? null, info?.name_plural ?? null, 2).toLowerCase();
    const hits = matchUnits(v);
    if (hits.length === 1) {
      setFindNote(null);
      setFind("");
      goToUnit(hits[0]!.id, level);
      return;
    }
    if (!hits.length) {
      setFindMatches(null);
      noteFind(`No ${lname} named “${v}”.`);
      return;
    }
    setFindNote(null);
    setFindMatches({ options: hits.slice(0, FIND_LIST_LIMIT), more: Math.max(0, hits.length - FIND_LIST_LIMIT) });
    announce(`${count(hits.length)} ${many} match “${v}”. Choose one from the list below the find box.`);
  }

  function findCell(value: string) {
    const raw = value.trim().toLowerCase();
    if (!raw || !project) return;
    let valid = false;
    try {
      valid = isValidCell(raw);
    } catch {
      valid = false;
    }
    if (!valid) {
      noteFind(`“${value.trim()}” is not an H3 hexagon id.`);
      return;
    }
    const res = project.grid.h3_res;
    const r = getResolution(raw);
    if (r < res) {
      noteFind(`That is a resolution ${r} hexagon; this grid's hexagons are resolution ${res}.`);
      return;
    }
    const id = r > res ? cellToParent(raw, res) : raw;
    if (!grid) {
      noteFind("The hexagon grid is still loading. Try again in a moment.");
      return;
    }
    if (!cellIndex.has(id)) {
      noteFind(`Hexagon ${id} is not in this frame's grid.`);
      return;
    }
    setFindNote(null);
    setFind("");
    goToCell(id);
  }

  function onFindSubmit(e: FormEvent) {
    e.preventDefault();
    if (level === "hexagons") findCell(find);
    else findUnit(find);
  }

  // --- the map follows the open column, and refits to the space left (Follow.tsx) ------------
  /** Draw what is followed: its level, and its columns unless the plan blinds one (then none). */
  function drawFollow(f: Follow) {
    setResidual(null);
    setKinds(null);
    setMultiKey(f.cols.length === 2 && !notDrawn(f, blinded) ? { mode: "compare", cols: [f.cols[0]!, f.cols[1]!] } : null);
    if (notDrawn(f, blinded) || f.cols.length === 1) data.choose(notDrawn(f, blinded) ? null : f.cols[0]!.key, f.cols[0]?.column);
    if (f.level !== level) switchLevel(f.level);
  }
  const followShown = following !== null && stillShown(following, blinded,
    { kinds: !!kinds, residual: residual?.id ?? null, multi: multiKey, drawn: data.drawn?.shown ?? null });
  // The open column's subject (Explore, or the Result), once the plan's blinded list is known; nothing while pinned,
  // and another section open leaves the map as it is.
  const asked = section === "explore" ? followAsk.explore : section === "test" && tabOf("test") === "result" ? followAsk.result : null;
  useEffect(() => {
    if (handUnpin.current) {
      handUnpin.current = false;
      return;
    }
    if (pinned || !asked || blinded === null || !data.datasets || (followKey(asked) === followKey(following) && followShown)) return;
    setFollowing(asked);
    drawFollow(asked);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [followKey(asked), pinned, blinded === null, !data.datasets]);
  // A column drawn by hand while pinned ends the pin with the line (whose pin it hides): the map follows the open
  // column's next change, as it does when nothing was pinned (`handUnpin` keeps the unpinning itself from redrawing).
  const handUnpin = useRef(false);
  useEffect(() => {
    if (pinned && !followShown) {
      handUnpin.current = true;
      setPinned(false);
    }
  }, [pinned, followShown]);
  /** A result's residuals in place of its outcome, or the outcome again (GET /api/analyses/{id}/units). */
  function toggleResiduals(id: NonNullable<Follow["id"]>) {
    if (residual?.id === id) return mapResidual(null);
    api.residuals(id).then((r) => r.level !== null && mapResidual({ id, level: r.level, ids: r.ids, std: r.std, what: r.what }))
      .catch((e) => toast(`The residuals could not be read: ${message(e)}`, false));
  }
  // A section opened, closed or snapped changes the map's room: the frame (or the box last kept) is fitted again in
  // what is left, unless the map was moved since (MapView's refit) or a unit is selected; not on a phone, whose
  // sheets cover the map.
  useRefit(stage, shell, () => !isNarrow() && !selection && mapHandle.current?.refit(clearOfSheets()));
  // The hexagons turned off (software WebGL, Settings back to auto) while shown: the level the project opens at.
  useEffect(() => {
    if (hexOff && level === "hexagons" && project) switchLevel(startLevel(project, undefined));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [hexOff, level, project]);

  // --- render -------------------------------------------------------------------------------
  if (projectError) {
    return (
      <div className="fatal" role="alert">
        <h1>The frame could not be loaded</h1>
        <p>{capitalise(projectError)}{/[.!?]$/.test(projectError) ? "" : "."}</p>
        {projectError !== SERVER_DID_NOT_ANSWER && <p>Check that the Anora server is running, then try again.</p>}
        <p><button type="button" className="btn" onClick={() => setProjectAttempt((n) => n + 1)}>Try again</button></p>
      </div>
    );
  }
  if (!project || level === null || drawLevel === null) {
    return (
      <div className="fatal fatal-loading" aria-busy="true">
        <p className="visually-hidden">Loading the frame.</p>
        <span className="sk sk-title" aria-hidden="true" />
        <span className="sk sk-mid" aria-hidden="true" />
        <span className="sk sk-short" aria-hidden="true" />
      </div>
    );
  }

  const summary = summariseChecks(checks);
  const sa = project.study_area;
  const label = sa?.label?.trim() ?? "";
  const nLevel0 = level0Rows(project);
  let studyArea: string | null = null;
  if (sa) {
    const inc = sa.level0_included?.length ?? 0;
    const total = inc + (sa.level0_excluded?.length ?? 0);
    studyArea = total <= 1 && inc === total
      ? "Study area: the whole boundary file"
      : inc === total
        ? `Study area: all ${count(total)} parts of the boundary file`
        : `Study area: ${count(inc)} of ${plural(total, "part")} of the boundary file`;
  }
  const shownGeometry = typeof drawLevel === "number" ? geometry[drawLevel] ?? null : null;
  const mapSelection: Selection = selection?.kind === "unit"
    ? (selection.level === drawLevel ? selection : null)
    : selection?.kind === "cell" && drawLevel === "hexagons" ? selection : null;
  const provider = PROVIDER_LABEL[project.provider] ?? project.provider;
  const levelUnits = typeof level === "number" ? project.levels.find((l) => l.level === level) : undefined;
  const findWhat = level === "hexagons" ? "a hexagon by its H3 id" : withArticle(levelUnits?.name ?? "unit");
  const findPlaceholder = level === "hexagons"
    ? `H3 hexagon id${grid?.cells[0] ? `, e.g. ${grid.cells[0]}` : ""}`
    : `Find ${withArticle(levelUnits?.name ?? "unit")}`;
  const sheetSize = { snap, onSnap: setSnap };
  const snapClass = ` dock-${snap}`;
  // The facts under the title at the rail's head, cut at its width; all of them in the checks panel's
  // About this frame, at every size (a phone or a short touch screen hides the line). ("H3 resolution 7" is kept on one line.)
  const facts = [
    project.country,
    `Boundaries: ${[provider, project.version].filter(Boolean).join(" ")}`,
    `Hexagons: H3 resolution ${project.grid.h3_res}`,
    ...(studyArea ? [studyArea] : []),
  ];
  const recordedLevelName = (n: number) => project.levels.find((l) => l.level === n)?.name ?? null;
  // Why compare two or a composite cannot be had (null: it can).
  const modeWhy = {
    compare: defaultKey(data.datasets, "compare", null) ? null : "needs two columns at one level",
    composite: defaultKey(data.datasets, "composite", null) ? null : "needs two columns with a direction at one level",
  };
  const multiDrawn = multiKey ? multi.drawn : null;
  const choropleth = kinds?.choropleth ?? residualMap ?? (multiKey ? multiDrawn?.choropleth ?? null : data.choropleth);
  const figureSource: FigureSource = {
    map: mapHandle,
    boundaries: boundaryCredit(project, provider),
    name: `anora-${(project.country || "map").toLowerCase()}`,
    logId: () => (!kinds && residual && residualMap ? String(residual.id) : null),
    figureKey: (): FigureKey | null => {
      const colour = (v: string) => cssVar(v);
      if (kinds) return kindsFigureKey(kinds, colour);
      if (residual && residualMap) {
        return {
          title: "Residual (SD)", kind: `Test #${residual.id}: ${residual.what}, over the residuals' standard deviation`,
          rows: CLASS_TEXT.map((text, k) => ({ color: colour(`--div-${k + 1}`), text, n: residualMap.units[k]!.length })),
          noData: { text: "Not in the test", n: residualMap.noData.length }, notes: [], source: "Teal: below the fit; brown: above it.",
        };
      }
      if (multiKey) return multiDrawn ? multiFigureKey(multiDrawn, colour) : null;
      return data.drawn?.classes ? singleFigureKey(data.drawn.dataset, data.drawn.shown.column, data.drawn.classes, colour) : null;
    },
    vector: (): VectorLevel[] | null => {
      if (typeof drawLevel !== "number") return null;
      const land = cssVar("--map-plain");
      const line = over(cssVar("--map-line"), land, Number(cssVar("--map-line-opacity")) || 0.6);
      const ch = choropleth && choropleth.level === drawLevel ? choropleth : null;
      const fillOf = new Map<string, string>();
      if (ch) {
        const op = Number(cssVar("--data-opacity")) || 0.88;
        ch.units.forEach((ids, k) => { const c = over(cssVar(`--${ch.palette ?? "data"}-${ch.steps[k]}`), land, op); for (const id of ids) fillOf.set(id, c); });
      }
      const plain = over(cssVar("--map-fill"), land, Number(cssVar("--map-fill-opacity")) || 0.05);
      const none = new Set(ch?.noData ?? []);
      const shown = geometry[drawLevel];
      if (!shown) return null;
      return [
        { fc: shown, fill: (id) => (ch ? fillOf.get(id) ?? null : plain), hatch: (id) => none.has(id), stroke: line, sw: drawLevel <= 0 ? 1.2 : drawLevel === 1 ? 0.8 : 0.4 },
        ...contextGeometry.map((c) => ({ fc: c.geometry, fill: () => null, hatch: () => false, stroke: line, sw: c.level === 0 ? 1.2 : 0.9 })),
      ];
    },
  };
  // The rail's sections: each one's sheet and mark. Explore, Plan, Test and Paper share the
  // conjectures sheet (host "cj"), which shows the one open, or the last one open while hidden.
  if (section && sectionOfTab(section)?.host === "cj") lastCj.current = section;
  const cjSection = lastCj.current;
  const shown = SECTIONS.map((x) => ({ ...x, tabs: courseTabs(x.tabs, course) }));     // the course's tabs: a student's or the lecturer's
  const panels: Record<string, ReactNode> = {
    data: (
      <DataSheet levels={project.levels} names={names} datasets={data.datasets} datasetsError={data.datasetsError}
        shown={data.drawn?.shown ?? null} size={sheetSize} onDatasets={data.load}
        onShow={(k, c) => showLayer(k, c)} onClose={closeSection} announce={announce}
        start={dataStart} kindsShown={kinds?.key ?? null} onKinds={showKinds} onTab={onDataTab}
        onSelectUnit={(id, lv) => (lv === null ? goToCell(id) : goToUnit(id, lv))}
        onFormula={(line, unit) => { setCodeLine({ line, unit }); openSection("code"); }} onLog={() => openView("log")} />
    ),
    cj: (
      <ConjectureSheet size={sheetSize} onClose={closeSection} announce={announce}
        section={cjSection} views={(shown.find((x) => x.id === cjSection)?.tabs ?? []).map((t) => t.id as View)}
        viewOf={(x) => tabOf(x) as View} onView={openTab} start={cjStart} onLog={onLog} onData={() => openSection("data")} datasets={data.datasets}
        mapped={residual?.id ?? null} onMap={mapResidual} onExport={openExport} onExplored={showExplored} onKinds={showKinds} onFollow={onFollow} />
    ),
    code: (
      <Suspense fallback={<div className="sheet" aria-busy="true"><p className="visually-hidden">Loading the code view.</p><Skeleton rows={6} /></div>}>
        <CodeSheet size={sheetSize} onClose={closeSection} announce={announce} onKept={data.load}
          line={codeLine} onLineDone={() => setCodeLine(null)}
          headExtra={
            <button type="button" className="btn btn-small section-whole" onClick={() => setCodeWhole((w) => !w)}>
              {codeWhole ? <><MapIcon size={15} aria-hidden="true" /> Show the map</> : <><Maximize2 size={15} aria-hidden="true" /> Whole width</>}
            </button>
          } />
      </Suspense>
    ),
    ai: <AiPanel onClose={closeSection} announce={announce} onConnected={setAiOn} />,
    settings: <SettingsSheet size={sheetSize} onClose={closeSection} announce={announce} theme={theme} />,
  };
  const marks: Record<string, RailMark | null> = {
    data: data.datasets?.some((d) => !d.retired && (d.unresolved > 0 || d.failed)) ? { kind: "dot", text: "a dataset has keys to decide or failed a check" } : null,
    plan: blinded?.length ? { kind: "lock", text: "outcomes blinded until the plan is sealed" } : null,
    test: nTests > 0 ? { kind: "count", n: nTests, text: `${plural(nTests, "test")} in the log` } : null,
    ai: aiOn ? { kind: "dot", text: "an AI is connected" } : null,
  };
  const sections: RailSection[] = shown.map((x) => ({ ...x, mark: marks[x.id], panel: panels[x.host ?? x.id] }));
  // The palette's actions that belong to a section, listed under its name after its tabs.
  const paletteMore: Record<string, PaletteItem[]> = !paletteOpen ? {} : {
    data: [{ id: "do:lines", group: "Data", label: "Add lines", hint: "roads, rivers, rail: density, distance, buffers", icon: <Route size={15} />, run: () => openView("add") },
      { id: "do:browse", group: "Data", label: "Browse the values as a table", hint: "key B: every variable at the level on the map, as text", icon: <TableProperties size={15} />, run: openBrowse }],
    test: [
      { id: "do:every", group: "Test", label: "Run the test at every unit", hint: "the test shown, or the latest", icon: <Grid3x3 size={15} />, run: () => openCj({ view: "result", action: "every" }) },
      residual
        ? { id: "do:resid", group: "Test", label: "Remove the residual map", hint: `test #${residual.id}`, icon: <MapIcon size={15} />, run: () => mapResidual(null) }
        : { id: "do:resid", group: "Test", label: "Residual map", hint: "of the test shown, or the latest", icon: <MapIcon size={15} />, run: () => openCj({ view: "result", action: "residual" }) },
      { id: "do:rerun", group: "Test", label: "Re-run a JSON file", hint: "a specification, a list or an export", icon: <FileUp size={15} />, run: () => openCj({ view: "log", action: "rerun" }) },
      { id: "do:log-csv", group: "Test", label: "Export the log as CSV", icon: <Download size={15} />, run: () => download(logExportUrl("csv")) },
      { id: "do:log-md", group: "Test", label: "Export the log as Markdown", icon: <Download size={15} />, run: () => download(logExportUrl("md")) },
      { id: "do:log-json", group: "Test", label: "Export the log as JSON", icon: <Download size={15} />, run: () => download(logExportUrl("json")) },
      ...checkItems(checkReg, (check) => openCj({ view: "result", check })),
    ],
  };
  // What the palette offers (built only while it is open: a unit at every level is thousands).
  const paletteItems: PaletteItem[] = !paletteOpen ? [] : [
    ...project.levels.map((l) => ({
      id: `level:${l.level}`, group: "Levels", label: tabText(l.level), hint: l.level ? `${count(l.n_units)}` : undefined,
      icon: <Layers size={15} />, run: () => switchLevel(l.level),
    })),
    { id: "level:hexagons", group: "Levels", label: hexOff ? "Turn the hexagons on (slow in software)" : "Hexagons", hint: count(project.grid.n_cells), icon: <Hexagon size={15} />, run: () => (hexOff ? setSettings({ hexagons: "on" }) : switchLevel("hexagons")) },
    ...shown.flatMap((x) => [
      { id: `section:${x.id}`, group: x.label, label: section === x.id ? `Close ${x.label}` : x.label, hint: x.hint,
        icon: <x.icon size={15} />, run: () => toggleSection(x.id) },
      ...(x.tabs ?? []).map((t) => ({ id: `tab:${t.id}`, group: x.label, label: t.label, hint: t.hint, icon: <x.icon size={15} />, run: () => openView(t.id) })),
      ...(paletteMore[x.id] ?? []),
    ]),
    { id: "do:figure", group: "Maps", label: figureOpen ? "Close the figure sheet" : "Export the map as a figure", hint: "PNG at 300 dpi, SVG or PDF", icon: <ImageDown size={15} />, run: () => (figureOpen ? closeFigure() : openFigure()) },
    { id: "do:link", group: "Maps", label: "Copy a link to this map", hint: "the level, view, selection, data and open section", icon: <Link2 size={15} />, run: () => void copyLink() },
    ...(hasLayers ? [
      { id: "do:compare", group: "Maps", label: "Compare two columns", hint: modeWhy.compare ?? "tertiles of each, 3 × 3 classes", icon: <Blend size={15} />, run: () => showMode("compare") },
      { id: "do:composite", group: "Maps", label: "Composite of columns", hint: modeWhy.composite ?? "mean percentile rank", icon: <Blend size={15} />, run: () => showMode("composite") },
    ] : []),
    { id: "do:export", group: "Actions", label: exportOpen ? "Close the export sheet" : "Export a replication package", icon: <Package size={15} />, run: () => (exportOpen ? closeExport() : openExport()) },
    { id: "do:checks", group: "Actions", label: checksOpen ? "Close the frame checks" : "Frame checks", hint: summary.text, icon: <ListChecks size={15} />, run: toggleChecks },
    { id: "do:theme", group: "Actions", label: theme === "dark" ? "Use the light theme" : "Use the dark theme", icon: theme === "dark" ? <Sun size={15} /> : <Moon size={15} />, run: toggleTheme },
    { id: "do:manual", group: "Actions", label: "The manual", hint: "how to use Anora, served from this computer; a new tab", icon: <ScrollText size={15} />, run: () => window.open(new URL("manual/", document.baseURI).href, "_blank", "noopener") },
    ...(data.datasets ?? []).filter((d) => d.layer && !d.retired).flatMap((d) => d.columns.map((c) => ({
      id: `col:${d.key}:${c.name}`, group: "Data on the map", label: columnTitle(c, c.name), hint: d.file,
      icon: <TableProperties size={15} />, run: () => showLayer(d.key, c.name),
    }))),
    ...project.levels.flatMap((l) => [...(names[l.level]?.values() ?? [])].map((r) => ({
      id: `unit:${l.level}:${r.unit_id}`, group: "Places", label: r.name ?? r.unit_id, hint: levelName(l.level), searchOnly: true,
      icon: <MapPin size={15} />, run: () => goToUnit(r.unit_id, l.level),
    }))),
  ];

  return (
    <div className="app">
      {safe && (
        <p className="safe-line">Safe mode: your settings and CSS are off.{" "}
          <button type="button" className="link" onClick={() => openSection("settings")}>Settings</button></p>
      )}
      <header className="top">
        <RailHead title={label || project.country_name || project.country} label={!!label} facts={facts} />
        <div className="toolbar">
        <div className="levels" role="group" aria-label="Show the map at" ref={levelsEl}>
          {project.levels.map((l) => {
            const n = l.level === 0
              ? (!label && nLevel0 > 1 ? plural(nLevel0, "part") : null)
              : count(l.n_units);
            return (
              <button key={l.level} type="button" className="level-btn" aria-pressed={level === l.level}
                title={l.level === 0 ? tabText(0) : undefined} onClick={() => switchLevel(l.level)}>
                <span className="level-name">{tabText(l.level)}</span>
                {n && <span className="n num">{n}</span>}
              </button>
            );
          })}
          {!hexOff && <button type="button" className="level-btn" aria-pressed={level === "hexagons"}
            onClick={() => switchLevel("hexagons")}
            onPointerEnter={() => setWantHexagons(true)} onFocus={() => setWantHexagons(true)}>
            <span className="level-name">Hexagons</span>
            <span className="n num">{count(project.grid.n_cells)}</span>
          </button>}
        </div>
        <form className="find" role="search" onSubmit={onFindSubmit}>
          <label htmlFor="find-input" className="visually-hidden">Find {findWhat}</label>
          <input id="find-input" ref={findInput} type="search" value={find} autoComplete="off" spellCheck={false}
            list={typeof level === "number" ? "find-options" : undefined}
            placeholder={findPlaceholder} aria-keyshortcuts="/"
            aria-describedby={findNote ? "find-note" : undefined}
            onKeyDown={(e) => {
              if (e.key !== "Escape") return;
              // Esc belongs to the box: it clears it and never closes a sheet.
              e.preventDefault();
              setFind("");
              setFindNote(null);
              setFindMatches(null);
            }}
            onChange={(e) => {
              const v = e.target.value;
              setFind(v);
              setFindNote(null);
              setFindMatches(null);
              // A pick from the option list goes straight to the unit.
              if (typeof level === "number") {
                const hit = findOptions.find((o) => o.label === v);
                if (hit) {
                  setFind("");
                  goToUnit(hit.id, level);
                }
              }
            }} />
          <kbd className="find-key" aria-hidden="true">/</kbd>
          {typeof level === "number" && datalist}
          {findNote && <p id="find-note" className="find-note">{findNote}</p>}
          {findMatches && typeof level === "number" && (
            <div className="find-matches">
              <ul aria-label="Matches">
                {findMatches.options.map((o) => (
                  <li key={o.id}>
                    <button type="button" className="find-match" onClick={() => {
                      setFind("");
                      goToUnit(o.id, level);
                    }}>
                      {o.display} <span className="muted">({o.id})</span>
                    </button>
                  </li>
                ))}
              </ul>
              {findMatches.more > 0 && <p className="note">and {count(findMatches.more)} more: type more of the name.</p>}
            </div>
          )}
        </form>
        <DataPicker datasets={data.datasets} shown={data.drawn?.shown ?? null} onShow={showLayer}
          mode={multiKey && multiKey.mode !== "one" ? multiKey.mode : null} modes={modeWhy} onMode={(m) => showMode(m)} />
        </div>
        <div className="actions">
          {following && followShown && (
            <FollowLine follow={following} pinned={pinned} onPin={() => setPinned((p) => !p)} notDrawn={notDrawn(following, blinded)}
              residualsOn={residual?.id === following.id} onResiduals={() => toggleResiduals(following.id!)} />
          )}
          <button ref={checksButton} type="button" className={`chip chip-${summary.worst?.toLowerCase() ?? "none"}`}
            aria-expanded={checksOpen} aria-controls="checks-panel" onClick={toggleChecks}
            title={summary.worst && summary.worst !== "pass" ? `${summary.text} (${summary.tally})` : undefined}>
            {summary.worst && summary.worst !== "pass" ? <StatusIcon result={summary.worst} /> : null}
            {summary.name ? (
              <span className="chip-text">
                <span className="chip-name">{summary.name}</span><span className="chip-verdict">{summary.text.slice(summary.name.length)}</span>
              </span>
            ) : <span>{summary.worst === null ? (checksError ? "Checks unavailable" : "Checks: running") : summary.text}</span>}
          </button>
          <ChainBadge rev={nTests} announce={announce} />
          <div className="map-tools" role="group" aria-label="This map">
            <button type="button" className="btn map-tool" onClick={() => void copyLink()} aria-live="polite"
              title="Copy a link that reopens this map">
              {copied ? <Check size={15} aria-hidden="true" /> : <Link2 size={15} aria-hidden="true" />}
              <span className="map-tool-text">{copied ? "Copied" : "Copy link"}</span>
            </button>
            <button ref={figureButton} type="button" className="btn map-tool" aria-expanded={figureOpen} aria-controls="figure-panel"
              onClick={() => (figureOpen ? closeFigure() : openFigure())} title="Export the map as a figure (PNG, SVG or PDF)">
              <ImageDown size={15} aria-hidden="true" /><span className="map-tool-text">Figure</span>
            </button>
          </div>
          <button type="button" className="palette-open" onClick={() => setPaletteOpen(true)}
            aria-keyshortcuts={MAC ? "Meta+K" : "Control+K"} aria-label={`Go to a level, a place, a column or an action: ${MAC ? "⌘K" : "Ctrl K"}`}
            title={`Go to anything (${MAC ? "⌘K" : "Ctrl+K"})`}>
            <Search size={15} aria-hidden="true" /><kbd>{MAC ? "⌘K" : "Ctrl K"}</kbd>
          </button>
        </div>
      </header>

      <div className="workspace" data-whole={section === "code" && codeWhole ? "" : undefined}>
        <Rail sections={sections} open={section} onToggle={toggleSection} snap={snap} view={viewText} reader={{ items: READER, onCopyLink: () => void copyLink(),
          onPick: (it) => (it.id === "review" ? openCj({ view: "log", action: "review" }) : it.view ? openView(it.view) : closeSection()) }} />
        <main className="stage" ref={stage} data-waiting={waiting ? "true" : undefined}>
          <MapView
            handle={mapHandle}
            project={project}
            theme={theme}
            level={drawLevel}
            geometry={shownGeometry}
            allGeometry={geometry}
            context={contextGeometry}
            grid={grid}
            selection={mapSelection}
            initialView={{ center: initial.center, zoom: initial.zoom }}
            levelName={levelName}
            cellLabel={cellLabel}
            onHover={(h: HoverInfo | null) => tooltip.current?.show(h)}
            onSelect={onMapSelect}
            onView={(center, zoom) => {
              view.current = { center, zoom };
              if (!applyingAddress.current) writeAddress("replace");
            }}
            onBasemap={setBasemap}
            onDrawn={setDrawn}
            credit={boundaryCredit(project, provider)}
            onFatal={setMapFatal}
            prebuildHexagons={wantHexagons} outlines={hexOff}
            onTapZoom={() => announce("Zoomed in: several areas were under your finger. Tap again to choose one.")}
            choropleth={choropleth}
            hoverDetail={multiDrawn ? (id, lv) => (lv === multiDrawn.level ? multiHover(multiDrawn, id) : null) : undefined}
          />

          {kinds ? (
            <KindsLegend kinds={kinds} onClear={() => showKinds(null)}
              elsewhere={drawLevel !== kinds.level ? { levelName: kinds.levelName, onShow: () => switchLevel(kinds.level) } : null} />
          ) : residual && residualMap ? (
            <ResidualLegend id={residual.id} what={residual.what} choropleth={residualMap} onClear={() => mapResidual(null)}
              elsewhere={drawLevel !== residual.level
                ? { levelName: levelName(residual.level).toLowerCase(), onShow: () => switchLevel(residual.level) } : null} />
          ) : multiKey ? (
            <MultiLegend datasets={data.datasets} mapKey={multiKey} drawn={multiDrawn} error={multi.error} onRetry={multi.retry}
              onKey={(k) => showMode(k.mode as "compare" | "composite", k)} onClear={() => showLayer(null)}
              elsewhere={multiDrawn && drawLevel !== multiDrawn.level
                ? { levelName: levelName(multiDrawn.level).toLowerCase(), onShow: () => switchLevel(multiDrawn.level) } : null} />
          ) : data.drawn?.classes && (
            <Legend dataset={data.drawn.dataset} column={data.drawn.shown.column} classes={data.drawn.classes} onClear={() => showLayer(null)} onMethod={data.setMethod}
              elsewhere={drawLevel !== data.drawn.dataset.level
                ? { levelName: levelName(data.drawn.dataset.level).toLowerCase(), onShow: () => switchLevel(data.drawn!.dataset.level) } : null} />
          )}

          <Tooltip handle={tooltip} stage={stage} />
          <MapDrop onFile={(file) => { setDataStart({ step: "add", n: Date.now(), file }); openSection("data"); }} />

          <div className="status-line">
            <UpdatesLine announce={announce} />
            {waiting && pillShown && <span className="pill pill-loading">Loading</span>}
            {mapFatal && <span className="pill pill-error" role="alert">{mapFatal}</span>}
            {SOFTWARE_GL && level === "hexagons" && (
              <span className="pill pill-software">This browser draws the map in software, without the graphics
                card, so the hexagons will be slow. Its chrome://gpu page shows why.</span>
            )}
            {hexOff && !softwareSeen && (
              <span className="pill software-line" role="note" title="Without the graphics card every frame at the hexagons takes
                seconds; the browser's chrome://gpu page shows why. Browse, in Data, lists the units' values as text.">This
                browser draws the map in software, so the hexagons are off and the units are outlines.
                <button type="button" className="btn btn-small software-browse" onClick={() => openView("datasets")}>Browse</button>
                <button type="button" className="btn btn-small" onClick={() => setSettings({ hexagons: "on" })}>Turn hexagons on</button>
                <button type="button" className="icon-btn" aria-label="Hide this line" title="Hide this line" onClick={() => setSoftwareSeen(true)}><X size={14} /></button>
              </span>
            )}
            {levelError && (
              <span className="pill pill-error">
                The map could not load this level: {levelError}{" "}
                <button type="button" className="btn btn-small" onClick={() => {
                  setGeometryErrors({});
                  setGridError(null);
                }}>Try again</button>
              </span>
            )}
            {gridError && level !== "hexagons" && selection?.kind === "cell" && (
              <span className="pill pill-error">
                Hexagons unavailable: {gridError}{" "}
                <button type="button" className="btn btn-small" onClick={() => setGridError(null)}>Try again</button>
              </span>
            )}
            {data.layerBlinded ? (
              <span className="pill" role="status">Not drawn: the plan is not sealed, and {data.layerBlinded} is a planned outcome, blinded until it is.</span>
            ) : data.layerError && (
              <span className="pill pill-error">
                The data could not be drawn: {data.layerError}{" "}
                <button type="button" className="btn btn-small" onClick={data.load}>Try again</button>
              </span>
            )}
          </div>

          {checksOpen && (
            <div id="checks-panel" className={`dock dock-left${snapClass}`}>
              <ChecksPanel rows={checks} error={checksError} studyArea={project.study_area}
                level0Name={levelName(0)} facts={facts} boundaries={project.boundaries ?? null} titleRef={checksTitle} size={sheetSize}
                onRetry={loadChecks} onClose={closeChecks} />
            </div>
          )}

          {exportOpen && (
            <div id="export-panel" className={`dock dock-left${snapClass}`}>
              <ExportSheet titleRef={exportTitle} size={sheetSize} onClose={closeExport} announce={announce} />
            </div>
          )}

          {figureOpen && (
            <div id="figure-panel" className={`dock dock-left${snapClass}`}>
              <FigureSheet titleRef={figureTitle} size={sheetSize} onClose={closeFigure} announce={announce}
                source={figureSource} hexagons={drawLevel === "hexagons"} />
            </div>
          )}

          {selection?.kind === "unit" && (
            <div className={`dock dock-right${snapClass}`}>
              <UnitCardView card={card && card.unit.unit_id === selection.id && card.unit.level === selection.level ? card : null}
                loading={cardLoading} error={cardError} titleRef={cardTitle} size={sheetSize} levelName={recordedLevelName}
                onRetry={() => setCardAttempt((n) => n + 1)} onPick={goToUnit} onClose={closeCard}
                extra={multiKey
                  ? (multiDrawn && selection.level === multiDrawn.level ? <MultiValue m={multiDrawn} id={selection.id} /> : undefined)
                  : data.drawn?.values && selection.level === data.drawn.dataset.level
                    ? <DataValue dataset={data.drawn.dataset} column={data.drawn.shown.column} value={data.drawn.values[selection.id]} />
                    : undefined} />
            </div>
          )}
          {selection?.kind === "cell" && cellCard && (
            <div className={`dock dock-right${snapClass}`}>
              <CellCardView id={selection.id} res={project.grid.h3_res} units={cellCard.units} nearest={cellCard.nearest} loading={cellCard.loading}
                titleRef={cardTitle} size={sheetSize} onPick={goToUnit} onClose={closeCard} />
            </div>
          )}
        </main>
      </div>

      <p className="visually-hidden" role="status" aria-live="polite" aria-atomic="true">{said}</p>
      <Toasts />
      <Palette open={paletteOpen} onClose={() => setPaletteOpen(false)} items={paletteItems} />
    </div>
  );
}
