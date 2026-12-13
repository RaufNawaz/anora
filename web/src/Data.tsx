// Datasets: the sheet that adds a table to the frame (upload, preview, match, confirm one by one,
// import, checks) and lists the imported ones; the choropleth's classes, its legend, and the value
// on a unit's card. The server does the reading, matching and checking (src/anora/ingest); this
// file only shows what it answers and sends a person's verdicts back, one row at a time.
//
// The owner's rules (docs/PLAN_PHASE_2_3.md, slice 1): every fuzzy match is confirmed one by one,
// never in bulk (one keystroke may confirm the focused row); unmatched and ambiguous rows are
// always shown and can be left out on purpose or confirmed to a chosen unit; a dataset with
// unresolved keys writes no layer; nothing here says what the values mean.
import { lazy, Suspense, useCallback, useEffect, useMemo, useRef, useState, type DragEvent, type FormEvent, type KeyboardEvent, type Ref } from "react";
import { Download, Sigma, Upload } from "lucide-react";
import { BrowseTable } from "./Browse";
import { codeApi, type CodeState } from "./codeApi";
import { BoundaryYears, type KindsMap } from "./Crosswalk";
import { LinesStep } from "./Lines";
import { api, type AddResult, type CatalogEntry, type Codebook, type Dataset, type ListedDataset, type LevelInfo, type MatchRequest, type MatchRow, type MatchTable, type Preview, type UnitRow } from "./api";
import { capitalise, count, csvCell, folded, levelLabel, plural, sortChecks, withKey } from "./format";
import { save } from "./figure";
import type { Choropleth } from "./MapView";
import { CheckList, Failure, Sheet, SheetHead, Skeleton, type SheetSize } from "./Panels";
import { toast } from "./Toasts";
import { classify, classNote, CLASS_METHODS, placeName, type ClassMethod, type Classes } from "./classes";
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

/** A dataset as a menu shows it: its title, else its key and file; and "by <level>" when a level is given
 * and the title does not already name it ("Air quality, by province" is left as it is for the level
 * "province or territory": its first word is enough). */
export function datasetTitle(d: { key: string; file: string; title?: string }, level?: string): string {
  const t = d.title?.trim() || `${d.key} (${d.file})`;
  const word = level?.trim().split(/\s+/)[0]?.toLowerCase();
  return level && word && !t.toLowerCase().includes(word) ? `${t}, by ${level.toLowerCase()}` : t;
}

// --- the column on the map ----------------------------------------------------------------------

/** The dataset column on the map, remembered across reloads (guarded: storage can throw). */
const LAYER_KEY = "anora.layer";
export type Shown = { key: string; column: string };

function storedLayer(): Shown | null {
  try {
    const v = JSON.parse(window.localStorage.getItem(LAYER_KEY) ?? "null") as Shown | null;
    return v && typeof v.key === "string" && typeof v.column === "string" ? v : null;
  } catch {
    return null;
  }
}

/** How the map's classes are cut, remembered across reloads (guarded: storage can throw). */
const METHOD_KEY = "anora.classes";
function storedMethod(): ClassMethod {
  try {
    const v = window.localStorage.getItem(METHOD_KEY);
    return CLASS_METHODS.some((m) => m.value === v) ? v as ClassMethod : "quantile";
  } catch {
    return "quantile";
  }
}

function storeLayer(v: Shown | null) {
  try {
    if (v) window.localStorage.setItem(LAYER_KEY, JSON.stringify(v));
    else window.localStorage.removeItem(LAYER_KEY);
  } catch {
    /* not remembered; the choice still applies to this page */
  }
}

/** The project's datasets (listed once `ready`), the column chosen for the map, its values at its
 * dataset's level and their classes. A choice whose dataset has no layer (any more) is dropped. */
export function useDataLayer(ready: boolean, fromAddress?: Shown | null, mapLevel: number | null = null) {
  const [listed, setDatasets] = useState<ListedDataset[] | null>(null);
  // A layer measured at every level (lines, points, rasters) is drawn at the map's level (the
  // last numbered one over the hexagons); a bridged one at its crosswalk's.
  const lastLevel = useRef(1);
  if (mapLevel !== null) lastLevel.current = mapLevel;
  const everyLevel = lastLevel.current;
  const datasets: Dataset[] | null = useMemo(() => listed?.map((d) => (d.level !== null ? d as Dataset
    : { ...d, level: typeof d.options?.level === "number" ? d.options.level : everyLevel })) ?? null, [listed, everyLevel]);
  const [datasetsError, setDatasetsError] = useState<string | null>(null);
  // A link that names the column (or none) wins over the one remembered.
  const [shown, setShown] = useState<Shown | null>(() => (fromAddress !== undefined ? fromAddress : storedLayer()));
  const [layer, setLayer] = useState<(Shown & { level: number; values: Record<string, number | null> }) | null>(null);
  const [layerError, setLayerError] = useState<string | null>(null);

  const load = useCallback(() => {
    setDatasetsError(null);
    api.datasets().then(setDatasets).catch((e) => setDatasetsError(message(e)));
  }, []);
  useEffect(() => {
    if (ready) load();
  }, [ready, load]);

  const dataset = shown ? datasets?.find((d) => d.key === shown.key && d.layer && d.columns.some((c) => c.name === shown.column)) ?? null : null;
  useEffect(() => {
    if (!shown || !datasets) return;
    if (!dataset) {
      setShown(null);
      storeLayer(null);
      return;
    }
    let cancelled = false;
    setLayerError(null);
    const level = dataset.level;
    api.layer(shown.key, shown.column, level).then((values) => {
      if (!cancelled) setLayer({ ...shown, level, values });
    }).catch((e) => {
      if (!cancelled) setLayerError(message(e));
    });
    return () => {
      cancelled = true;
    };
    // Fetched again for a new list (a re-import) or another level, not for each level switch's new `datasets`.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [shown, listed, !!dataset, dataset?.level]);

  const values = shown && layer && dataset && layer.key === shown.key && layer.column === shown.column && layer.level === dataset.level
    ? layer.values : null;
  const [method, setMethodState] = useState<ClassMethod>(storedMethod);
  const setMethod = useCallback((m: ClassMethod) => {
    setMethodState(m);
    try { window.localStorage.setItem(METHOD_KEY, m); } catch { /* this page only */ }
  }, []);
  const classes = useMemo(() => (values ? classify(values, method) : null), [values, method]);
  const choropleth: Choropleth | null = useMemo(() => (classes && dataset
    ? { level: dataset.level, steps: classes.steps, units: classes.units, noData: classes.noData, palette: classes.palette }
    : null), [classes, dataset?.level]);

  /** Choose a column to draw (key null: none); returns its dataset. */
  function choose(key: string | null, column = ""): Dataset | null {
    const d = datasets?.find((x) => x.key === key) ?? null;
    const next = key && d ? { key, column } : null;
    setShown(next);
    storeLayer(next);
    return d;
  }

  return {
    /** `listed` changes only when the list is read again (`datasets` also with the map's level). */
    datasets, listed, datasetsError, load, choose, choropleth, method, setMethod,
    layerError: shown ? layerError : null,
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
  /** A level's name, to say each table's level beside its title. */
  levelName?: (level: number) => string;
}) {
  const sets = props.datasets?.filter((d) => d.layer) ?? [];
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
          <optgroup key={d.key} label={datasetTitle(d, atOneLevel(d) ? props.levelName?.(d.level) : undefined)}>
            {d.columns.map((c) => <option key={c.name} value={`${d.key}${SEP}${c.name}`}>{withKey(columnTitle(c, c.name), c.name)}</option>)}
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
  | { kind: "start" }
  | { kind: "preview"; preview: Preview }
  | { kind: "lines"; preview: Preview }
  | { kind: "boundary"; preview: Preview | null }
  /** units: the old units of a crosswalk, for a bridged table (else the level's units). */
  | { kind: "match"; key: string; level: number; table: MatchTable; origin: Map<string, Group>; units?: UnitOption[] }
  | { kind: "imported"; key: string; table: MatchTable }
  /** dataset null: every variable at the level (Browse all variables). */
  | { kind: "browse"; dataset: string | null; level: number | null }
  /** Choose a file to add (the drop). */
  | { kind: "add" };

/** The data sheet's tabs: the datasets (and Browse), adding a file, boundary years; also their address (`view=`). */
export type DataTab = "datasets" | "add" | "boundary";

/** What the rail, the palette or an address asks of the data sheet: a tab; `n` makes each new. */
export interface DataStart { step: DataTab; n: number }

const DATA_TABS: { tab: DataTab; text: string }[] = [
  { tab: "datasets", text: "Datasets" }, { tab: "add", text: "Add data" }, { tab: "boundary", text: "Boundary years" },
];

/** A tab's first step. */
const stepOf = (t: DataTab | undefined): Step => (t === "boundary" ? { kind: "boundary", preview: null } : t === "add" ? { kind: "add" } : { kind: "start" });

/** Only a table's matches can be reviewed from its pinned file (lines have none; a bridged
 * table's are matched again from Boundary years). */
const isTable = (d: { kind?: string } | null | undefined) => !d?.kind || d.kind === "table";
/** A table or a bridged table has one level; the other kinds are on every level (their `level` is the map's). */
const atOneLevel = (d: { kind?: string }) => isTable(d) || d.kind === "bridged";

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

/** Every key that had no exact match, with its verdict so far and its suggestions. */
function unmatchedCsv(rows: MatchRow[]): string {
  const head = ["source_key", "source_parent", "how", "unit_id", "unit_name", "note", "suggestions"];
  const lines = rows.filter((r) => groupOf(r) !== "exact").map((r) => [
    r.source_key, r.source_parent, r.how, r.unit_id, r.unit_name, r.note,
    r.suggestions.map((s) => `${s.name} (${s.unit_id}, ${s.parent_name}, ${s.ratio})`).join("; "),
  ].map(csvCell).join(","));
  return [head.join(","), ...lines].join("\r\n") + "\r\n";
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
  /** The frame's boundaries as the datasets list names them beside a level ("OCHA COD-AB 2026-08-14"). */
  boundaries?: string;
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
}) {
  const [step, setStep] = useState<Step>(stepOf(props.start?.step));
  useEffect(() => {
    if (props.start) setStep(stepOf(props.start.step));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [props.start?.n]);
  const tab: DataTab = step.kind === "start" || step.kind === "browse" ? "datasets" : step.kind === "boundary" ? "boundary" : "add";
  const onTab = props.onTab;
  useEffect(() => onTab?.(tab), [tab, onTab]);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [dragging, setDragging] = useState(false);
  const [formula, setFormula] = useState(false);
  const fileInput = useRef<HTMLInputElement>(null);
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

  async function upload(file: File) {
    if (!/\.(csv|dta|geojson|gpkg|zip)$/i.test(file.name)) {
      setError(`${file.name} is not a CSV, a Stata (.dta) file or a line file (GeoJSON, GeoPackage, zipped shapefile); those are the formats this sheet reads for now.`);
      return;
    }
    opened(await run("Reading the file", () => api.upload(file)));
  }

  /** A file from a web address: downloaded by the server, then read like an upload. */
  async function fromUrl(url: string) {
    opened(await run("Downloading the file", () => api.fetchUrl(url)));
  }

  /** A catalog entry: downloaded and matched with the entry's level, key column and match, in one step. */
  async function addPublic(e: CatalogEntry) {
    const p = await run(`Downloading ${e.title}`, () => api.fetchUrl(e.url));
    if (p) await match(e.id, { sha256: p.sha256, filename: p.filename, level: e.level, key_column: e.key, by: e.by });
  }

  function opened(preview: Preview | null) {
    if (preview?.kind === "lines" || preview?.kind === "polygons") {
      // Polygons here are old boundaries: values on other polygons are added with `anora data add`.
      setStep(preview.kind === "lines" ? { kind: "lines", preview } : { kind: "boundary", preview });
      props.announce(`${preview.filename} read: ${plural(preview.n_rows, preview.kind === "lines" ? "line" : "polygon")}.`);
    } else if (preview?.kind === "raster") {
      setError(`${preview.filename} is a raster; rasters are added with anora data add for now.`);
    } else if (preview) {
      setStep({ kind: "preview", preview });
      props.announce(`${preview.filename} read: ${plural(preview.n_rows, "row")}, ${plural(preview.columns.length, "column")}.`);
    }
  }

  async function match(key: string, req: MatchRequest) {
    const table = await run("Matching the keys", () => api.match(key, req));
    if (!table) return;
    props.onDatasets();
    const origin = new Map(table.rows.map((r) => [rowId(r), groupOf(r)]));
    setStep({ kind: "match", key: table.key, level: req.level, table, origin });
    props.announce(`${plural(table.rows.length, "key")} matched; ${plural(table.unresolved, "key")} need a decision.`);
  }

  async function doImport(key: string, add?: () => Promise<AddResult>) {
    const table = await run(add ? "Measuring the lines on every unit" : "Importing", add ?? (() => api.import(key)));
    if (!table) return;
    props.onDatasets();
    setStep({ kind: "imported", key, table });
    props.announce(table.failed ? "Not imported: a check failed." : "Imported. The checks are listed.");
    toast(table.failed ? `${key}: not imported, a check failed` : `${key} imported: ${add ? "measured on every unit" : plural(table.rows.length, "key")}`, !table.failed);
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
  if (step.kind === "add") {
    title = "Add data";
    kicker = "Add data: a file";
  } else if (step.kind === "preview") {
    title = step.preview.filename;
    kicker = "Add data: choose how to match";
  } else if (step.kind === "lines") {
    title = step.preview.filename;
    kicker = "Add data: lines";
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
        {error && <Failure text={capitalise(error)} />}

        {step.kind === "add" && (
          <>
            <div className={`drop${dragging ? " drop-over" : ""}`}
              onDragOver={(e: DragEvent) => {
                e.preventDefault();
                setDragging(true);
              }}
              onDragLeave={() => setDragging(false)}
              onDrop={(e: DragEvent) => {
                e.preventDefault();
                setDragging(false);
                const f = e.dataTransfer.files[0];
                if (f) void upload(f);
              }}>
              <button type="button" className="btn" disabled={!!busy} onClick={() => fileInput.current?.click()}>
                <Upload size={16} aria-hidden="true" /> Choose a file
              </button>
              <span className="drop-text">or drop a CSV or Stata (.dta) file, or lines (GeoJSON, GeoPackage, zipped shapefile), here</span>
              <input ref={fileInput} type="file" accept=".csv,.dta,.geojson,.gpkg,.zip" hidden aria-label="A CSV or Stata (.dta) file, or a line file"
                onChange={(e) => {
                  const f = e.target.files?.[0];
                  e.target.value = "";
                  if (f) void upload(f);
                }} />
            </div>
            <p className="note">The file is copied into this project (build/sources/, which is not tracked) and
              pinned by its SHA-256; it is never changed. Its keys are matched to one level's units: exact
              matches are taken, every other key is shown for you to confirm or leave out, one by one.</p>
            <FromWeb busy={!!busy} levelText={levelText} onFetch={(u) => void fromUrl(u)} onAdd={(e) => void addPublic(e)} />
          </>
        )}

        {step.kind === "start" && (
          <>
            {props.onFormula && (
              <button type="button" className="btn xw-open" aria-expanded={formula} onClick={() => setFormula((f) => !f)}>
                <Sigma size={16} aria-hidden="true" /> Formula: a new variable from others</button>
            )}
            {formula && props.onFormula && <DataFormula onInsert={props.onFormula} onClose={() => setFormula(false)} />}
            <DatasetList datasets={props.datasets} error={props.datasetsError} shown={props.shown}
              levelText={levelText} boundaries={props.boundaries} onShow={props.onShow} onReview={review} onRetry={props.onDatasets}
              announce={props.announce} onBrowse={(d) => setStep({ kind: "browse", dataset: d?.key ?? null, level: d?.level ?? null })} />
          </>
        )}

        {step.kind === "preview" && (
          <PreviewStep preview={step.preview} levels={props.levels} levelText={levelText}
            existing={props.datasets?.map((d) => d.key) ?? []} busy={!!busy}
            onBack={() => {
              setError(null);
              setStep({ kind: "add" });
            }}
            onMatch={(key, req) => void match(key, req)} />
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
            onTable={(table) => setStep({ ...step, table })}
            onError={setError}
            onImport={() => void doImport(step.key)}
            onBack={() => {
              setError(null);
              setStep({ kind: "start" });
            }} />
        )}

        {step.kind === "browse" && (
          <>
            <BrowseTable key={step.dataset ?? ""} dataset={step.dataset} level={step.level} announce={props.announce}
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

/** A file from a web address, and the public tables known to link to this project's units (GET /api/catalog). */
function FromWeb(props: {
  busy: boolean;
  levelText: (n: number, many?: boolean) => string;
  onFetch: (url: string) => void;
  onAdd: (e: CatalogEntry) => void;
}) {
  const [url, setUrl] = useState("");
  const [entries, setEntries] = useState<CatalogEntry[] | null>(null);
  const [failed, setFailed] = useState<string | null>(null);
  useEffect(() => {
    api.catalog().then(setEntries, (e: unknown) => setFailed(message(e)));
  }, []);
  const ok = /^https?:\/\/\S+$/i.test(url.trim());

  return (
    <>
      <form className="data-form" onSubmit={(e: FormEvent) => {
        e.preventDefault();
        if (ok) props.onFetch(url.trim());
      }}>
        <div className="field">
          <label htmlFor="data-url">Or a file's web address</label>
          <input id="data-url" type="url" value={url} onChange={(e) => setUrl(e.target.value)} spellCheck={false}
            autoComplete="off" placeholder="https://…/table.csv" />
        </div>
        <button type="submit" className="btn" disabled={props.busy || !ok}>Download and read</button>
        <p className="note">Downloaded once and pinned like a file; its address is recorded in sources.tsv.</p>
      </form>

      <section className="public-data" aria-labelledby="public-data-title">
        <h3 id="public-data-title">Public datasets</h3>
        {failed && <Failure text={capitalise(failed)} />}
        {!entries && !failed && <Skeleton rows={2} />}
        {entries && entries.length === 0 && (
          <p className="note">None known yet for this project's boundaries: an entry is listed only after it was
            downloaded and matched to these units.</p>
        )}
        {entries && entries.length > 0 && (
          <ul className="public-list">
            {entries.map((e) => (
              <li key={e.id}>
                <div className="public-head">
                  <a href={e.page} target="_blank" rel="noreferrer">{e.title}</a>
                  <button type="button" className="btn" disabled={props.busy} onClick={() => props.onAdd(e)}
                    aria-label={`Add ${e.title}`}>Add</button>
                </div>
                <p className="note">{e.description}</p>
                <p className="note">{e.publisher}; {e.licence}. Its {e.key} column matched by {e.by} to {props.levelText(e.level, true)};
                  checked {e.verified.date}: {e.verified.matched}.</p>
              </li>
            ))}
          </ul>
        )}
      </section>
    </>
  );
}

function DatasetList(props: {
  datasets: Dataset[] | null;
  error: string | null;
  shown: { key: string; column: string } | null;
  levelText: (n: number, many?: boolean) => string;
  boundaries?: string;
  onShow: (key: string, column: string) => void;
  onReview: (d: Dataset) => void;
  onRetry: () => void;
  /** Open Browse on one dataset, or (null) on every variable. */
  onBrowse: (d: Dataset | null) => void;
  announce: (text: string) => void;
}) {
  const [naming, setNaming] = useState<string | null>(null);     // the dataset whose names are being edited
  if (props.error) return <Failure text={`The datasets could not be listed: ${props.error}`} onRetry={props.onRetry} />;
  if (!props.datasets) return <><p className="visually-hidden">Listing the datasets.</p><Skeleton rows={2} /></>;
  if (!props.datasets.length) return <p className="note">No dataset has been added to this project yet.</p>;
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
            <h4>{d.title?.trim() || d.key} <span className="muted">{d.title?.trim() ? `${d.key}, ` : ""}{d.file}</span></h4>
            <p className="dataset-level">{atOneLevel(d) ? capitalise(props.levelText(d.level)) : "Every level and hexagon"}
              {props.boundaries ? ` · ${props.boundaries}` : ""}</p>
            {how ? <p className="note">{how}; {state}.</p> : <p className="note">{capitalise(props.levelText(d.level, true))} by {d.by} ({d.key_column}); {plural(d.rows, "row")};
              {" "}{count(exact)} exact, {count(d.matches.confirmed ?? 0)} confirmed, {count(d.matches.rejected ?? 0)} left out; {state}.</p>}
            {d.layer ? (
              <ul className="plain-list column-list" aria-label={`Columns of ${d.key}`}>
                {d.columns.map((c) => {
                  const on = props.shown?.key === d.key && props.shown.column === c.name;
                  return (
                    <li key={c.name}>
                      <button type="button" className="btn btn-small" aria-pressed={on} title={`${d.key} → ${c.name}`}
                        onClick={() => props.onShow(d.key, c.name)}>
                        {on ? "On the map: " : "Show "}{columnTitle(c, c.name)}
                      </button>
                    </li>
                  );
                })}
              </ul>
            ) : null}
            {d.layer && <button type="button" className="link browse-one" onClick={() => props.onBrowse(d)}>Browse</button>}
            {isTable(d) && <button type="button" className="link" onClick={() => props.onReview(d)}>Review the matches</button>}
            {naming !== d.key && <button type="button" id={`rename-${d.key}`} className="link" onClick={() => setNaming(d.key)}>Rename</button>}
            {naming === d.key && (
              <NamesForm d={d} onDone={(saved) => {
                setNaming(null);
                // The form goes away with the focus in it: back to its Rename, once that is drawn again.
                window.requestAnimationFrame(() => document.getElementById(`rename-${d.key}`)?.focus());
                if (saved) {
                  props.onRetry();          // list the datasets again, with the new names
                  props.announce(`The names of ${d.key} are saved.`);
                }
              }} />
            )}
          </article>
        );
      })}
    </section>
  );
}

/** The dataset's title and its columns' labels, edited in place (PUT /api/datasets/{key}/names). */
function NamesForm(props: { d: Dataset; onDone: (saved: boolean) => void }) {
  const { d } = props;
  const [title, setTitle] = useState(d.title ?? "");
  const [labels, setLabels] = useState<Record<string, string>>(() => Object.fromEntries(d.columns.map((c) => [c.name, c.label])));
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const id = `names-${d.key}`;

  async function submit(e: FormEvent) {
    e.preventDefault();
    // Only what changed: the recipe's bytes are in a test's data id, so an unchanged save must not rewrite it.
    const changed = Object.fromEntries(Object.entries(labels).filter(([k, v]) => v.trim() !== (d.columns.find((c) => c.name === k)?.label ?? "")));
    const retitled = title.trim() !== (d.title ?? "");
    if (!retitled && !Object.keys(changed).length) return props.onDone(false);
    setBusy(true);
    setError(null);
    try {
      await api.names(d.key, { ...(retitled ? { title } : {}), labels: changed });
      props.onDone(true);
    } catch (err) {
      setError(capitalise(message(err)));
      setBusy(false);
    }
  }

  return (
    <form className="data-form" aria-label={`Names of ${d.key}`} onSubmit={(e) => void submit(e)}>
      <div className="field">
        <label htmlFor={`${id}-title`}>Title</label>
        <input id={`${id}-title`} value={title} placeholder={d.key} autoFocus onChange={(e) => setTitle(e.target.value)} />
      </div>
      {d.columns.map((c, i) => (
        <div className="field" key={c.name}>
          <label htmlFor={`${id}-${i}`}>Label of {c.name}</label>
          <input id={`${id}-${i}`} value={labels[c.name] ?? ""} placeholder={c.name}
            onChange={(e) => setLabels((l) => ({ ...l, [c.name]: e.target.value }))} />
        </div>
      ))}
      <p className="note">Left empty, the key or the column's name is shown. The names are saved in the dataset's recipe,
        so tests already run on it are then marked as run on other data, as after any change to the recipe.</p>
      {error && <p className="error" role="alert">{error}</p>}
      <div className="data-actions">
        <button type="submit" className="btn btn-small btn-primary" disabled={busy}>Save</button>
        <button type="button" className="btn btn-small" disabled={busy} onClick={() => props.onDone(false)}>Cancel</button>
      </div>
    </form>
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
  preview: Preview;
  levels: LevelInfo[];
  levelText: (n: number, many?: boolean) => string;
  existing: string[];
  busy: boolean;
  onBack: () => void;
  onMatch: (key: string, req: MatchRequest) => void;
}) {
  const p = props.preview;
  const [key, setKey] = useState(p.key);
  const [level, setLevel] = useState("");
  const [keyColumn, setKeyColumn] = useState("");
  const [by, setBy] = useState<"" | "code" | "name">("");
  const [parent, setParent] = useState("");
  const [columns, setColumns] = useState<string[]>([]);
  /** Ticked value columns the person marks as a rate or share (the codebook's `rate`). */
  const [rates, setRates] = useState<string[]>([]);
  const missing = [!key.trim() && "a name", !level && "a level", !keyColumn && "the key column", !by && "code or name"].filter(Boolean) as string[];
  const values = p.columns.filter((c) => c !== keyColumn && c !== parent);

  function submit(e: FormEvent) {
    e.preventDefault();
    if (missing.length) return;
    const picked = columns.filter((c) => values.includes(c));
    props.onMatch(key.trim(), {
      sha256: p.sha256, filename: p.filename, level: Number(level), key_column: keyColumn, by: by as "code" | "name",
      ...(by === "name" && parent ? { parent_column: parent } : {}),
      ...(picked.length ? { columns: picked.map((c) => (rates.includes(c) ? { name: c, rate: true } : c)) } : {}),
    });
  }

  return (
    <form className="data-form" onSubmit={submit}>
      <dl className="facts">
        <div><dt>Rows</dt><dd className="num">{count(p.n_rows)}</dd></div>
        <div><dt>Columns</dt><dd className="num">{count(p.columns.length)}</dd></div>
        <div><dt>Format</dt><dd>{p.format === "dta" ? "Stata .dta" : "CSV"}</dd></div>
        <div><dt>Size</dt><dd className="num">{count(p.size)} bytes</dd></div>
      </dl>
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

      <div className="field">
        <label htmlFor="data-key">Name in this project</label>
        <input id="data-key" value={key} onChange={(e) => setKey(e.target.value)} spellCheck={false} autoComplete="off" />
        {props.existing.includes(key.trim()) && <p className="note">A dataset of this name exists: its recipe is replaced,
          and its saved verdicts are replayed for the keys they cover.</p>}
      </div>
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
      <div className="data-actions">
        <button type="submit" className="btn btn-primary" disabled={props.busy || missing.length > 0}
          aria-describedby={missing.length ? "data-missing" : undefined}>Match</button>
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
  onTable: (t: MatchTable) => void;
  onError: (e: string | null) => void;
  onImport: () => void;
  onBack: () => void;
}) {
  const { table } = props;
  const list = useRef<HTMLDivElement>(null);
  const [saving, setSaving] = useState<string | null>(null);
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
    const g = props.origin.get(rowId(r)) ?? groupOf(r);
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
      const rows = table.rows.map((x) => (rowId(x) === id
        ? { ...x, how: unit ? "confirmed" as const : "rejected" as const, unit_id: unit?.id ?? "", unit_name: unit?.name ?? "" }
        : x));
      props.onTable({ ...table, rows, unresolved: res.unresolved });
      props.announce(`${r.source_key}: ${unit ? `confirmed as ${unit.name}` : "left out"}. ${res.unresolved ? `${plural(res.unresolved, "key")} still to decide.` : "Every key is decided; the dataset can be imported."}`);
      // After React has drawn the verdict, so the row's pending mark is current.
      window.requestAnimationFrame(() => focusNext(id));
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
      if (s && saving === null) void verdict(r, { id: s.unit_id, name: s.name });
    } else if ((e.key === "Delete" || e.key === "x" || e.key === "X") && !e.repeat) {
      e.preventDefault();
      if (saving === null) void verdict(r, null);
    }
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
                    levelName={props.units ? "old unit" : props.levelText(props.level)} saving={saving === rowId(r)} disabled={saving !== null}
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
        <button type="button" className="btn btn-primary" disabled={left > 0 || props.busy || saving !== null}
          aria-describedby="import-state" onClick={props.onImport}>Import</button>
        {exact.length < table.rows.length && (
          <button type="button" className="btn" onClick={() => save(`${props.dataKey}-unmatched.csv`, new Blob([unmatchedCsv(table.rows)], { type: "text/csv;charset=utf-8" }))}>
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

  const verdictText = r.how === "confirmed" ? <>Confirmed: <b>{r.unit_name}</b> <span className="muted">({r.unit_id})</span></>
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
