// The app shell: the project, the level and selection, which sheets are open and the address. Its
// parts: useFrameData, useUnitCard and useMapPlacement (state), Header, FindBox and StatusLine (the
// page around the map), sections.ts (the rail), paletteItems and figureSource.
import { lazy, Suspense, useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { Check, ImageDown, Link2, Map as MapIcon, MapPin, Maximize2 } from "lucide-react";
import { api, SERVER_DID_NOT_ANSWER, type Analyses, type CheckRow, type Project } from "./api";
import { aiApi } from "./aiApi";
import type { CjStart, View } from "./Conjecture";
import { KindsLegend, type KindsMap } from "./Crosswalk";
import { DataPicker, DataSheet, DataValue, useDataLayer, type DataStart, type DataTab } from "./Data";
import { ExportSheet } from "./Export";
import { AiPanel } from "./Ai";
import { FigureSheet } from "./FigureSheet";
import { defaultKey, Legend, multiHover, MultiLegend, MultiValue, residualChoropleth, ResidualLegend, useMulti, type ResidualMap } from "./Maps";
import { areaName, capitalise, columnTitle, count, level0Rows, levelLabel, message, plural, withArticle } from "./format";
import { formatMap, navKey, readHash, sameMap, sameSelection, writeHash, type Col, type LevelKey, type MapKey } from "./hash";
import MapView, { type ContextLevel, type MapHandle } from "./MapView";
import { CellCardView, ChecksPanel, Skeleton, UnitCardView, summariseChecks, useCopied, type LineageItem } from "./Panels";
import Palette, { type PaletteItem } from "./Palette";
import { Rail, type RailMark, type RailSection } from "./Rail";
import { SECTIONS, sectionOfTab } from "./sections";
import FindBox from "./FindBox";
import Header from "./Header";
import StatusLine from "./StatusLine";
import { paletteItems } from "./paletteItems";
import { useFrameData } from "./useFrameData";
import { useUnitCard } from "./useUnitCard";
import { boundaryCredit, figureSource, providerLabel } from "./figureSource";
import { glideMs, useMapPlacement } from "./useMapPlacement";
import { safe } from "./settingsStore";
import { SettingsSheet } from "./Settings";
import { isNarrow, type Snap } from "./sheet";
import { cellBBox } from "./geo";
import Toasts, { announce, LiveRegion, toast } from "./Toasts";
import Tooltip, { type TooltipHandle } from "./Tooltip";
import { useTheme } from "./theme";
import type { BasemapStatus, BBox, HoverInfo, Selection } from "./types";

/** The Code view, with Monaco: loaded the first time it opens, so the map's first paint does not pay for it. */
const CodeSheet = lazy(() => import("./Code"));
/** The conjectures sheet (Explore, Plan, Test, Figures, Paper) and its results' views: loaded the first time one opens. */
const ConjectureSheet = lazy(() => import("./Conjecture").then((m) => ({ default: m.ConjectureSheet })));

/** Below this width only one sheet is open at a time: opening one closes the other. */
const SINGLE = "(max-width: 1023px)";
/** The Loading pill shows only after this long (ms) waiting for the pressed level to be drawn, so
 * a level that is drawn at once never flickers it. */
const PILL_DELAY_MS = 150;

function isSingle(): boolean {
  return window.matchMedia?.(SINGLE).matches ?? false;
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
  const [mapLevel, setMapLevel] = useState<LevelKey | null>(null);
  /** The level the map last reported drawn (MapView's onDrawn). */
  const [drawn, setDrawn] = useState<LevelKey | null>(null);
  const [pillShown, setPillShown] = useState(false);
  const [selection, setSelection] = useState<Selection>(null);
  const [checks, setChecks] = useState<CheckRow[] | null>(null);
  const [checksError, setChecksError] = useState<string | null>(null);
  const [checksOpen, setChecksOpen] = useState(false);
  /** The bottom sheet's height on a narrow screen. */
  const [snap, setSnap] = useState<Snap>("half");
  const [basemap, setBasemap] = useState<BasemapStatus>("loading");
  /** The map could not be made (no WebGL): its sentence replaces the Loading pill. */
  const [mapFatal, setMapFatal] = useState<string | null>(null);
  /** Build the hexagon layer once the reader reaches for its tab (pointer over it, or focus), before the click. */
  const [wantHexagons, setWantHexagons] = useState(false);
  /** The rail's open section (null: none, the map whole), and the tab each section is at (absent: its first). */
  const [section, setSection] = useState<string | null>(null);
  const [tabs, setTabs] = useState<Record<string, string>>({});
  /** The Code view over the whole width, the map hidden. */
  const [codeWhole, setCodeWhole] = useState(false);
  /** The rail's marks: tests in the log, outcomes blinded by the plan, an AI connected. */
  const [nTests, setNTests] = useState(0);
  const [blinded, setBlinded] = useState(false);
  const [aiOn, setAiOn] = useState(false);
  /** What the rail, the palette or an address asked the data sheet to show. */
  const [dataStart, setDataStart] = useState<DataStart | null>(null);
  /** A crosswalk's kinds on the map, in place of any other layer until removed. */
  const [kindsSet, setKinds] = useState<KindsMap | null>(null);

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
  const { names, geometry, geometryErrors, grid, gridError, retryAll, retryGrid } = useFrameData(project, needGeometry, needGrid, drawn !== null);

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
  const [copied, showCopied] = useCopied();
  /** A test's residuals on the map, drawn in place of the dataset column until removed. */
  const [residual, setResidual] = useState<ResidualMap | null>(null);
  const [paletteOpen, setPaletteOpen] = useState(false);
  /** Units picked so far (goToUnit): the find box closes its list of matches on each. */
  const [picks, setPicks] = useState(0);
  /** A line from the Data sheet's formula box, waiting in the Code view to be inserted. */
  const [codeLine, setCodeLine] = useState<{ line: string; unit: string } | null>(null);
  /** A file the Code view opens when it shows next (the Paper section's main.tex). */
  const [codeFile, setCodeFile] = useState<string | null>(null);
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
  const lastOpened = useRef<"card" | "checks" | null>(null);
  const lastHash = useRef<string | null>(null);
  const lastNav = useRef<string | null>(null);
  /** The next level or selection change comes from Back, Forward or a pasted link: no new entry. */
  const fromHistory = useRef(false);
  /** While an address is being applied to the camera, the camera does not write the address. */
  const applyingAddress = useRef(false);
  /** The conjectures section last open: the shared sheet keeps showing it while hidden. */
  const lastCj = useRef("test");

  // --- loading --------------------------------------------------------------------------------
  const startLevel = useCallback((p: Project, asked: LevelKey | undefined): LevelKey => {
    const numbers = p.levels.map((l) => l.level);
    if (asked === "hexagons" || (typeof asked === "number" && numbers.includes(asked))) return asked;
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
    initial.map === null ? null : initial.map?.mode === "one" ? initial.map.cols[0] : undefined, typeof level === "number" ? level : null);
  const multi = useMulti(data.datasets, multiKey);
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
    if (!data.datasets.length && !initial.view && !initial.unit && !initial.cell) openView("add");
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [data.datasets]);
  /** What the map draws, for the address: undefined until the datasets are known. */
  const mapKey: MapKey | null | undefined = multiKey
    ?? (data.drawn ? { mode: "one", cols: [data.drawn.shown] } : data.datasets ? (hasLayers ? null : undefined) : undefined);
  const residualLevelIds = residual ? names[residual.level] : undefined;
  const residualMap = useMemo(() => (residual ? residualChoropleth(residual, residualLevelIds?.keys() ?? []) : null),
    [residual, residualLevelIds]);

  useEffect(() => {
    if (project) loadChecks();
  }, [project, loadChecks]);

  // The rail's marks, read once here and then kept up by the views as they change them. A mark
  // that cannot be read is left off: its section says what went wrong when it is opened.
  const readPlanMark = useCallback(() => {
    api.plan().then((p) => setBlinded(p.state.blinded.length > 0)).catch(() => {});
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

  const { selCard, error: cardError, loading: cardLoading, retry: retryCard } = useUnitCard(selection);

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
    // mapKey is compared by what it says (formatMap), not by identity.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [level, selection, formatMap(mapKey), viewText]);

  useEffect(() => {
    if (level === null) return;
    const key = `${navKey(level, selection)}|${formatMap(mapKey)}`;
    // The map's data first becoming known is not a step of its own.
    const known = formatMap(mapKey) !== "" && lastNav.current?.endsWith("|") === true;
    const mode = lastNav.current === null || lastNav.current === key || fromHistory.current || known ? "replace" : "push";
    fromHistory.current = false;
    lastNav.current = key;
    writeAddress(mode);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [level, selection, formatMap(mapKey), writeAddress]);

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
    if (`${navKey(lv, sel)}|${formatMap(nextMap)}` !== lastNav.current) fromHistory.current = true;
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
  const fit = useMapPlacement({ stage, mapHandle, cardTitle, pendingFit, pendingFocus, pendingReveal, selection, selCard, cardError, grid, gridError, snap, checksOpen });

  // --- actions ------------------------------------------------------------------------------
  const levelName = useCallback((lv: number) => {
    const info = project?.levels.find((l) => l.level === lv);
    return capitalise(info?.name ?? `level ${lv}`);
  }, [project]);

  /** Select a unit from a card, the find box or the hexagon card: show its level, fit, focus. */
  function goToUnit(id: string, lv: number) {
    if (isSingle()) setChecksOpen(false);
    setPicks((n) => n + 1);
    const already = selection?.kind === "unit" && selection.id === id && selection.level === lv;
    pendingFit.current = true;
    pendingFocus.current = true;
    if (already && level === lv) {
      // Nothing changes, so nothing re-renders: fit and focus now if the card is here.
      if (selCard) {
        if (selCard.unit.bbox) fit(selCard.unit.bbox);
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
    if (next === level) return;
    let keep: Selection = null;
    if (selection?.kind === "unit" && typeof next === "number") {
      if (next === selection.level) keep = selection;
      else if (next < selection.level && selCard) {
        const a = selCard.ancestors.find((x) => x.level === next);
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
    // Back to where it is opened from: the log, under Test.
    document.querySelector<HTMLElement>('.rail-item[data-section="test"]')?.focus();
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

  /** The address on the clipboard: the level, view, selection and data (not the class method, kept in localStorage). */
  async function copyLink() {
    try {
      await navigator.clipboard.writeText(window.location.href);
      showCopied();
      toast("Link copied", true, "Link copied. It reopens the level, the view, the selection and the data drawn; how the classes are cut stays with this browser.");
    } catch {
      toast("The link could not be copied", false, `The link could not be copied; it is the page's address: ${window.location.href}`);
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
    if (b[0] <= b[2]) window.setTimeout(() => fit(b), glideMs() + 20);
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
  // "/" goes to the find box. The find box handles its own Esc (it clears the box).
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
      // Placed at once the first time; it slides from then on.
      if (box.dataset.pill === undefined) {
        box.dataset.pill = "";
        requestAnimationFrame(() => requestAnimationFrame(() => { box.dataset.slide = ""; }));
      }
    };
    place();
    const ro = new ResizeObserver(place);
    ro.observe(box);
    return () => ro.disconnect();
  }, [shell, level, project]);

  // The palette's places, a unit at every level (thousands): built when it opens or the names change, not per render,
  // so the palette folds each label once (Palette's cache is per item).
  const goToUnitNow = useRef(goToUnit);
  goToUnitNow.current = goToUnit;
  const placeItems: PaletteItem[] = useMemo(() => (!paletteOpen || !project ? [] : project.levels.flatMap((l) =>
    [...(names[l.level]?.values() ?? [])].map((r) => ({
      id: `unit:${l.level}:${r.unit_id}`, group: "Places", label: r.name ?? r.unit_id, hint: levelName(l.level), searchOnly: true,
      icon: <MapPin size={15} />, run: () => goToUnitNow.current(r.unit_id, l.level),
    })))), [paletteOpen, project, names, levelName]);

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
  const provider = providerLabel(project);
  const levelUnits = typeof level === "number" ? project.levels.find((l) => l.level === level) : undefined;
  const findWhat = level === "hexagons" ? "a hexagon by its H3 id" : withArticle(levelUnits?.name ?? "unit");
  const findPlaceholder = level === "hexagons"
    ? `H3 hexagon id${grid?.cells[0] ? `, e.g. ${grid.cells[0]}` : ""}`
    : `Find ${withArticle(levelUnits?.name ?? "unit")}`;
  const sheetSize = { snap, onSnap: setSnap };
  const snapClass = ` dock-${snap}`;
  // The header's second line; on a phone (or a short touch screen) it is hidden and the same
  // facts open the checks panel instead. ("H3 resolution 7" is kept on one line.)
  const facts = [
    project.country,
    `Boundaries: ${provider} ${project.version}`,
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
  const figure = figureSource({ map: mapHandle, project, kinds, residual, residualMap, multiKey, multiDrawn, drawn: data.drawn,
    choropleth, level: drawLevel, geometry, context: contextGeometry });
  // The rail's sections: each one's sheet and mark. Explore, Plan, Test, Figures and Paper share the
  // conjectures sheet (host "cj"), which shows the one open, or the last one open while hidden.
  if (section && sectionOfTab(section)?.host === "cj") lastCj.current = section;
  const cjSection = lastCj.current;
  const panels: Record<string, ReactNode> = {
    data: (
      <DataSheet levels={project.levels} boundaries={`${provider} ${project.version}`} names={names} datasets={data.datasets} datasetsError={data.datasetsError}
        shown={data.drawn?.shown ?? null} size={sheetSize} onDatasets={data.load}
        onShow={(k, c) => showLayer(k, c)} onClose={closeSection} announce={announce}
        start={dataStart} kindsShown={kinds?.key ?? null} onKinds={showKinds} onTab={onDataTab}
        onSelectUnit={(id, lv) => (lv === null ? goToCell(id) : goToUnit(id, lv))}
        onFormula={(line, unit) => { setCodeLine({ line, unit }); openSection("code"); }} />
    ),
    cj: (
      <Suspense fallback={<div className="sheet" aria-busy="true"><p className="visually-hidden">Loading the section.</p><Skeleton rows={6} /></div>}>
        <ConjectureSheet size={sheetSize} onClose={closeSection} announce={announce} listed={data.listed}
          section={cjSection} views={(SECTIONS.find((x) => x.id === cjSection)?.tabs ?? []).map((t) => t.id as View)}
          viewOf={(x) => tabOf(x) as View} onView={openTab} start={cjStart} onLog={onLog} onData={() => openSection("data")}
          mapped={residual?.id ?? null} onMap={mapResidual} onExport={openExport} onExplored={showExplored} onKinds={showKinds}
          onCodeFile={(path) => { setCodeFile(path); openSection("code"); }} />
      </Suspense>
    ),
    code: (
      <Suspense fallback={<div className="sheet" aria-busy="true"><p className="visually-hidden">Loading the code view.</p><Skeleton rows={6} /></div>}>
        <CodeSheet size={sheetSize} onClose={closeSection} announce={announce} onKept={data.load}
          line={codeLine} onLineDone={() => setCodeLine(null)} file={codeFile} onFileDone={() => setCodeFile(null)}
          headExtra={
            <button type="button" className="btn btn-small section-whole" onClick={() => setCodeWhole((w) => !w)}>
              {codeWhole ? <><MapIcon size={15} aria-hidden="true" /> Show the map</> : <><Maximize2 size={15} aria-hidden="true" /> Whole width</>}
            </button>
          } />
      </Suspense>
    ),
    ai: <AiPanel size={sheetSize} onClose={closeSection} announce={announce} onConnected={setAiOn} />,
    settings: <SettingsSheet size={sheetSize} onClose={closeSection} announce={announce} theme={theme} />,
  };
  const marks: Record<string, RailMark | null> = {
    data: data.datasets?.some((d) => d.unresolved > 0 || d.failed) ? { kind: "dot", text: "a dataset has keys to decide or failed a check" } : null,
    plan: blinded ? { kind: "lock", text: "outcomes blinded until the plan is sealed" } : null,
    test: nTests > 0 ? { kind: "count", n: nTests, text: `${plural(nTests, "test")} in the log` } : null,
    ai: aiOn ? { kind: "dot", text: "an AI is connected" } : null,
  };
  const sections: RailSection[] = SECTIONS.map((x) => ({ ...x, mark: marks[x.id], panel: panels[x.host ?? x.id] }));
  // Built only while the palette is open: a unit at every level is thousands.
  const offered = !paletteOpen ? [] : paletteItems({
    project, section, residual, figureOpen, exportOpen, checksOpen, checksText: summary.text, theme, hasLayers, modeWhy,
    datasets: data.datasets, places: placeItems, tabText, switchLevel, toggleSection, openView, openCj, mapResidual,
    toggleFigure: () => (figureOpen ? closeFigure() : openFigure()), copyLink: () => void copyLink(), showMode: (m) => showMode(m),
    toggleExport: () => (exportOpen ? closeExport() : openExport()), toggleChecks, toggleTheme, showLayer,
  });

  return (
    <div className="app">
      {safe && (
        <p className="safe-line">Safe mode: your settings and CSS are off.{" "}
          <button type="button" className="link" onClick={() => openSection("settings")}>Settings</button></p>
      )}
      <Header title={label || project.country_name || project.country} ownLabel={!!label} facts={facts}
        summary={summary} checksError={checksError} checksOpen={checksOpen} checksButton={checksButton} onChecks={toggleChecks}
        onPalette={() => setPaletteOpen(true)} theme={theme} onTheme={toggleTheme} />

      <div className="toolbar">
        <div className="levels" role="group" aria-label="Show the map at" ref={levelsEl}>
          {project.levels.map((l) => {
            const n = l.level === 0
              ? (!label && nLevel0 > 1 ? plural(nLevel0, "part") : null)
              : count(l.n_units);
            return (
              <button key={l.level} type="button" className="level-btn" aria-pressed={level === l.level}
                onClick={() => switchLevel(l.level)}>
                <span className="level-name">{tabText(l.level)}</span>
                {n && <span className="n num">{n}</span>}
              </button>
            );
          })}
          <button type="button" className="level-btn" aria-pressed={level === "hexagons"}
            onClick={() => switchLevel("hexagons")}
            onPointerEnter={() => setWantHexagons(true)} onFocus={() => setWantHexagons(true)}>
            <span className="level-name">Hexagons</span>
            <span className="n num">{count(project.grid.n_cells)}</span>
          </button>
        </div>
        <FindBox key={String(level)} level={level} units={typeof level === "number" ? names[level] : undefined}
          inputRef={findInput} what={findWhat} placeholder={findPlaceholder}
          lname={typeof level === "number" ? levelName(level).toLowerCase() : ""}
          many={levelLabel(levelUnits?.name ?? null, levelUnits?.name_plural ?? null, 2).toLowerCase()}
          h3Res={project.grid.h3_res} grid={grid ? cellIndex : null} onUnit={goToUnit} onCell={goToCell}
          picks={picks} />
        <DataPicker datasets={data.datasets} shown={data.drawn?.shown ?? null} onShow={showLayer} levelName={levelName}
          mode={multiKey && multiKey.mode !== "one" ? multiKey.mode : null} modes={modeWhy} onMode={(m) => showMode(m)} />
        <div className="map-tools" role="group" aria-label="This map">
          <button type="button" className="btn map-tool" onClick={() => void copyLink()}
            title="Copy a link to this level, view, selection and data (the class method stays with this browser)">
            {copied ? <Check size={15} aria-hidden="true" /> : <Link2 size={15} aria-hidden="true" />}
            <span className="map-tool-text">{copied ? "Copied" : "Copy link"}</span>
          </button>
          <button ref={figureButton} type="button" className="btn map-tool" aria-expanded={figureOpen} aria-controls="figure-panel"
            onClick={() => (figureOpen ? closeFigure() : openFigure())} title="Export the map as a figure (PNG, SVG or PDF)">
            <ImageDown size={15} aria-hidden="true" /><span className="map-tool-text">Figure</span>
          </button>
        </div>
      </div>

      <div className="workspace" data-whole={section === "code" && codeWhole ? "" : undefined}>
        <Rail sections={sections} open={section} onToggle={toggleSection} snap={snap} />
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
            credit={boundaryCredit(project)}
            onFatal={setMapFatal}
            prebuildHexagons={wantHexagons}
            onTapZoom={() => announce("Zoomed in: several areas were under your finger. Tap again to choose one.")}
            choropleth={choropleth}
            hoverDetail={multiDrawn ? (id, lv) => (lv === multiDrawn.level ? multiHover(multiDrawn, id) : null) : undefined}
          />

          {kinds ? (
            <KindsLegend kinds={kinds} onClear={() => showKinds(null)}
              elsewhere={drawLevel !== kinds.level ? { levelName: kinds.levelName, onShow: () => switchLevel(kinds.level) } : null} />
          ) : residual && residualMap ? (
            <ResidualLegend id={residual.id} choropleth={residualMap} onClear={() => mapResidual(null)}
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

          <StatusLine loading={waiting && pillShown} mapFatal={mapFatal} hexagons={level === "hexagons"}
            levelError={levelError} onRetryLevel={retryAll}
            gridError={level !== "hexagons" && selection?.kind === "cell" ? gridError : null} onRetryGrid={retryGrid}
            layerError={data.layerError} onRetryLayer={data.load} basemapUnavailable={basemap === "unavailable"} />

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
                source={figure} hexagons={drawLevel === "hexagons"} />
            </div>
          )}

          {selection?.kind === "unit" && (
            <div className={`dock dock-right${snapClass}`}>
              <UnitCardView card={selCard}
                loading={cardLoading} error={cardError} titleRef={cardTitle} size={sheetSize} levelName={recordedLevelName}
                onRetry={retryCard} onPick={goToUnit} onClose={closeCard}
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

      <LiveRegion />
      <Toasts />
      <Palette open={paletteOpen} onClose={() => setPaletteOpen(false)} items={offered} />
    </div>
  );
}
