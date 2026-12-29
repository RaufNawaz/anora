// Datasets: the sheet that adds a table to the frame (upload, preview, match, confirm one by one,
// import, checks) and lists the imported ones; the choropleth's classes, its legend, and the value
// on a unit's card. The server does the reading, matching and checking (src/anora/ingest); this
// file only shows what it answers and sends a person's verdicts back, one row at a time.
//
// The owner's rules (docs/PLAN_PHASE_2_3.md, slice 1): every fuzzy match is confirmed one by one,
// never in bulk (one keystroke may confirm the focused row); unmatched and ambiguous rows are
// always shown and can be left out on purpose or confirmed to a chosen unit; a dataset with
// unresolved keys writes no layer; nothing here says what the values mean. A parent value the file
// spells differently is mapped with one keystroke per value, its rows listed first (ParentMap.tsx,
// decision 18). Every kind of file comes in through one drop zone (DropZone.tsx: here and on the map) and goes
// to its importer: a table to matching or to points, a raster, polygons and lines to their steps (AddSteps.tsx,
// Lines.tsx). Each dataset's card shows its health (Health.tsx) and its codebook, edited there (Codebook.tsx).
import { lazy, Suspense, useCallback, useEffect, useMemo, useRef, useState, type FormEvent, type KeyboardEvent, type Ref } from "react";
import { Download, Sigma } from "lucide-react";
import { NO_POINTS, PointsFields, pointsBody, pointsMissing, PolygonsStep, RasterStep, type PointsChoice } from "./AddSteps";
import { BrowseTable } from "./Browse";
import { codeApi, type CodeState } from "./codeApi";
import { BoundaryYears, type KindsMap } from "./Crosswalk";
import { LinesStep } from "./Lines";
import { ParentMap } from "./ParentMap";
import { Discarded, Removal, useUsage } from "./Remove";
import { CodebookEditor } from "./Codebook";
import { HealthLine, useHealth } from "./Health";
import { StudyHome } from "./StudyHome";
import { api, type AddResult, type Codebook, type Dataset, type ListedDataset, type LevelInfo, type MatchRequest, type MatchRow, type MatchTable, type Preview, type UnitRow } from "./api";
import { capitalise, count, folded, levelLabel, plural, sortChecks } from "./format";
import type { Choropleth } from "./MapView";
import { CheckList, Failure, Sheet, SheetHead, Skeleton, type SheetSize } from "./Panels";
import { FileDrop, formatName, ReadAgain, READINGS, refusal, tooLarge, type FilePreview, type Reading } from "./DropZone";
import { toast } from "./Toasts";
import { classify, classNote, CLASS_METHODS, placeName, type ClassMethod, type Classes } from "./classes";
import { setSettings, useSettings } from "./settingsStore";
import "./data.css";

/** How many units the "another unit" search lists when the text fits several. */
const PICK_LIST_LIMIT = 8;
/** Preview rows shown (the server sends up to 20). */
const PREVIEW_ROWS = 6;

const nf = new Intl.NumberFormat("en-US", { maximumFractionDigits: 3 });

/** A value as the legend and the card show it. */
export function figure(v: number): string {
  return nf.format(v);
}

function message(e: unknown): string {
  return e instanceof Error ? e.message : String(e);
}

/** A message as a sentence: capitalised, unless it starts with a file's name ("pop.csv is not UTF-8"). */
function sentence(text: string): string {
  return /^\S+\.\w+\b/.test(text) ? text : capitalise(text);
}

// --- the classes (classes.ts) --------------------------------------------------------------------

export { classify, CLASSES, type Classes } from "./classes";

/** The bounds of class k as words: "10 to under 20", the last "40 to 52" (after its place, for sd, box and
 * percentile classes). */
export function classText(c: Classes, k: number): string {
  const lo = c.breaks[k]!, place = placeName(c, k), at = place && `${place}: `;
  if (k < c.breaks.length - 1) return `${at}${figure(lo)} to under ${figure(c.breaks[k + 1]!)}`;
  return at + (lo === c.max ? figure(lo) : `${figure(lo)} to ${figure(c.max)}`);
}

/** A column's name as the codebook labels it, with its unit when one is recorded. */
export function columnTitle(c: Codebook | undefined, name: string): string {
  const label = c?.label?.trim() || name;
  return c?.unit?.trim() ? `${label} (${c.unit.trim()})` : label;
}

// --- the column on the map ----------------------------------------------------------------------

/** The dataset column on the map, kept in the project (build/view.json through GET and PUT /api/view, so each project
 * reopens on its own column on any port and under the launcher: SPEC_SETTINGS Call 7). The browser's old key, one per
 * origin, is moved once into the first project opened that has its column, then removed (guarded: storage can throw). */
const OLD_LAYER_KEY = "anora.layer";
export type Shown = { key: string; column: string };

function oldLayer(): Shown | null {
  try {
    const v = JSON.parse(window.localStorage.getItem(OLD_LAYER_KEY) ?? "null") as Shown | null;
    return v && typeof v.key === "string" && typeof v.column === "string" ? v : null;
  } catch {
    return null;
  }
}

function storeLayer(v: Shown | null) {
  api.setView(v).catch(() => { /* not kept (a read-only project or page); the choice still applies to this page */ });
}

/** Whether the plan's outcome blinding withholds this column (the server's rule, server/plan_routes.py: the column's
 * name is a blinded variable, or the column is "value", its dataset's one variable, and the dataset's key is), and
 * the sentence said in place of its values, so the map never asks for what the server would refuse. */
export function blindedColumn(blinded: string[], col: Shown): string | null {
  const hit = blindedName(blinded, col);
  return hit === null ? null : `${hit} is a planned outcome, blinded until the plan is sealed`;
}

/** The blinded variable a column is (blindedColumn's rule), or null. */
export function blindedName(blinded: string[], col: Shown): string | null {
  return blinded.includes(col.column) ? col.column : col.column === "value" && blinded.includes(col.key) ? col.key : null;
}

/** The project's datasets (listed once `ready`), the column chosen for the map, its values at its
 * dataset's level and their classes. A choice whose dataset has no layer (any more) is dropped. `blinded`: the
 * variables the plan blinds (null until known: no values are asked for before). */
export function useDataLayer(ready: boolean, fromAddress?: Shown | null, mapLevel: number | null = null, blinded: string[] | null = []) {
  const [listed, setDatasets] = useState<ListedDataset[] | null>(null);
  // A layer measured at every level (lines, points, rasters) is drawn at the map's level (the
  // last numbered one over the hexagons); a bridged one at its crosswalk's.
  const lastLevel = useRef(1);
  if (mapLevel !== null) lastLevel.current = mapLevel;
  const everyLevel = lastLevel.current;
  const datasets: Dataset[] | null = useMemo(() => listed?.map((d) => (d.level !== null ? d as Dataset
    : { ...d, level: typeof d.options?.level === "number" ? d.options.level : everyLevel })) ?? null, [listed, everyLevel]);
  const [datasetsError, setDatasetsError] = useState<string | null>(null);
  // A link that names the column (or none) wins over the one the project keeps, and so does a choice made before it
  // answers.
  const [shown, setShown] = useState<Shown | null>(() => (fromAddress !== undefined ? fromAddress : null));
  const chosen = useRef(fromAddress !== undefined);
  const [layer, setLayer] = useState<(Shown & { values: Record<string, number | null> }) | null>(null);
  const [layerError, setLayerError] = useState<string | null>(null);

  const load = useCallback(() => {
    setDatasetsError(null);
    api.datasets().then(setDatasets).catch((e) => setDatasetsError(message(e)));
  }, []);
  useEffect(() => {
    if (ready) load();
  }, [ready, load]);
  useEffect(() => {
    if (!ready) return;
    let cancelled = false;
    api.view().then(async (v) => {
      let kept = v.layer;
      const old = oldLayer();
      if (!v.stored && old) {      // the browser's old key, once per project: moved where the project has its column
        const moved = await api.setView(old).catch(() => null);
        if (moved?.layer) {
          kept = moved.layer;
          try { window.localStorage.removeItem(OLD_LAYER_KEY); } catch { /* */ }
        }
      }
      if (!cancelled && !chosen.current && kept) setShown(kept);
    }).catch(() => { /* none kept: none drawn */ });
    return () => {
      cancelled = true;
    };
  }, [ready]);

  const dataset = shown ? datasets?.find((d) => d.key === shown.key && d.layer && d.columns.some((c) => c.name === shown.column)) ?? null : null;
  const blindKey = blinded?.join("\u0001") ?? null;
  useEffect(() => {
    if (!shown || !datasets || blinded === null) return;
    if (!dataset) {
      setShown(null);              // the server drops a column the project no longer has when it reads build/view.json
      return;
    }
    let cancelled = false;
    setLayerError(blindedColumn(blinded, shown));
    if (blindedColumn(blinded, shown)) {
      setLayer(null);              // values read before the plan blinded the column are not drawn either
      return;
    }
    api.layer(shown.key, shown.column, dataset.level).then((values) => {
      if (!cancelled) setLayer({ ...shown, values });
    }).catch((e) => {
      if (!cancelled) setLayerError(message(e));
    });
    return () => {
      cancelled = true;
    };
    // `blindKey` stands for `blinded`.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [shown, datasets, dataset, blindKey]);

  const values = shown && layer && layer.key === shown.key && layer.column === shown.column ? layer.values : null;
  // How the map's classes are cut: a setting (settingsStore.ts), kept for every project; the column drawn is the
  // project's own (build/view.json, above).
  const method = useSettings().classes;
  const setMethod = useCallback((m: ClassMethod) => setSettings({ classes: m }), []);
  const classes = useMemo(() => (values ? classify(values, method) : null), [values, method]);
  const choropleth: Choropleth | null = useMemo(() => (classes && dataset
    ? { level: dataset.level, steps: classes.steps, units: classes.units, noData: classes.noData, palette: classes.palette }
    : null), [classes, dataset]);

  /** Choose a column to draw (key null: none); returns its dataset. */
  function choose(key: string | null, column = ""): Dataset | null {
    const d = datasets?.find((x) => x.key === key) ?? null;
    const next = key && d ? { key, column } : null;
    chosen.current = true;
    setShown(next);
    storeLayer(next);
    return d;
  }

  return {
    datasets, datasetsError, load, choose, choropleth, method, setMethod,
    layerError: shown ? layerError : null,
    /** The blinded variable the one column drawn is, while the plan is not sealed: no retry can draw it. */
    layerBlinded: shown && blinded ? blindedName(blinded, shown) : null,
    /** What is drawn: the choice, its dataset, and (once they arrive) its values and classes. */
    drawn: shown && dataset ? { shown, dataset, values, classes } : null,
  };
}

/** The data picker's option value: a dataset key and a column, joined by a character neither has. */
const SEP = "\u0000";

/** The picker's values for the modes that draw several columns. */
const MODE = "";

/** "Data" in the toolbar: every imported column, to draw one (or none), and the modes that draw
 * several (compare two, composite; each says why when it cannot be had). Shown once there is one. */
export function DataPicker(props: {
  datasets: Dataset[] | null;
  shown: Shown | null;
  onShow: (key: string | null, column?: string) => void;
  mode?: "compare" | "composite" | null;
  /** Why a mode cannot be had (null: it can). */
  modes?: { compare: string | null; composite: string | null };
  onMode?: (m: "compare" | "composite") => void;
}) {
  const sets = props.datasets?.filter((d) => d.layer && !d.retired) ?? [];
  if (!sets.length) return null;
  return (
    <label className="data-pick">
      <span>Data</span>
      <select value={props.mode ? `${MODE}${props.mode}` : props.shown ? `${props.shown.key}${SEP}${props.shown.column}` : ""}
        onChange={(e) => {
          const v = e.target.value;
          if (v.startsWith(MODE)) {
            props.onMode?.(v.slice(1) as "compare" | "composite");
            return;
          }
          const [k, c] = v.split(SEP);
          props.onShow(k || null, c ?? "");
        }}>
        <option value="">None</option>
        {props.modes && (
          <optgroup label="Several columns">
            <option value={`${MODE}compare`} disabled={!!props.modes.compare}>Compare two{props.modes.compare ? ` (${props.modes.compare})` : ""}</option>
            <option value={`${MODE}composite`} disabled={!!props.modes.composite}>Composite{props.modes.composite ? ` (${props.modes.composite})` : ""}</option>
          </optgroup>
        )}
        {sets.map((d) => (
          <optgroup key={d.key} label={`${d.key} (${d.file})`}>
            {d.columns.map((c) => <option key={c.name} value={`${d.key}${SEP}${c.name}`}>{columnTitle(c, c.name)}</option>)}
          </optgroup>
        ))}
      </select>
    </label>
  );
}

// --- the legend and the card ---------------------------------------------------------------------

/** The map's key: the classes with their bounds and counts, the hatch for no data, and where the
 * values come from. Set in the text face, like a figure's key. */
export function Legend(props: {
  dataset: Dataset;
  column: string;
  classes: Classes;
  /** The legend's level is not the one on the map: a way to show it. */
  elsewhere: { levelName: string; onShow: () => void } | null;
  onClear: () => void;
  onMethod: (m: ClassMethod) => void;
}) {
  const { classes: c, dataset: d } = props;
  const col = d.columns.find((x) => x.name === props.column);
  return (
    <section className="legend" aria-labelledby="legend-title">
      <div className="legend-head">
        <h2 id="legend-title">{columnTitle(col, props.column)}</h2>
        <button type="button" className="link legend-clear" onClick={props.onClear}>Remove from the map</button>
      </div>
      {props.elsewhere ? (
        <p className="legend-note">Drawn at the {props.elsewhere.levelName} level.{" "}
          <button type="button" className="link" onClick={props.elsewhere.onShow}>Show it</button></p>
      ) : null}
      <p className="legend-kind">
        <select className="cj-tf" value={c.method} aria-label="How the classes are cut" onChange={(ev) => props.onMethod(ev.target.value as ClassMethod)}>
          {CLASS_METHODS.map((m) => <option key={m.value} value={m.value}>{m.label}</option>)}
        </select>{classNote(c) ? ` (${classNote(c)})` : ""}</p>
      <ul className="legend-rows">
        {c.breaks.map((_, k) => (
          <li key={k}>
            <span className="swatch" style={{ background: `var(--${c.palette}-${c.steps[k]})` }} aria-hidden="true" />
            <span className="legend-bounds">{classText(c, k)}</span>
            <span className="legend-n num">{count(c.units[k]!.length)}</span>
          </li>
        ))}
        <li>
          <span className="swatch swatch-none" aria-hidden="true" />
          <span className="legend-bounds">No data</span>
          <span className="legend-n num">{count(c.noData.length)}</span>
        </li>
      </ul>
      <p className="legend-source">Source: {d.file}</p>
    </section>
  );
}

/** The dataset's value for the unit on its card, where it comes from, and the codebook's caveat. */
export function DataValue(props: { dataset: Dataset; column: string; value: number | null | undefined }) {
  const { dataset: d } = props;
  const col = d.columns.find((x) => x.name === props.column);
  const has = typeof props.value === "number" && Number.isFinite(props.value);
  return (
    <section className="card-section data-value" aria-labelledby="card-data">
      <h3 id="card-data">{columnTitle(col, props.column)}</h3>
      <dl className="facts">
        <div><dt>Value</dt><dd className={has ? "num" : undefined}>{has ? figure(props.value as number) : "no data"}</dd></div>
        {col?.year?.trim() ? <div><dt>Year</dt><dd>{col.year.trim()}</dd></div> : null}
        <div><dt>Source</dt><dd>{d.file}, column {props.column}</dd></div>
      </dl>
      <p className="note">{col?.caveat?.trim()
        ? <><span className="ref-label">Caveat (codebook):</span> {col.caveat.trim()}</>
        : "The codebook records no caveat for this column."}</p>
    </section>
  );
}

// --- the sheet -----------------------------------------------------------------------------------

type Step =
  /** The Study home (StudyHome.tsx): where Data opens once a dataset exists. */
  | { kind: "home" }
  | { kind: "start" }
  /** file: kept to read another of its sheets. */
  | { kind: "preview"; preview: FilePreview; file: File }
  | { kind: "raster"; preview: FilePreview }
  | { kind: "polygons"; preview: FilePreview; file?: File }
  | { kind: "lines"; preview: Preview }
  | { kind: "boundary"; preview: Preview | null }
  /** units: the old units of a crosswalk, for a bridged table (else the level's units). */
  | { kind: "match"; key: string; level: number; table: MatchTable; origin: Map<string, Group>; units?: UnitOption[] }
  | { kind: "imported"; key: string; table: MatchTable }
  /** dataset null: every variable at the level (Browse all variables). */
  | { kind: "browse"; dataset: string | null; level: number | null }
  /** Choose a file to add (the drop); retry: a CSV whose preview failed, to read in a reading chosen. */
  | { kind: "add"; retry?: File };

/** The data sheet's tabs: the Study home, the datasets (and Browse), adding a file, boundary years; also their address
 * (`view=`). */
export type DataTab = "home" | "datasets" | "add" | "boundary";

/** What the rail, the palette, an address or the map's drop zone asks of the data sheet: a tab, and a file to add
 * (dropped on the map) or Browse (the key "b"); `n` makes each new. */
export interface DataStart { step: DataTab; n: number; file?: File; /** Browse every variable, starting at this level (null: the finest). */ browse?: number | null }

const DATA_TABS: { tab: DataTab; text: string }[] = [
  { tab: "home", text: "Home" }, { tab: "datasets", text: "Datasets" }, { tab: "add", text: "Add data" }, { tab: "boundary", text: "Boundary years" },
];

/** A tab's first step; Data opens on the Study home (Add data instead while the project has no dataset). */
const stepOf = (t: DataTab | undefined, browse?: number | null): Step => (browse !== undefined ? { kind: "browse", dataset: null, level: browse }
  : t === "boundary" ? { kind: "boundary", preview: null } : t === "add" ? { kind: "add" } : t === "datasets" ? { kind: "start" } : { kind: "home" });

/** Only a table's matches can be reviewed from its pinned file (lines have none; a bridged
 * table's are matched again from Boundary years). */
const isTable = (d: { kind?: string } | null | undefined) => !d?.kind || d.kind === "table";

type Group = "confirm" | "ambiguous" | "unmatched" | "decided" | "exact";

const GROUPS: { group: Group; title: string; note: string }[] = [
  { group: "confirm", title: "To confirm", note: "No exact match; the closest units, with how alike the names are (1 is identical). Confirm one, choose another unit, or leave the key out." },
  { group: "ambiguous", title: "Ambiguous", note: "Several units carry this name. Confirm the one meant, or leave the key out." },
  { group: "unmatched", title: "Unmatched", note: "No unit is close. Choose a unit, or leave the key out." },
  { group: "decided", title: "Decided earlier", note: "Verdicts saved in this project's matches file, replayed. Each can be changed." },
];

const rowId = (r: { source_key: string; source_parent: string }) => `${r.source_key}\u0000${r.source_parent}`;

function groupOf(r: MatchRow): Group {
  if (r.how === "exact_code" || r.how === "exact_name") return "exact";
  if (r.how === "confirmed" || r.how === "rejected") return "decided";
  if (r.how === "ambiguous") return "ambiguous";
  return r.suggestions.length ? "confirm" : "unmatched";
}

const unresolved = (rows: MatchRow[]) => rows.filter((r) => r.how === "unmatched" || r.how === "ambiguous").length;

/** A CSV field, quoted when it must be. */
function csvField(v: string): string {
  return /[",\r\n]/.test(v) ? `"${v.replace(/"/g, '""')}"` : v;
}

/** Every key that had no exact match, with its verdict so far and its suggestions. */
function unmatchedCsv(rows: MatchRow[]): string {
  const head = ["source_key", "source_parent", "how", "unit_id", "unit_name", "note", "suggestions"];
  const lines = rows.filter((r) => groupOf(r) !== "exact").map((r) => [
    r.source_key, r.source_parent, r.how, r.unit_id, r.unit_name, r.note,
    r.suggestions.map((s) => `${s.name} (${s.unit_id}, ${s.parent_name}, ${s.ratio})`).join("; "),
  ].map(csvField).join(","));
  return [head.join(","), ...lines].join("\r\n") + "\r\n";
}

function save(name: string, text: string) {
  const url = URL.createObjectURL(new Blob([text], { type: "text/csv;charset=utf-8" }));
  const a = document.createElement("a");
  a.href = url;
  a.download = name;
  document.body.append(a);
  a.click();
  a.remove();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}

interface UnitOption {
  id: string;
  label: string;
  name: string;
  parent: string;
}

// Loaded when first opened, so KaTeX stays out of the map's first paint.
const FormulaBox = lazy(() => import("./Formula").then((m) => ({ default: m.FormulaBox })));

/** The formula box opened from the Data sheet: the level chosen here; Insert hands the line to the Code view (App),
 * where it goes in at the cursor of a file working on that level. */
function DataFormula({ onInsert, onClose }: { onInsert: (line: string, unit: string) => void; onClose: () => void }) {
  const [st, setSt] = useState<CodeState | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [unit, setUnit] = useState("");
  useEffect(() => {
    codeApi.state().then((s) => {
      setSt(s);
      setUnit(s.units[0]?.key ?? "");
    }).catch((e) => setErr(message(e)));
  }, []);
  if (err) return <Failure text={capitalise(err)} />;
  if (!st) return <Skeleton rows={2} />;
  if (!st.language) {
    return <p className="note">Choose the project's code language in the Code view first: the formula box writes its line in it.{" "}
      <button type="button" className="link" onClick={onClose}>Close</button></p>;
  }
  return (
    <div className="data-formula">
      <label>Works on{" "}
        <select value={unit} onChange={(e) => setUnit(e.target.value)}>
          {st.units.map((u) => <option key={u.key} value={u.key}>{capitalise(u.plural || u.name)}</option>)}
        </select></label>
      <Suspense fallback={<Skeleton rows={3} />}>
        <FormulaBox unit={unit} language={st.language} onInsert={(line) => onInsert(line, unit)} onClose={onClose} />
      </Suspense>
    </div>
  );
}

/** The data sheet: upload (POST /api/datasets), preview, match units (/match), import (/import) or add lines (/add), then the checks. */
export function DataSheet(props: {
  levels: LevelInfo[];
  /** Units by level, as the app has loaded them (for choosing a unit by name). */
  names: Record<number, Map<string, UnitRow>>;
  datasets: Dataset[] | null;
  datasetsError: string | null;
  shown: { key: string; column: string } | null;
  titleRef?: Ref<HTMLHeadingElement>;
  size?: SheetSize;
  onDatasets: () => void;
  onShow: (key: string, column: string) => void;
  onClose: () => void;
  announce: (text: string) => void;
  start?: DataStart | null;
  /** The crosswalk whose kinds are on the map, and drawing or removing them (App). */
  kindsShown?: string | null;
  onKinds?: (k: KindsMap | null) => void;
  /** Select a unit on the map from a Browse row (App); level null: a hexagon. */
  onSelectUnit?: (unitId: string, level: number | null) => void;
  /** The formula box's line, handed to the Code view (App) for a file working on unit. */
  onFormula?: (line: string, unit: string) => void;
  /** The tab shown, each time it changes (App writes it in the address). */
  onTab?: (tab: DataTab) => void;
  /** Open the analysis log (App), from the Study home. */
  onLog?: () => void;
}) {
  const [step, setStep] = useState<Step>(stepOf(props.start?.step, props.start?.browse));
  useEffect(() => {
    if (props.start) setStep(stepOf(props.start.step, props.start.browse));
    if (props.start?.file) void upload(props.start.file);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [props.start?.n]);
  const tab: DataTab = step.kind === "home" ? "home" : step.kind === "start" || step.kind === "browse" ? "datasets" : step.kind === "boundary" ? "boundary" : "add";
  // With no dataset there is no study to show a home of: Data keeps opening on Add data, the drop zone.
  const empty = props.datasets?.length === 0;
  useEffect(() => {
    if (empty && step.kind === "home") setStep({ kind: "add" });
  }, [empty, step.kind]);
  const onTab = props.onTab;
  useEffect(() => onTab?.(tab), [tab, onTab]);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [formula, setFormula] = useState(false);
  const body = useRef<HTMLDivElement>(null);

  const levelText = (n: number, many = false) => {
    const l = props.levels.find((x) => x.level === n);
    return levelLabel(l?.name ?? `level ${n}`, l?.name_plural ?? null, many ? 2 : 1).toLowerCase();
  };

  async function run<T>(what: string, fn: () => Promise<T>): Promise<T | null> {
    setBusy(what);
    setError(null);
    try {
      return await fn();
    } catch (e) {
      setError(message(e));
      props.announce(`Not done: ${message(e)}`);
      return null;
    } finally {
      setBusy(null);
    }
  }

  /** Send a file (chosen, or dropped here or on the map) to the server and go to its kind's step; `query`: an Excel
   * sheet to read in place of the first, or a CSV's reading in place of the one the server proposes. */
  async function upload(file: File, query: Record<string, string> = {}) {
    const refused = refusal(file.name) ?? tooLarge(file);
    if (refused) {
      setStep({ kind: "add" });
      setError(refused);
      props.announce(`Not added: ${refused}`);
      return;
    }
    const preview: FilePreview | null = await run("Reading the file", () => api.upload(file, query));
    if (!preview) {
      setStep((s) => (s.kind === "preview" || s.kind === "polygons" ? s : { kind: "add", retry: /\.csv$/i.test(file.name) ? file : undefined }));
      return;
    }
    if (preview.kind === "lines" || preview.kind === "polygons") {
      setStep(preview.kind === "lines" ? { kind: "lines", preview } : { kind: "polygons", preview, file });
      props.announce(`${preview.filename} read: ${plural(preview.n_rows, preview.kind === "lines" ? "line" : "polygon")}.`);
    } else if (preview.kind === "raster") {
      setStep({ kind: "raster", preview });
      props.announce(`${preview.filename} read: a raster${preview.raster ? ` of ${count(preview.raster.width)} by ${count(preview.raster.height)} cells` : ""}.`);
    } else {
      setStep({ kind: "preview", preview, file });
      props.announce(`${preview.filename} read: ${plural(preview.n_rows, "row")}, ${plural(preview.columns.length, "column")}.`);
    }
  }

  async function match(key: string, req: MatchRequest & Partial<Reading> & { sheet?: string }) {
    // A new upload goes through /add, which takes its sheet and reading; a review re-reads the pinned file as recorded.
    const table = await run("Matching the keys", () => (req.sha256 ? api.add(key, { kind: "table", ...req }) : api.match(key, req)));
    if (!table) return;
    props.onDatasets();
    const origin = new Map(table.rows.map((r) => [rowId(r), groupOf(r)]));
    setStep({ kind: "match", key: table.key, level: req.level, table, origin });
    props.announce(`${plural(table.rows.length, "key")} matched; ${plural(table.unresolved, "key")} need a decision.`);
  }

  async function doImport(key: string, add?: () => Promise<AddResult>) {
    const table = await run(add ? "Placing it on every unit" : "Importing", add ?? (() => api.import(key)));
    if (!table) return;
    props.onDatasets();
    setStep({ kind: "imported", key, table });
    props.announce(table.failed ? "Not imported: a check failed." : "Imported. The checks are listed.");
    toast(table.failed ? `${key}: not imported, a check failed` : `${key} imported: ${add ? "placed on every unit" : plural(table.rows.length, "key")}`, !table.failed);
  }

  /** Review a dataset already in the project: match its own pinned file again (saved verdicts
   * are replayed, so nothing decided is lost). */
  function review(d: Dataset) {
    if (!isTable(d)) return;
    void match(d.key, {
      level: d.level, key_column: d.key_column, by: d.by, parent_column: d.parent_column,
      columns: d.columns.map((c) => c.name),
    });
  }

  // Each step starts at the top of the sheet.
  useEffect(() => {
    body.current?.closest(".sheet-body")?.scrollTo?.({ top: 0 });
  }, [step.kind]);

  let title = "Data";
  let kicker = props.datasets ? plural(props.datasets.length, "dataset") : "Datasets";
  if (step.kind === "home") {
    title = "Study home";
  } else if (step.kind === "add") {
    title = "Add data";
    kicker = "Add data: a file";
  } else if (step.kind === "preview") {
    title = step.preview.filename;
    kicker = "Add data: choose how to match";
  } else if (step.kind === "lines") {
    title = step.preview.filename;
    kicker = "Add data: lines";
  } else if (step.kind === "raster" || step.kind === "polygons") {
    title = step.preview.filename;
    kicker = `Add data: ${step.kind === "raster" ? "a raster" : "polygons"}`;
  } else if (step.kind === "boundary") {
    title = "Boundary years";
    kicker = "Add data: old boundaries";
  } else if (step.kind === "match") {
    title = step.key;
    kicker = step.units ? "Add data: match to the old units" : `Add data: match to ${levelText(step.level, true)}`;
  } else if (step.kind === "imported") {
    title = step.key;
    kicker = step.table.failed ? "Not imported: a check FAILed" : "Imported";
  } else if (step.kind === "browse") {
    title = step.dataset ?? "All variables";
    kicker = "Browse";
  }

  return (
    <Sheet className="data-sheet" labelledBy="data-title" busy={!!busy} size={props.size}
      head={<SheetHead kicker={kicker} title={title} titleId="data-title" titleRef={props.titleRef}
        closeLabel="Close the data sheet" onClose={props.onClose} size={props.size} what="data sheet"
        extra={
          <div className="cj-views" role="group" aria-label="Show">
            {DATA_TABS.map((t) => (
              <button key={t.tab} type="button" className="cj-view" aria-pressed={tab === t.tab} disabled={!!busy}
                onClick={() => {
                  setError(null);
                  setStep(stepOf(t.tab));
                }}>{t.text}</button>
            ))}
          </div>
        } />}>
      <div ref={body}>
        {busy && <p className="note data-busy" role="status">{busy}…</p>}
        {error && <Failure text={sentence(error)} />}

        {step.kind === "add" && (
          <>
            <FileDrop busy={!!busy} onFile={(f) => void upload(f)} />
            {step.retry && <ReadAgain file={step.retry} busy={!!busy} onRead={(r) => void upload(step.retry!, { ...r })} />}
            <p className="note">The file is copied into this project (build/sources/, which is not tracked) and
              pinned by its SHA-256; it is never changed. A table's keys are matched to one level's units: exact
              matches are taken, every other key is shown for you to confirm or leave out, one by one. Points, a
              raster, polygons and lines are placed on every unit of every level and on every hexagon.</p>
          </>
        )}

        {step.kind === "home" && (props.datasets?.length
          ? <StudyHome datasets={props.datasets} announce={props.announce} onLog={() => props.onLog?.()} />
          : <Skeleton rows={3} />)}

        {step.kind === "start" && (
          <>
            {props.onFormula && (
              <button type="button" className="btn xw-open" aria-expanded={formula} onClick={() => setFormula((f) => !f)}>
                <Sigma size={16} aria-hidden="true" /> Formula: a new variable from others</button>
            )}
            {formula && props.onFormula && <DataFormula onInsert={props.onFormula} onClose={() => setFormula(false)} />}
            <DatasetList datasets={props.datasets} error={props.datasetsError} shown={props.shown}
              levels={props.levels} levelText={levelText} onShow={props.onShow} onReview={review} onRetry={props.onDatasets}
              busy={!!busy} run={run} onChanged={(said) => { props.onDatasets(); props.announce(said); toast(said); }}
              onBrowse={(d) => setStep({ kind: "browse", dataset: d?.key ?? null, level: d?.level ?? null })} />
          </>
        )}

        {step.kind === "preview" && (
          <PreviewStep key={`${step.preview.sha256}:${step.preview.sheet ?? ""}:${JSON.stringify(step.preview.dialect ?? null)}`} preview={step.preview} levels={props.levels} levelText={levelText}
            existing={props.datasets?.map((d) => d.key) ?? []} busy={!!busy}
            onSheet={(sheet) => void upload(step.file, { sheet })}
            onReading={(r) => void upload(step.file, { encoding: r.encoding, delimiter: r.delimiter, decimal: r.decimal })}
            onBack={() => {
              setError(null);
              setStep({ kind: "add" });
            }}
            onMatch={(key, req) => void match(key, req)}
            onPoints={(key, body) => void doImport(key, () => api.add(key, body))} />
        )}

        {step.kind === "raster" && (
          <RasterStep preview={step.preview} existing={props.datasets?.map((d) => d.key) ?? []} busy={!!busy}
            onBack={() => {
              setError(null);
              setStep({ kind: "add" });
            }}
            onImport={(key, body) => void doImport(key, () => api.add(key, body))} />
        )}

        {step.kind === "polygons" && (
          <PolygonsStep key={step.preview.sha256} preview={step.preview} existing={props.datasets?.map((d) => d.key) ?? []} busy={!!busy}
            onLayer={step.file ? (layer) => void upload(step.file!, { layer }) : undefined}
            onBoundary={() => setStep({ kind: "boundary", preview: step.preview })}
            onBack={() => {
              setError(null);
              setStep({ kind: "add" });
            }}
            onImport={(key, body) => void doImport(key, () => api.add(key, body))} />
        )}

        {step.kind === "lines" && (
          <LinesStep preview={step.preview} datasets={props.datasets} existing={props.datasets?.map((d) => d.key) ?? []} busy={!!busy}
            onBack={() => {
              setError(null);
              setStep({ kind: "add" });
            }}
            onImport={(key, body) => void doImport(key, () => api.add(key, { ...body }))} />
        )}

        {step.kind === "boundary" && (
          <BoundaryYears levels={props.levels} datasets={props.datasets} initial={step.preview} busy={!!busy} run={run}
            announce={props.announce} kindsShown={props.kindsShown ?? null} onKinds={(k) => props.onKinds?.(k)}
            onError={setError}
            onMatch={(table, level, olds) => {
              props.onDatasets();
              const origin = new Map(table.rows.map((r) => [rowId(r), groupOf(r)]));
              const units = olds.map((o) => ({ id: o.id, name: o.name, parent: "", label: `${o.name} (${o.id})` }))
                .sort((a, b) => a.label.localeCompare(b.label));
              setStep({ kind: "match", key: table.key, level, table, origin, units });
              props.announce(`${plural(table.rows.length, "key")} matched to the old units; ${plural(table.unresolved, "key")} need a decision.`);
            }} />
        )}

        {step.kind === "match" && (
          <MatchStep key={step.key} dataKey={step.key} level={step.level} table={step.table} origin={step.origin} units={step.units}
            names={props.names} levelText={levelText} busy={!!busy} announce={props.announce}
            onTable={(f) => setStep((s) => (s.kind === "match" ? { ...s, table: f(s.table) } : s))}
            onError={setError}
            onImport={() => void doImport(step.key)}
            onBack={() => {
              setError(null);
              setStep({ kind: "start" });
            }} />
        )}

        {step.kind === "browse" && (
          <>
            <BrowseTable key={`${step.dataset ?? ""}:${step.level ?? ""}`} dataset={step.dataset} level={step.level} announce={props.announce}
              onSelect={(id, lv) => props.onSelectUnit?.(id, lv)} />
            <div className="data-actions">
              <button type="button" className="btn" onClick={() => setStep({ kind: "start" })}>Back to the datasets</button>
            </div>
          </>
        )}

        {step.kind === "imported" && (
          <ImportedStep table={step.table} dataset={props.datasets?.find((d) => d.key === step.key) ?? null}
            reviewable={isTable(props.datasets?.find((d) => d.key === step.key))}
            shown={props.shown} onShow={props.onShow}
            onReview={() => {
              const d = props.datasets?.find((x) => x.key === step.key);
              if (d) review(d);
            }}
            onDone={() => setStep({ kind: "start" })} />
        )}
      </div>
    </Sheet>
  );
}

function DatasetList(props: {
  datasets: Dataset[] | null;
  error: string | null;
  shown: { key: string; column: string } | null;
  levels: LevelInfo[];
  levelText: (n: number, many?: boolean) => string;
  onShow: (key: string, column: string) => void;
  onReview: (d: Dataset) => void;
  onRetry: () => void;
  /** Open Browse on one dataset, or (null) on every variable. */
  onBrowse: (d: Dataset | null) => void;
  /** Discard, retire, Undo (Remove.tsx): run through the sheet's busy line and error, then told what changed. */
  busy: boolean;
  run: (what: string, fn: () => Promise<unknown>) => Promise<unknown>;
  onChanged: (said: string) => void;
}) {
  const use = useUsage(props.datasets);
  const health = useHealth(props.datasets);
  const discarded = <Discarded list={use?.discarded} busy={props.busy} run={props.run} onChanged={props.onChanged} />;
  if (props.error) return <Failure text={`The datasets could not be listed: ${props.error}`} onRetry={props.onRetry} />;
  if (!props.datasets) return <><p className="visually-hidden">Listing the datasets.</p><Skeleton rows={2} /></>;
  if (!props.datasets.length) return <><p className="note">No dataset has been added to this project yet.</p>{discarded}</>;
  return (
    <section className="datasets" aria-labelledby="datasets-title">
      <h3 id="datasets-title">In this project <span className="count num">{count(props.datasets.length)}</span></h3>
      <button type="button" className="btn browse-all" onClick={() => props.onBrowse(null)}>Browse all variables</button>
      {props.datasets.map((d) => {
        const exact = (d.matches.exact_code ?? 0) + (d.matches.exact_name ?? 0);
        const state = d.layer ? "imported" : d.unresolved ? `${plural(d.unresolved, "key")} to decide` : d.failed ? "a check FAILed" : "not imported";
        const how = isTable(d) ? null : d.kind === "bridged"
          ? `Bridged onto ${props.levelText(d.level, true)} through crosswalk ${String(d.options?.crosswalk ?? "")}; ${plural(d.rows, "row")}; ${count(exact)} exact, ${count(d.matches.confirmed ?? 0)} confirmed, ${count(d.matches.rejected ?? 0)} left out`
          : d.kind === "lines" ? `Lines (${plural(d.rows, "feature")}) measured on every level and hexagon: ${((d.options?.measures as string[] | undefined) ?? []).join(", ")}`
            : `${capitalise(d.kind ?? "")}, on every level and hexagon; ${plural(d.rows, "row")}`;
        return (
          <article key={d.key} className="dataset">
            <h4>{d.key} <span className="muted">{d.file}</span></h4>
            {how ? <p className="note">{how}; {state}.</p> : <p className="note">{capitalise(props.levelText(d.level, true))} by {d.by} ({d.key_column}); {plural(d.rows, "row")};
              {" "}{count(exact)} exact, {count(d.matches.confirmed ?? 0)} confirmed, {count(d.matches.rejected ?? 0)} left out; {state}.</p>}
            {d.layer && !d.retired ? (
              <ul className="plain-list column-list" aria-label={`Columns of ${d.key}`}>
                {d.columns.map((c) => {
                  const on = props.shown?.key === d.key && props.shown.column === c.name;
                  return (
                    <li key={c.name}>
                      <button type="button" className="btn btn-small" aria-pressed={on}
                        onClick={() => props.onShow(d.key, c.name)}>
                        {on ? "On the map: " : "Show "}{columnTitle(c, c.name)}
                      </button>
                    </li>
                  );
                })}
              </ul>
            ) : null}
            <HealthLine health={health?.datasets.find((h) => h.key === d.key)} staleError={health?.stale_error ?? null} />
            {!d.retired && <CodebookEditor dataset={d} levels={props.levels} levelText={props.levelText}
              tests={use?.datasets[d.key]?.tests.map((t) => t.id) ?? []} busy={props.busy} run={props.run} onChanged={props.onChanged} />}
            {d.layer && <button type="button" className="link browse-one" onClick={() => props.onBrowse(d)}>Browse</button>}
            {isTable(d) && <button type="button" className="link" onClick={() => props.onReview(d)}>Review the matches</button>}
            <Removal dataset={d} use={use?.datasets[d.key]} busy={props.busy} run={props.run} onChanged={props.onChanged} />
          </article>
        );
      })}
      {discarded}
    </section>
  );
}

/** A column's first rows look like numbers (empty, NA and . are missing): a suggestion to tick it,
 * which the person sees and can change. The server checks every cell on import. */
function looksNumeric(rows: Preview["rows"], i: number): boolean {
  let any = false;
  for (const r of rows) {
    const v = r[i];
    if (v === null || v === undefined) continue;
    const t = String(v).trim();
    if (t === "" || t === "NA" || t === ".") continue;
    if (!Number.isFinite(Number(t))) return false;
    any = true;
  }
  return any;
}

function PreviewStep(props: {
  preview: FilePreview;
  levels: LevelInfo[];
  levelText: (n: number, many?: boolean) => string;
  existing: string[];
  busy: boolean;
  /** Read another of an Excel workbook's sheets. */
  onSheet: (sheet: string) => void;
  /** Read a CSV in another reading. */
  onReading: (r: Reading) => void;
  onBack: () => void;
  onMatch: (key: string, req: MatchRequest & Partial<Reading> & { sheet?: string }) => void;
  /** Import the rows as points (POST /api/datasets/{key}/add). */
  onPoints: (key: string, body: Record<string, unknown>) => void;
}) {
  const p = props.preview;
  /** The reading the import states: the one the preview was read in (the server's proposal, or the person's choice). */
  const reading: Partial<Reading> = p.dialect ? { encoding: p.dialect.encoding, delimiter: p.dialect.delimiter, decimal: p.dialect.decimal } : {};
  const [rowsAre, setRowsAre] = useState<"units" | "points">("units");
  const [pts, setPts] = useState<PointsChoice>(NO_POINTS);
  const [key, setKey] = useState(p.key);
  const [level, setLevel] = useState("");
  const [keyColumn, setKeyColumn] = useState("");
  const [by, setBy] = useState<"" | "code" | "name">("");
  const [parent, setParent] = useState("");
  const [columns, setColumns] = useState<string[]>([]);
  /** Ticked value columns the person marks as a rate or share (the codebook's `rate`). */
  const [rates, setRates] = useState<string[]>([]);
  const missing = rowsAre === "points" ? [!key.trim() && "a name", ...pointsMissing(pts)].filter(Boolean) as string[]
    : [!key.trim() && "a name", !level && "a level", !keyColumn && "the key column", !by && "code or name"].filter(Boolean) as string[];
  const values = p.columns.filter((c) => c !== keyColumn && c !== parent);

  function submit(e: FormEvent) {
    e.preventDefault();
    if (missing.length) return;
    if (rowsAre === "points") {
      props.onPoints(key.trim(), { ...pointsBody(pts), ...reading, sha256: p.sha256, filename: p.filename, ...(p.sheet ? { sheet: p.sheet } : {}) });
      return;
    }
    const picked = columns.filter((c) => values.includes(c));
    props.onMatch(key.trim(), {
      sha256: p.sha256, filename: p.filename, level: Number(level), key_column: keyColumn, by: by as "code" | "name",
      ...(by === "name" && parent ? { parent_column: parent } : {}),
      ...(picked.length ? { columns: picked.map((c) => (rates.includes(c) ? { name: c, rate: true } : c)) } : {}),
      ...(p.sheet ? { sheet: p.sheet } : {}),
      ...reading,
    });
  }

  return (
    <form className="data-form" onSubmit={submit}>
      <dl className="facts">
        <div><dt>Rows</dt><dd className="num">{count(p.n_rows)}</dd></div>
        <div><dt>Columns</dt><dd className="num">{count(p.columns.length)}</dd></div>
        <div><dt>Format</dt><dd>{formatName(p.format)}</dd></div>
        <div><dt>Size</dt><dd className="num">{count(p.size)} bytes</dd></div>
      </dl>
      {p.sheets && p.sheets.length > 0 && (
        <div className="field">
          <label htmlFor="data-sheet">Sheet</label>
          <select id="data-sheet" value={p.sheet ?? p.sheets[0]} disabled={props.busy} onChange={(e) => props.onSheet(e.target.value)}>
            {p.sheets.map((x) => <option key={x} value={x}>{x}</option>)}
          </select>
          <p className="note">The sheet's first row is its header.</p>
        </div>
      )}
      {p.dialect && (
        <fieldset className="field reading">
          <legend>Read as</legend>
          <p className="note reading-found">{p.dialect.found}</p>
          <div className="reading-choices">
            {READINGS.map((r) => (
              <label key={r.key}>{r.label}{" "}
                <select id={`data-${r.key}`} value={p.dialect![r.key]} disabled={props.busy}
                  onChange={(e) => props.onReading({ ...p.dialect!, [r.key]: e.target.value })}>
                  {r.choices.map(([v, t]) => <option key={v} value={v}>{t}</option>)}
                </select>
              </label>
            ))}
          </div>
          <p className="note">Check the names in the rows below: the import reads the file as shown here, and the
            recipe records it.</p>
        </fieldset>
      )}
      <div className="preview-wrap" tabIndex={0} role="region" aria-label={`The first ${Math.min(PREVIEW_ROWS, p.rows.length)} rows`}>
        <table className="preview">
          <caption className="visually-hidden">The first rows of {p.filename}</caption>
          <thead><tr>{p.columns.map((c) => <th key={c} scope="col">{c}</th>)}</tr></thead>
          <tbody>
            {p.rows.slice(0, PREVIEW_ROWS).map((r, i) => (
              <tr key={i}>{p.columns.map((c, j) => <td key={c}>{r[j] === null || r[j] === undefined ? "" : String(r[j])}</td>)}</tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="note">The first {Math.min(PREVIEW_ROWS, p.rows.length)} of {plural(p.n_rows, "row")}, as read.</p>

      <fieldset className="field">
        <legend>Each row is</legend>
        <label className="choice"><input type="radio" name="data-rows" value="units" checked={rowsAre === "units"} onChange={() => setRowsAre("units")} /> a
          unit, named or coded in a key column</label>
        <label className="choice"><input type="radio" name="data-rows" value="points" checked={rowsAre === "points"} onChange={() => setRowsAre("points")} /> a
          point, at a latitude and longitude</label>
      </fieldset>
      <div className="field">
        <label htmlFor="data-key">Name in this project</label>
        <input id="data-key" value={key} onChange={(e) => setKey(e.target.value)} spellCheck={false} autoComplete="off" />
        {props.existing.includes(key.trim()) && <p className="note">A dataset of this name exists: its recipe is replaced,
          and its saved verdicts are replayed for the keys they cover.</p>}
      </div>
      {rowsAre === "points" ? <PointsFields columns={p.columns} value={pts} onChange={setPts} /> : <>
      <div className="field">
        <label htmlFor="data-level">The units its rows describe</label>
        <select id="data-level" value={level} onChange={(e) => setLevel(e.target.value)}>
          <option value="" disabled>Choose a level</option>
          {props.levels.map((l) => <option key={l.level} value={l.level}>{capitalise(props.levelText(l.level, true))} ({count(l.n_units)})</option>)}
        </select>
      </div>
      <div className="field">
        <label htmlFor="data-keycol">Key column</label>
        <select id="data-keycol" value={keyColumn} onChange={(e) => setKeyColumn(e.target.value)}>
          <option value="" disabled>Choose a column</option>
          {p.columns.map((c) => <option key={c} value={c}>{c}</option>)}
        </select>
      </div>
      <fieldset className="field">
        <legend>The key holds the unit's</legend>
        <label className="choice"><input type="radio" name="data-by" value="code" checked={by === "code"} onChange={() => setBy("code")} /> code (its identifier in the frame)</label>
        <label className="choice"><input type="radio" name="data-by" value="name" checked={by === "name"} onChange={() => setBy("name")} /> name</label>
      </fieldset>
      {by === "name" && (
        <div className="field">
          <label htmlFor="data-parent">Parent-name column (optional)</label>
          <select id="data-parent" value={parent} onChange={(e) => setParent(e.target.value)}>
            <option value="">None</option>
            {p.columns.filter((c) => c !== keyColumn).map((c) => <option key={c} value={c}>{c}</option>)}
          </select>
          <p className="note">Tells apart units of the same name under different parents.</p>
        </div>
      )}
      <fieldset className="field">
        <legend>Value columns</legend>
        {values.map((c) => (
          <div key={c} className="value-col">
            <label className="choice">
              <input type="checkbox" checked={columns.includes(c)}
                onChange={(e) => setColumns((prev) => (e.target.checked ? [...prev, c] : prev.filter((x) => x !== c)))} />
              {" "}{c}{looksNumeric(p.rows, p.columns.indexOf(c)) ? <span className="muted"> (numbers in the first rows)</span> : null}
            </label>
            {columns.includes(c) && (
              <label className="choice rate-choice">
                <input type="checkbox" checked={rates.includes(c)}
                  onChange={(e) => setRates((prev) => (e.target.checked ? [...prev, c] : prev.filter((x) => x !== c)))} />
                {" "}rate or share <span className="muted">(a share of its total means nothing)</span>
              </label>
            )}
          </div>
        ))}
        <p className="note">None ticked: every column that holds a number. A ticked column with a cell that is not
          a number fails the import's checks. Mark a ticked column as a rate or share (a percentage, a rate per
          person) and the fragility check that drops the unit holding most of its total is skipped, with that
          reason.</p>
      </fieldset>
      </>}
      <div className="data-actions">
        <button type="submit" className="btn btn-primary" disabled={props.busy || missing.length > 0}
          aria-describedby={missing.length ? "data-missing" : undefined}>{rowsAre === "points" ? "Import" : "Match"}</button>
        <button type="button" className="btn" onClick={props.onBack}>Choose another file</button>
      </div>
      {missing.length > 0 && <p id="data-missing" className="note">Still to choose: {missing.join(", ")}.</p>}
    </form>
  );
}

/** Matching a table's keys to units by hand; each choice is saved at once (PUT /api/datasets/{key}/verdicts). */
function MatchStep(props: {
  dataKey: string;
  level: number;
  table: MatchTable;
  origin: Map<string, Group>;
  units?: UnitOption[];
  names: Record<number, Map<string, UnitRow>>;
  levelText: (n: number, many?: boolean) => string;
  busy: boolean;
  announce: (text: string) => void;
  /** The table changed from the one shown when the answer comes (a verdict and a parent mapping can cross). */
  onTable: (f: (t: MatchTable) => MatchTable) => void;
  onError: (e: string | null) => void;
  onImport: () => void;
  onBack: () => void;
}) {
  const { table } = props;
  const list = useRef<HTMLDivElement>(null);
  const [saving, setSaving] = useState<string | null>(null);
  const [mapping, setMapping] = useState(false);     // a parent mapping is being saved: no verdict until it is
  const held = saving !== null || mapping;
  const left = unresolved(table.rows);

  // Every unit at the level, for "another unit": its name, its parent's, its id.
  const options: UnitOption[] = useMemo(() => {
    if (props.units) return props.units;
    const up = props.names[props.level - 1];
    return [...(props.names[props.level]?.values() ?? [])].map((u) => {
      const parent = (u.parent_id && up?.get(u.parent_id)?.name) || "";
      const name = u.name ?? u.unit_id;
      return { id: u.unit_id, name, parent, label: `${name}${parent ? `, ${parent}` : ""} (${u.unit_id})` };
    }).sort((a, b) => a.label.localeCompare(b.label));
  }, [props.names, props.level, props.units]);
  const listId = props.units ? "data-units-old" : `data-units-${props.level}`;

  const byGroup = new Map<Group, MatchRow[]>();
  for (const r of table.rows) {
    // A row keeps the group it was first listed in, but one a parent mapping turned exact is exact.
    const g = r.how === "exact_name" ? "exact" : props.origin.get(rowId(r)) ?? groupOf(r);
    byGroup.set(g, [...(byGroup.get(g) ?? []), r]);
  }

  /** The next row after `id` still waiting for a verdict (else the first), to move focus to. */
  function focusNext(id: string) {
    const rows = [...(list.current?.querySelectorAll<HTMLElement>(".match-row") ?? [])];
    const at = rows.findIndex((r) => r.dataset.id === id);
    const waiting = (r: HTMLElement) => r.dataset.pending === "true" && r.dataset.id !== id;
    (rows.slice(at + 1).find(waiting) ?? rows.find(waiting) ?? rows[at])?.focus();
  }

  async function verdict(r: MatchRow, unit: UnitOption | { id: string; name: string } | null) {
    const id = rowId(r);
    setSaving(id);
    props.onError(null);
    try {
      const res = await api.verdict(props.dataKey, { source_key: r.source_key, source_parent: r.source_parent, unit_id: unit ? unit.id : null });
      props.onTable((t) => ({ ...t, unresolved: res.unresolved, rows: t.rows.map((x) => (rowId(x) === id
        ? { ...x, how: unit ? "confirmed" as const : "rejected" as const, unit_id: unit?.id ?? "", unit_name: unit?.name ?? "" }
        : x)) }));
      props.announce(`${r.source_key}: ${unit ? `confirmed as ${unit.name}` : "left out"}. ${res.unresolved ? `${plural(res.unresolved, "key")} still to decide.` : "Every key is decided; the dataset can be imported."}`);
      // After React has drawn the verdict, so the row's pending mark is current; and only while focus is still on this
      // row (or nowhere): an arrow key pressed in the meantime has already moved it, and that is not undone.
      window.requestAnimationFrame(() => {
        const at = document.activeElement as HTMLElement | null;
        if (!at || at === document.body || at.closest<HTMLElement>(".match-row")?.dataset.id === id) focusNext(id);
      });
    } catch (e) {
      props.onError(message(e));
      props.announce(`Not saved: ${message(e)}`);
    } finally {
      setSaving(null);
    }
  }

  function onRowKey(e: KeyboardEvent<HTMLElement>, r: MatchRow) {
    // Only on the row itself: a key typed in its search box, or pressed on a button, is theirs.
    if (e.target !== e.currentTarget || e.altKey || e.ctrlKey || e.metaKey) return;
    const rows = [...(list.current?.querySelectorAll<HTMLElement>(".match-row") ?? [])];
    const at = rows.indexOf(e.currentTarget);
    if (e.key === "ArrowDown" || e.key === "ArrowUp") {
      e.preventDefault();
      rows[Math.max(0, Math.min(rows.length - 1, at + (e.key === "ArrowDown" ? 1 : -1)))]?.focus();
    } else if (e.key === "Home" || e.key === "End") {
      e.preventDefault();
      (e.key === "Home" ? rows[0] : rows[rows.length - 1])?.focus();
    } else if (e.key === "Enter" && !e.repeat) {
      // One keystroke confirms this row's first suggestion, and only this row's.
      e.preventDefault();
      const s = r.suggestions[0];
      if (s && !held) void verdict(r, { id: s.unit_id, name: s.name });
    } else if ((e.key === "Delete" || e.key === "x" || e.key === "X") && !e.repeat) {
      e.preventDefault();
      if (!held) void verdict(r, null);
    }
  }

  /** Rows a parent mapping (or its undo) changed, in place; the keys still to decide as the server counts them. */
  function changed(rows: MatchRow[], left: number) {
    const by = new Map(rows.map((x) => [rowId(x), x]));
    props.onTable((t) => ({ ...t, rows: t.rows.map((x) => by.get(rowId(x)) ?? x), unresolved: left }));
  }

  const exact = byGroup.get("exact") ?? [];
  const counts = GROUPS.map((g) => [g.title, byGroup.get(g.group)?.length ?? 0] as const);
  return (
    <div className="match">
      <dl className="facts">
        <div><dt>Keys in the file</dt><dd className="num">{count(table.rows.length)}</dd></div>
        <div><dt>Exact</dt><dd className="num">{count(exact.length)}</dd></div>
        {counts.map(([t, n]) => <div key={t}><dt>{t}</dt><dd className="num">{count(n)}</dd></div>)}
        <div><dt>Still to decide</dt><dd className="num">{count(left)}</dd></div>
      </dl>
      {table.left_out.length > 0 && <p className="note">Not imported (no number in them): {table.left_out.join(", ")}.</p>}
      <p className="note keys-help">On a row: Enter confirms its first suggestion; Delete or x leaves the key out;
        the up and down arrows move between rows.</p>
      <datalist id={listId}>
        {options.map((o) => <option key={o.id} value={o.label} />)}
      </datalist>
      {!props.units && (
        <ParentMap dataKey={props.dataKey} levelName={props.levelText(props.level - 1)} version={left}
          parentName={(id) => props.names[props.level - 1]?.get(id)?.name ?? id} disabled={saving !== null || props.busy}
          onSaving={setMapping} onRows={changed} onError={props.onError} announce={props.announce} />
      )}
      <div ref={list}>
        {GROUPS.map((g) => {
          const rows = byGroup.get(g.group) ?? [];
          if (!rows.length) return null;
          return (
            <section key={g.group} className="match-group" aria-labelledby={`mg-${g.group}`}>
              <h3 id={`mg-${g.group}`}>{g.title} <span className="count num">{count(rows.length)}</span></h3>
              <p className="note">{g.note}</p>
              <ul className="match-list">
                {rows.map((r) => (
                  <MatchRowView key={rowId(r)} row={r} options={options} listId={listId}
                    levelName={props.units ? "old unit" : props.levelText(props.level)} saving={saving === rowId(r)} disabled={held}
                    onKeyDown={(e) => onRowKey(e, r)} onVerdict={(u) => void verdict(r, u)} />
                ))}
              </ul>
            </section>
          );
        })}
        {exact.length > 0 && (
          <details className="match-group">
            <summary><h3>Exact <span className="count num">{count(exact.length)}</span></h3></summary>
            <table className="preview exact-table">
              <thead><tr><th scope="col">Key</th><th scope="col">Unit</th><th scope="col">How</th></tr></thead>
              <tbody>
                {exact.map((r) => (
                  <tr key={rowId(r)}>
                    <td>{r.source_key}{r.source_parent ? <span className="muted"> ({r.source_parent})</span> : null}</td>
                    <td>{r.unit_name} <span className="muted">({r.unit_id})</span></td>
                    <td>{r.how === "exact_code" ? "code" : "name"}{r.note ? `; ${r.note}` : ""}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </details>
        )}
      </div>
      <div className="data-actions">
        <button type="button" className="btn btn-primary" disabled={left > 0 || props.busy || held}
          aria-describedby="import-state" onClick={props.onImport}>Import</button>
        {exact.length < table.rows.length && (
          <button type="button" className="btn" onClick={() => save(`${props.dataKey}-unmatched.csv`, unmatchedCsv(table.rows))}>
            <Download size={16} aria-hidden="true" /> Download the keys without an exact match (CSV)
          </button>
        )}
        <button type="button" className="btn" onClick={props.onBack}>Back to the datasets</button>
      </div>
      <p id="import-state" className="note">{left
        ? `${plural(left, "key")} still need a decision; a dataset with undecided keys writes no layer.`
        : "Every key is decided: importing replays the verdicts and runs the dataset's checks."}</p>
    </div>
  );
}

function MatchRowView(props: {
  row: MatchRow;
  options: UnitOption[];
  listId: string;
  levelName: string;
  saving: boolean;
  disabled: boolean;
  onKeyDown: (e: KeyboardEvent<HTMLElement>) => void;
  onVerdict: (u: UnitOption | { id: string; name: string } | null) => void;
}) {
  const r = props.row;
  const [text, setText] = useState("");
  const [note, setNote] = useState<string | null>(null);
  const [hits, setHits] = useState<UnitOption[] | null>(null);
  const pending = r.how === "unmatched" || r.how === "ambiguous";
  const id = `mr-${rowId(r).replace(/[^\w-]/g, "_")}`;

  function find(e: FormEvent) {
    e.preventDefault();
    const v = text.trim();
    if (!v) return;
    const exact = props.options.filter((o) => o.label === v || o.id === v);
    const f = folded(v);
    const found = exact.length ? exact : props.options.filter((o) => folded(o.name).includes(f));
    if (found.length === 1) {
      setText("");
      setHits(null);
      setNote(null);
      props.onVerdict(found[0]!);
    } else if (!found.length) {
      setHits(null);
      setNote(`No ${props.levelName} named “${v}”.`);
    } else {
      setNote(found.length > PICK_LIST_LIMIT ? `${count(found.length)} match; the first ${PICK_LIST_LIMIT}:` : null);
      setHits(found.slice(0, PICK_LIST_LIMIT));
    }
  }

  const verdictText = r.how === "confirmed" ? <>Confirmed: <b className="seal-soft">{r.unit_name}</b> <span className="muted">({r.unit_id})</span></>
    : r.how === "rejected" ? <>Left out</> : r.how === "ambiguous" ? <>Ambiguous: to decide</> : <>To decide</>;
  return (
    <li className={`match-row${pending ? " is-pending" : ""}`} tabIndex={0} data-id={rowId(r)} data-pending={pending}
      aria-labelledby={`${id}-key`} aria-describedby={`${id}-state`} aria-busy={props.saving} onKeyDown={props.onKeyDown}>
      <div className="match-head">
        <span id={`${id}-key`} className="match-key">
          <bdi>{r.source_key}</bdi>
          {r.source_parent ? <span className="muted"> in <bdi>{r.source_parent}</bdi></span> : null}
        </span>
        <span id={`${id}-state`} className={`match-state${pending ? "" : " is-decided"}`}>{verdictText}</span>
      </div>
      {r.note ? <p className="match-note">{r.note}</p> : null}
      {r.suggestions.length > 0 && (
        <ul className="suggestions" aria-label={`Suggestions for ${r.source_key}`}>
          {r.suggestions.map((s, i) => {
            const chosen = r.how === "confirmed" && r.unit_id === s.unit_id;
            return (
              <li key={s.unit_id}>
                <button type="button" className="suggestion" disabled={props.disabled} aria-pressed={chosen}
                  onClick={() => props.onVerdict({ id: s.unit_id, name: s.name })}>
                  <span className="s-verb">{chosen ? "Confirmed" : "Confirm"}</span>
                  <span><span className="s-name">{s.name}</span>{s.parent_name ? <span className="muted">, {s.parent_name}</span> : null}</span>
                  <span className="s-ratio num" title="How alike the names are (difflib ratio; 1 is identical)">{s.ratio.toFixed(2)}</span>
                  {i === 0 && pending ? <span className="visually-hidden"> (Enter on the row)</span> : null}
                </button>
              </li>
            );
          })}
        </ul>
      )}
      <form className="unit-pick" onSubmit={find}>
        <label htmlFor={`${id}-find`} className="visually-hidden">Another {props.levelName} for {r.source_key}</label>
        <input id={`${id}-find`} type="search" list={props.listId} value={text} autoComplete="off" spellCheck={false}
          placeholder={`Another ${props.levelName}`} disabled={props.disabled}
          onChange={(e) => {
            setText(e.target.value);
            setNote(null);
            setHits(null);
          }} />
        <button type="submit" className="btn btn-small" disabled={props.disabled || !text.trim()}>Confirm</button>
        <button type="button" className="btn btn-small" disabled={props.disabled} aria-pressed={r.how === "rejected"}
          onClick={() => props.onVerdict(null)}>{r.how === "rejected" ? "Left out" : "Leave out"}</button>
      </form>
      {note && <p className="match-note" role="status">{note}</p>}
      {hits && (
        <ul className="pick-list" aria-label={`Units matching “${text.trim()}”`}>
          {hits.map((o) => (
            <li key={o.id}>
              <button type="button" className="find-match" disabled={props.disabled} onClick={() => {
                setText("");
                setHits(null);
                setNote(null);
                props.onVerdict(o);
              }}>{o.name}{o.parent ? <span className="muted">, {o.parent}</span> : null} <span className="muted">({o.id})</span></button>
            </li>
          ))}
        </ul>
      )}
    </li>
  );
}

function ImportedStep(props: {
  table: MatchTable;
  dataset: Dataset | null;
  reviewable: boolean;
  shown: { key: string; column: string } | null;
  onShow: (key: string, column: string) => void;
  onReview: () => void;
  onDone: () => void;
}) {
  const t = props.table;
  const cols = props.dataset?.columns ?? [];
  return (
    <div className="imported">
      <p className="note">{t.layer
        ? t.rows.length
          ? "No check FAILed: the layer is written (build/layers/), one row per matched unit; units without a row have no value."
          : "No check FAILed: the layer is written (build/layers/), a value for every unit of every level and every hexagon."
        : "A check FAILed, so no layer is written. The checks say which, and why."}</p>
      <CheckList rows={sortChecks(t.checks)} />
      <p className="note checks-scope">Each check compares the file with the frame and with itself; no figure from
        outside them is compared.</p>
      <div className="data-actions">
        {t.layer && cols.map((c) => (
          <button key={c.name} type="button" className="btn btn-primary" aria-pressed={props.shown?.key === t.key && props.shown.column === c.name}
            onClick={() => props.onShow(t.key, c.name)}>Show {columnTitle(c, c.name)} on the map</button>
        ))}
        {!t.layer && props.reviewable && <button type="button" className="btn" onClick={props.onReview}>Review the matches</button>}
        <button type="button" className="btn" onClick={props.onDone}>Back to the datasets</button>
      </div>
    </div>
  );
}
