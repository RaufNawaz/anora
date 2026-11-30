import { useCallback, useEffect, useMemo, useRef, useState, type FormEvent } from "react";
import { Moon, Sun } from "lucide-react";
import { api, type CheckRow, type Grid, type Project, type UnitCard, type UnitFeatureCollection, type UnitRow } from "./api";
import { capitalise, count, levelLabel } from "./format";
import { readHash, writeHash, type LevelKey } from "./hash";
import MapView, { type ContextLevel, type MapHandle } from "./MapView";
import { CellCardView, ChecksPanel, StatusIcon, UnitCardView, summariseChecks, type LineageItem } from "./Panels";
import { useTheme } from "./theme";
import type { BasemapStatus, BBox, HoverInfo, Selection } from "./types";

const PROVIDER_LABEL: Record<string, string> = { gadm: "GADM", ocha: "OCHA COD-AB", local: "local files" };
const NARROW = "(max-width: 719px)";

function isNarrow(): boolean {
  return window.matchMedia?.(NARROW).matches ?? false;
}

function message(e: unknown): string {
  return e instanceof Error ? e.message : String(e);
}

export default function App() {
  const [initial] = useState(readHash);
  const [theme, toggleTheme] = useTheme();
  const [project, setProject] = useState<Project | null>(null);
  const [fatal, setFatal] = useState<string | null>(null);
  const [level, setLevel] = useState<LevelKey | null>(null);
  const [names, setNames] = useState<Record<number, Map<string, UnitRow>>>({});
  const [geometry, setGeometry] = useState<Record<number, UnitFeatureCollection>>({});
  const [grid, setGrid] = useState<Grid | null>(null);
  const [gridError, setGridError] = useState<string | null>(null);
  const [selection, setSelection] = useState<Selection>(null);
  const [card, setCard] = useState<UnitCard | null>(null);
  const [cardError, setCardError] = useState<string | null>(null);
  const [cardLoading, setCardLoading] = useState(false);
  const [checks, setChecks] = useState<CheckRow[] | null>(null);
  const [checksError, setChecksError] = useState<string | null>(null);
  const [checksOpen, setChecksOpen] = useState(false);
  const [hover, setHover] = useState<HoverInfo | null>(null);
  const [basemap, setBasemap] = useState<BasemapStatus>("loading");
  const [loadingLevel, setLoadingLevel] = useState(false);
  const [find, setFind] = useState("");
  const [findNote, setFindNote] = useState<string | null>(null);

  const mapHandle = useRef<MapHandle>(null);
  const cardTitle = useRef<HTMLHeadingElement>(null);
  const checksTitle = useRef<HTMLHeadingElement>(null);
  const checksButton = useRef<HTMLButtonElement>(null);
  const view = useRef<{ center?: [number, number]; zoom?: number }>({ center: initial.center, zoom: initial.zoom });
  const pendingFit = useRef(false);
  const stage = useRef<HTMLElement>(null);

  // --- loading --------------------------------------------------------------------------------
  useEffect(() => {
    api.project().then((p) => {
      setProject(p);
      const numbers = p.levels.map((l) => l.level);
      const fromHash = initial.level;
      const start: LevelKey =
        fromHash === "hexagons" || (typeof fromHash === "number" && numbers.includes(fromHash))
          ? fromHash
          : numbers.includes(1) ? 1 : (numbers[0] ?? 0);
      setLevel(start);
      if (start === "hexagons" && initial.cell) setSelection({ kind: "cell", id: initial.cell });
      else if (typeof start === "number" && initial.unit) setSelection({ kind: "unit", id: initial.unit, level: start });
      document.title = `${p.country_name ?? p.country}, Anora`;
    }).catch((e) => setFatal(message(e)));
  }, [initial]);

  useEffect(() => {
    if (!project) return;
    api.checks().then(setChecks).catch((e) => setChecksError(message(e)));
    for (const lv of project.levels) {
      api.units(lv.level).then((rows) => {
        setNames((prev) => ({ ...prev, [lv.level]: new Map(rows.map((r) => [r.unit_id, r])) }));
      }).catch(() => { /* names are a convenience: tooltips fall back to ids */ });
    }
  }, [project]);

  // Levels 0 and 1 are drawn as context over the hexagons and over any level finer than 1.
  const contextLevels: number[] = useMemo(() => {
    if (level === null || !project || (typeof level === "number" && level < 2)) return [];
    return project.levels.map((l) => l.level).filter((l) => l <= 1);
  }, [level, project]);
  const needGeometry: number[] = useMemo(() => {
    if (level === null) return [];
    return level === "hexagons" ? contextLevels : [level, ...contextLevels];
  }, [level, contextLevels]);

  useEffect(() => {
    const missing = needGeometry.filter((l) => !geometry[l]);
    if (!missing.length) return;
    setLoadingLevel(true);
    Promise.all(missing.map((l) => api.geometry(l).then((fc) => [l, fc] as const)))
      .then((pairs) => setGeometry((prev) => {
        const next = { ...prev };
        for (const [l, fc] of pairs) next[l] = fc;
        return next;
      }))
      .catch((e) => setFatal(message(e)))
      .finally(() => setLoadingLevel(false));
  }, [needGeometry, geometry]);

  const needGrid = level === "hexagons" || selection?.kind === "cell";
  useEffect(() => {
    if (!needGrid || grid || gridError) return;
    setLoadingLevel(true);
    api.grid().then(setGrid).catch((e) => setGridError(message(e))).finally(() => setLoadingLevel(false));
  }, [needGrid, grid, gridError]);

  // The card for a selected unit.
  const selUnitId = selection?.kind === "unit" ? selection.id : null;
  const selUnitLevel = selection?.kind === "unit" ? selection.level : null;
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
      if (cancelled) return;
      setCard(c);
      if (pendingFit.current && c.unit.bbox) fit(c.unit.bbox);
      if (pendingFit.current) cardTitle.current?.focus();
      pendingFit.current = false;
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
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [selUnitId, selUnitLevel]);

  // --- the address --------------------------------------------------------------------------
  const syncHash = useCallback(() => {
    if (level === null) return;
    writeHash({
      level,
      center: view.current.center,
      zoom: view.current.zoom,
      unit: selection?.kind === "unit" ? selection.id : undefined,
      cell: selection?.kind === "cell" ? selection.id : undefined,
    });
  }, [level, selection]);
  useEffect(syncHash, [syncHash]);

  // --- actions ------------------------------------------------------------------------------
  function fit(b: BBox) {
    const narrow = isNarrow();
    const h = stage.current?.clientHeight ?? window.innerHeight;
    mapHandle.current?.fitBounds(b, narrow
      ? { top: 24, right: 24, bottom: Math.round(h * 0.5), left: 24 }
      : { top: 32, right: 32 + 380, bottom: 32, left: 32 + (checksOpen ? 420 : 0) });
  }

  const levelName = useCallback((lv: number) => {
    const info = project?.levels.find((l) => l.level === lv);
    return capitalise(info?.name ?? `level ${lv}`);
  }, [project]);

  /** Select a unit from the card, the find box or the hexagon card: show its level, fit, focus. */
  function goToUnit(id: string, lv: number) {
    pendingFit.current = true;
    if (isNarrow()) setChecksOpen(false);
    setLevel(lv);
    setSelection({ kind: "unit", id, level: lv });
  }

  function onMapSelect(s: Selection) {
    if (isNarrow()) setChecksOpen(false);
    pendingFit.current = false;
    setSelection(s);
  }

  function switchLevel(next: LevelKey) {
    if (next === level) return;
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
    setHover(null);
    setLevel(next);
    setSelection(keep);
  }

  function closeCard() {
    setSelection(null);
    mapHandle.current?.focus();
  }

  function toggleChecks() {
    setChecksOpen((open) => {
      if (!open && isNarrow()) setSelection(null);
      return !open;
    });
  }

  useEffect(() => {
    if (checksOpen) checksTitle.current?.focus();
  }, [checksOpen]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key !== "Escape") return;
      if (selection) {
        e.preventDefault();
        closeCard();
      } else if (checksOpen) {
        e.preventDefault();
        setChecksOpen(false);
        checksButton.current?.focus();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  });

  useEffect(() => {
    document.documentElement.dataset.basemap = basemap;
  }, [basemap]);

  // --- hexagon helpers ------------------------------------------------------------------------
  const cellIndex = useMemo(() => {
    const m = new Map<string, number>();
    grid?.cells.forEach((c, i) => m.set(c, i));
    return m;
  }, [grid]);

  const finestLevel = project ? Math.max(...project.levels.map((l) => l.level)) : 0;

  const contextGeometry: ContextLevel[] = useMemo(() => contextLevels.flatMap((l) => {
    const g = geometry[l];
    return g ? [{ level: l, geometry: g }] : [];
  }), [contextLevels, geometry]);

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
    return `Hexagon in ${unitName(finestLevel, grid.units[`l${finestLevel}`]?.[i])}`;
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

  // --- find ---------------------------------------------------------------------------------
  const findOptions = useMemo(() => {
    if (typeof level !== "number") return [];
    return [...(names[level]?.values() ?? [])]
      .map((r) => ({ id: r.unit_id, label: `${r.name ?? r.unit_id} (${r.unit_id})`, name: (r.name ?? "").toLowerCase() }))
      .sort((a, b) => a.label.localeCompare(b.label));
  }, [names, level]);

  function tryFind(value: string, submitted: boolean): boolean {
    if (typeof level !== "number") return false;
    const v = value.trim();
    const byLabel = findOptions.find((o) => o.label === v);
    const byName = submitted ? findOptions.find((o) => o.name === v.toLowerCase() || o.id === v) : undefined;
    const hit = byLabel ?? byName;
    if (hit) {
      setFindNote(null);
      setFind("");
      goToUnit(hit.id, level);
      return true;
    }
    if (submitted) setFindNote(v ? `No ${levelName(level).toLowerCase()} named “${v}”.` : null);
    return false;
  }

  function onFindSubmit(e: FormEvent) {
    e.preventDefault();
    tryFind(find, true);
  }

  // --- render -------------------------------------------------------------------------------
  if (fatal) {
    return (
      <div className="fatal" role="alert">
        <h1>The frame could not be loaded</h1>
        <p>{fatal}</p>
        <p>Check that the Anora server is running, then reload this page.</p>
      </div>
    );
  }
  if (!project || level === null) {
    return <div className="fatal" aria-busy="true"><p>Loading the frame.</p></div>;
  }

  const summary = summariseChecks(checks);
  const sa = project.study_area;
  const studyArea = sa
    ? `Study area: ${count(sa.level0_included?.length ?? 0)} level-0 row${(sa.level0_included?.length ?? 0) === 1 ? "" : "s"} included, ${count(sa.level0_excluded?.length ?? 0)} excluded`
    : null;
  const shownGeometry = typeof level === "number" ? geometry[level] ?? null : null;
  const provider = PROVIDER_LABEL[project.provider] ?? project.provider;
  const stageWidth = stage.current?.clientWidth ?? window.innerWidth;
  const levelUnits = typeof level === "number" ? project.levels.find((l) => l.level === level) : undefined;

  return (
    <div className="app">
      <header className="top">
        <div className="ident">
          <h1>{project.country_name ?? project.country}</h1>
          <p className="meta">
            <span>{project.country}</span>
            <span>Boundaries: {provider} {project.version}</span>
            <span>Hexagons: H3{"\u00a0"}resolution{"\u00a0"}{project.grid.h3_res}</span>
            {studyArea && <span>{studyArea}</span>}
          </p>
        </div>
        <div className="actions">
          <button ref={checksButton} type="button" className={`chip chip-${summary.worst?.toLowerCase() ?? "none"}`}
            aria-expanded={checksOpen} aria-controls="checks-panel" onClick={toggleChecks}>
            {summary.worst && summary.worst !== "pass" ? <StatusIcon result={summary.worst} /> : null}
            <span>{summary.worst === null ? (checksError ? "Checks unavailable" : "Checks: running") : summary.text}</span>
          </button>
          <button type="button" className="icon-btn" onClick={toggleTheme}
            aria-label={theme === "dark" ? "Use the light theme" : "Use the dark theme"}
            title={theme === "dark" ? "Use the light theme" : "Use the dark theme"}>
            {theme === "dark" ? <Sun size={18} aria-hidden="true" /> : <Moon size={18} aria-hidden="true" />}
          </button>
        </div>
      </header>

      <div className="toolbar">
        <div className="levels" role="group" aria-label="Show the map at">
          {project.levels.map((l) => (
            <button key={l.level} type="button" className="level-btn" aria-pressed={level === l.level}
              onClick={() => switchLevel(l.level)}>
              <span>{levelLabel(l.name, l.name_plural, l.n_units)}</span>
              <span className="n num">{count(l.n_units)}</span>
            </button>
          ))}
          <button type="button" className="level-btn" aria-pressed={level === "hexagons"}
            onClick={() => switchLevel("hexagons")}>
            <span>Hexagons</span>
            <span className="n num">{count(project.grid.n_cells)}</span>
          </button>
        </div>
        {typeof level === "number" && (
          <form className="find" role="search" onSubmit={onFindSubmit}>
            <label htmlFor="find-input" className="visually-hidden">
              Find a {levelUnits?.name ?? "unit"}
            </label>
            <input id="find-input" type="search" list="find-options" value={find} autoComplete="off"
              placeholder={`Find a ${levelUnits?.name ?? "unit"}`}
              onChange={(e) => {
                setFind(e.target.value);
                setFindNote(null);
                tryFind(e.target.value, false);
              }} />
            <datalist id="find-options">
              {findOptions.map((o) => <option key={o.id} value={o.label} />)}
            </datalist>
            {findNote && <p className="find-note" role="status">{findNote}</p>}
          </form>
        )}
      </div>

      <main className="stage" ref={stage}>
        <MapView
          handle={mapHandle}
          project={project}
          theme={theme}
          level={level}
          geometry={shownGeometry}
          context={contextGeometry}
          grid={grid}
          selection={selection}
          initialView={{ center: initial.center, zoom: initial.zoom }}
          levelName={levelName}
          cellLabel={cellLabel}
          onHover={setHover}
          onSelect={onMapSelect}
          onView={(center, zoom) => {
            view.current = { center, zoom };
            syncHash();
          }}
          onBasemap={setBasemap}
        />

        {hover && (
          <div className="tooltip" aria-hidden="true"
            style={{
              left: hover.x + 14, top: hover.y + 14,
              transform: hover.x > stageWidth - 240 ? "translateX(calc(-100% - 28px))" : undefined,
            }}>
            <div className="tt-title">{hover.title}</div>
            <div className="tt-sub">{hover.subtitle}</div>
          </div>
        )}

        <div className="status-line" aria-live="polite">
          {loadingLevel && <span className="pill">Loading</span>}
          {gridError && <span className="pill pill-error">Hexagons unavailable: {gridError}</span>}
          {basemap === "unavailable" && (
            <span className="pill">Basemap unavailable: the frame is shown on a plain background.</span>
          )}
        </div>

        {checksOpen && (
          <div id="checks-panel" className="dock dock-left">
            <ChecksPanel rows={checks} error={checksError} studyArea={project.study_area}
              level0Label={levelName(0)} titleRef={checksTitle} onClose={() => {
              setChecksOpen(false);
              checksButton.current?.focus();
            }} />
          </div>
        )}

        {selection?.kind === "unit" && (
          <div className="dock dock-right">
            <UnitCardView card={card && card.unit.unit_id === selection.id && card.unit.level === selection.level ? card : null}
              loading={cardLoading} error={cardError} titleRef={cardTitle} onPick={goToUnit} onClose={closeCard} />
          </div>
        )}
        {selection?.kind === "cell" && cellCard && (
          <div className="dock dock-right">
            <CellCardView id={selection.id} res={project.grid.h3_res} units={cellCard.units} nearest={cellCard.nearest} loading={cellCard.loading}
              titleRef={cardTitle} onPick={goToUnit} onClose={closeCard} />
          </div>
        )}
      </main>
    </div>
  );
}
