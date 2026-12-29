// Boundary years (src/anora/ingest/crosswalk.py): old polygons compared with the frame's units at one
// level, each old unit classed (unchanged, renamed, split, merged, redrawn, no match) with the shares
// of every piece; the kinds can be drawn on the map; and a table keyed to the old units can be
// bridged onto the frame. The bridged table's keys go to the data sheet's usual match step (one by
// one), then its import and checks. The server builds, classifies and checks everything.
import { useEffect, useMemo, useRef, useState, type FormEvent, type RefObject } from "react";
import { GitCompareArrows, Map as MapIcon, Upload } from "lucide-react";
import { api, type AddResult, type Crosswalk, type CrosswalkKind, type Dataset, type LevelInfo, type Preview } from "./api";
import { columnTitle } from "./Data";
import { tooLarge, type AddFromDisk, type FilePreview } from "./DropZone";
import { capitalise, count, plural, sortChecks } from "./format";
import type { FigureKey } from "./Maps";
import type { Choropleth } from "./MapView";
import { CheckList, Failure, Skeleton } from "./Panels";
import "./outputs.css";
import { Lead } from "./Why";

type Row = NonNullable<Crosswalk["rows"]>[number];
type Run = <T>(what: string, fn: () => Promise<T>) => Promise<T | null>;

/** The kinds a frame unit can take on the map, each a step of the bivariate tokens (tokens.css):
 * nine colours validated apart, so any six of them stay apart. */
const MAP_KINDS: { kind: CrosswalkKind; step: number; text: string }[] = [
  { kind: "unchanged", step: 1, text: "Unchanged" },
  { kind: "renamed", step: 2, text: "Renamed" },
  { kind: "split", step: 3, text: "Split (from one old unit)" },
  { kind: "merged", step: 9, text: "Merged (from several)" },
  { kind: "redrawn", step: 7, text: "Redrawn" },
  { kind: "new", step: 5, text: "New (no old unit)" },
];
const ALL_KINDS: CrosswalkKind[] = ["unchanged", "renamed", "split", "merged", "redrawn", "no-match", "new", "sliver"];
const CHANGED: CrosswalkKind[] = ["split", "merged", "redrawn"];
const pct = new Intl.NumberFormat("en-US", { style: "percent", maximumFractionDigits: 1 });
const share = (v: number | null) => (v === null ? "—" : pct.format(v));

/** A crosswalk's kinds on the frame's units: each unit takes the kind of the old unit holding most
 * of it (slivers aside). */
export interface KindsMap {
  key: string; level: number; levelName: string; choropleth: Choropleth;
  /** Another layer drawn as kinds (Explore's clusters): its key's text, one row per step of choropleth.units. */
  legend?: { title: string; kind: string; rows: { text: string; step: number }[]; source: string; noData: string };
  /** The level's units in no step are drawn as noData (a test's layer: the units outside it). */
  rest?: boolean;
}

/** A crosswalk as a map layer: each frame unit takes the kind of the old unit holding most of it (slivers and no-match left out). */
export function kindsMap(xw: Crosswalk): KindsMap {
  const best = new Map<string, Row>();
  for (const r of xw.rows ?? []) {
    if (!r.unit_id || r.kind === "sliver" || r.kind === "no-match") continue;
    const had = best.get(r.unit_id);
    if (!had || (r.share_of_new ?? 0) > (had.share_of_new ?? 0)) best.set(r.unit_id, r);
  }
  const units = MAP_KINDS.map(() => [] as string[]);
  for (const [id, r] of best) units[MAP_KINDS.findIndex((k) => k.kind === r.kind)]?.push(id);
  return { key: xw.key, level: xw.level, levelName: xw.level_name,
    choropleth: { level: xw.level, steps: MAP_KINDS.map((k) => k.step), units, noData: [], palette: "biv" } };
}

const KIND_TITLE = (k: KindsMap) => k.legend?.kind ?? `Boundary years: each ${k.levelName} by what the old unit holding most of it became`;
const KIND_ROWS = (k: KindsMap) => k.legend?.rows ?? MAP_KINDS;
const KIND_SOURCE = (k: KindsMap) => k.legend?.source ?? `Kinds from crosswalks/${k.key}.tsv`;
const swatch = (k: KindsMap, step: number) => `--${k.choropleth.palette ?? "biv"}-${step}`;

/** The kinds' key for an exported figure. */
export function kindsFigureKey(k: KindsMap, colour: (v: string) => string): FigureKey {
  return {
    title: k.legend?.title ?? `Boundary years: ${k.key}`, kind: KIND_TITLE(k),
    rows: KIND_ROWS(k).map((m, i) => ({ color: colour(swatch(k, m.step)), text: m.text, n: k.choropleth.units[i]!.length })),
    noData: { text: k.legend?.noData ?? "No old unit", n: k.choropleth.noData.length }, notes: [], source: KIND_SOURCE(k),
  };
}

/** The map's key for the kinds, in the data legend's place and look. */
export function KindsLegend(props: { kinds: KindsMap; elsewhere: { levelName: string; onShow: () => void } | null; onClear: () => void }) {
  const ch = props.kinds.choropleth;
  return (
    <section className="legend legend-kinds" aria-labelledby="legend-title">
      <div className="legend-head">
        <h2 id="legend-title">{props.kinds.legend?.title ?? props.kinds.key}</h2>
        <button type="button" className="link legend-clear" onClick={props.onClear}>Remove from the map</button>
      </div>
      {props.elsewhere && (
        <p className="legend-note">Drawn at the {props.elsewhere.levelName} level.{" "}
          <button type="button" className="link" onClick={props.elsewhere.onShow}>Show it</button></p>
      )}
      <p className="legend-kind">{KIND_TITLE(props.kinds)}</p>
      <ul className="legend-rows">
        {KIND_ROWS(props.kinds).map((k, i) => (
          <li key={k.text}>
            <span className="swatch" style={{ background: `var(${swatch(props.kinds, k.step)})` }} aria-hidden="true" />
            <span className="legend-bounds">{k.text}</span>
            <span className="legend-n num">{count(ch.units[i]!.length)}</span>
          </li>
        ))}
      </ul>
      <p className="legend-source">{KIND_SOURCE(props.kinds)}</p>
    </section>
  );
}

/** The commands that add Boundary years' two files from disk when they are over the upload limit (DropZone.tsx, tooLarge). */
const CROSSWALK_ADD: AddFromDisk = { command: "anora crosswalk add", needs: "it also needs --id, the old units' id column",
  reads: "the polygons", smaller: "" };
const BRIDGED_ADD: AddFromDisk = { command: "anora data add", needs: "a table keyed by the old units also needs "
  + "--old-boundaries with the crosswalk's key, and --key", reads: "a table", smaller: " (only the rows and columns the study needs)" };

type View =
  | { kind: "list" }
  | { kind: "setup"; preview: Preview }
  | { kind: "summary"; xw: Crosswalk }
  | { kind: "bridge"; xw: Crosswalk; preview: Preview };

/** The boundary-years step of the data sheet: the list (GET /api/crosswalks), a new one (POST /api/crosswalks), its summary, and a bridged table. */
export function BoundaryYears(props: {
  levels: LevelInfo[];
  datasets: Dataset[] | null;
  /** A polygon file already uploaded in the data sheet. */
  initial: Preview | null;
  busy: boolean;
  run: Run;
  announce: (t: string) => void;
  /** The kinds drawn on the map (the crosswalk's key), and drawing or removing them. */
  kindsShown: string | null;
  onKinds: (k: KindsMap | null) => void;
  /** The bridged table's keys, to the match step; `units` are the old units to choose from. */
  onMatch: (table: AddResult, level: number, units: { id: string; name: string }[]) => void;
  onError: (e: string) => void;
}) {
  const [view, setView] = useState<View>(props.initial ? { kind: "setup", preview: props.initial } : { kind: "list" });
  const [list, setList] = useState<Crosswalk[] | null>(null);
  const [listError, setListError] = useState<string | null>(null);
  const polygons = useRef<HTMLInputElement>(null);
  const table = useRef<HTMLInputElement>(null);

  const load = () => {
    setListError(null);
    api.crosswalks().then(setList).catch((e) => setListError((e as Error).message));
  };
  useEffect(load, []);

  async function upload(file: File, want: "polygons" | "table") {
    const ok = want === "polygons" ? /\.(geojson|gpkg|zip)$/i : /\.(csv|dta)$/i;
    if (!ok.test(file.name)) {
      props.onError(want === "polygons" ? `${file.name} is not a GeoJSON, GeoPackage or zipped shapefile.`
        : `${file.name} is not a CSV or Stata (.dta) file.`);
      return;
    }
    const big = tooLarge(file, want === "polygons" ? CROSSWALK_ADD : BRIDGED_ADD);
    if (big) return props.onError(big);
    const p = await props.run("Reading the file", () => api.upload(file));
    if (!p) return;
    if (want === "polygons") {
      if (p.kind !== "polygons") props.onError(`${p.filename} holds ${p.kind === "lines" ? "lines" : "no polygons"}: old boundaries are polygons.`);
      else setView({ kind: "setup", preview: p });
    } else if (view.kind === "summary") {
      setView({ kind: "bridge", xw: view.xw, preview: p });
      props.announce(`${p.filename} read: ${plural(p.n_rows, "row")}.`);
    }
  }

  async function open(key: string) {
    const xw = await props.run("Reading the crosswalk", () => api.crosswalk(key));
    if (xw) setView({ kind: "summary", xw });
  }

  const pick = (ref: RefObject<HTMLInputElement | null>, want: "polygons" | "table", accept: string, label: string) => (
    <input ref={ref} type="file" accept={accept} hidden aria-label={label}
      onChange={(e) => {
        const f = e.target.files?.[0];
        e.target.value = "";
        if (f) void upload(f, want);
      }} />
  );

  return (
    <div className="xw">
      {pick(polygons, "polygons", ".geojson,.gpkg,.zip", "The old boundaries: a GeoJSON, GeoPackage or zipped shapefile")}
      {pick(table, "table", ".csv,.dta", "A table keyed by the old units: CSV or Stata (.dta)")}

      {view.kind === "list" && (
        <>
          <p className="note">Older (or newer) boundaries of this country compared with the frame's units: which old
            units were kept, renamed, split, merged or redrawn, by how much of each lies in each unit. A table keyed by
            the old units can then be moved onto the frame.</p>
          <div className="drop">
            <button type="button" className="btn" disabled={props.busy} onClick={() => polygons.current?.click()}>
              <Upload size={16} aria-hidden="true" /> Choose the old boundaries</button>
            <span className="drop-text">a GeoJSON, a GeoPackage or a zipped shapefile of polygons</span>
          </div>
          {listError ? <Failure text={`The crosswalks could not be listed: ${listError}`} onRetry={load} />
            : !list ? <Skeleton rows={2} />
              : list.length ? (
                <section className="xw-list" aria-labelledby="xw-list-title">
                  <h3 id="xw-list-title">In this project <span className="count num">{count(list.length)}</span></h3>
                  <ul className="plain-list">
                    {list.map((x) => (
                      <li key={x.key}>
                        <button type="button" className="btn btn-small" onClick={() => void open(x.key)}>{x.key}</button>
                        <span className="muted"> {x.file}, against the {x.level_name} level; {Object.entries(x.counts).map(([k, n]) => `${count(n)} ${k}`).join(", ")}</span>
                      </li>
                    ))}
                  </ul>
                </section>
              ) : <p className="note">No crosswalk has been built in this project yet.</p>}
        </>
      )}

      {view.kind === "setup" && (
        <SetupForm preview={view.preview} levels={props.levels} busy={props.busy}
          onBack={() => setView({ kind: "list" })}
          onBuild={async (body) => {
            const xw = await props.run("Comparing the old boundaries with the frame", () => api.buildCrosswalk(body));
            if (!xw) return;
            setView({ kind: "summary", xw });
            load();
            props.announce(`Crosswalk ${xw.key} built: ${Object.entries(xw.counts).map(([k, n]) => `${n} ${k}`).join(", ")}.`);
          }} />
      )}

      {view.kind === "summary" && (
        <Summary xw={view.xw} busy={props.busy} shown={props.kindsShown === view.xw.key}
          onKinds={(on) => props.onKinds(on ? kindsMap(view.xw) : null)}
          onBridge={() => table.current?.click()}
          onBack={() => setView({ kind: "list" })} />
      )}

      {view.kind === "bridge" && (
        <BridgeForm xw={view.xw} preview={view.preview} datasets={props.datasets} busy={props.busy}
          onBack={() => setView({ kind: "summary", xw: view.xw })}
          onSubmit={async (key, body) => {
            const t = await props.run("Matching the keys to the old units", () => api.add(key, body));
            if (!t) return;
            const olds = new Map<string, string>();
            for (const r of view.xw.rows ?? []) if (r.old_id) olds.set(r.old_id, r.old_name || r.old_id);
            props.onMatch(t, view.xw.level, [...olds].map(([id, name]) => ({ id, name })));
          }} />
      )}
    </div>
  );
}

function SetupForm(props: {
  preview: Preview;
  levels: LevelInfo[];
  busy: boolean;
  onBack: () => void;
  onBuild: (body: { sha256: string; filename: string; id_column: string; name_column?: string; level?: number; key?: string }) => void;
}) {
  const p = props.preview;
  const [key, setKey] = useState(p.key);
  const [id, setId] = useState("");
  const [name, setName] = useState("");
  const [level, setLevel] = useState("");
  const missing = [!key.trim() && "a name", !id && "the id column"].filter(Boolean) as string[];
  function submit(e: FormEvent) {
    e.preventDefault();
    if (missing.length) return;
    props.onBuild({ sha256: p.sha256, filename: p.filename, id_column: id, key: key.trim(),
      ...(name ? { name_column: name } : {}), ...(level ? { level: Number(level) } : {}) });
  }
  return (
    <form className="data-form" onSubmit={submit}>
      <dl className="facts">
        <div><dt>Polygons</dt><dd className="num">{count(p.n_rows)}</dd></div>
        <div><dt>Columns</dt><dd className="num">{count(p.columns.length)}</dd></div>
        <div><dt>File</dt><dd>{p.filename}</dd></div>
      </dl>
      <div className="field">
        <label htmlFor="xw-key">Name in this project</label>
        <input id="xw-key" value={key} onChange={(e) => setKey(e.target.value)} spellCheck={false} autoComplete="off" />
      </div>
      <div className="field">
        <label htmlFor="xw-id">Each old unit's id</label>
        <select id="xw-id" value={id} onChange={(e) => setId(e.target.value)}>
          <option value="" disabled>Choose a column</option>
          {p.columns.map((c) => <option key={c} value={c}>{c}</option>)}
        </select>
      </div>
      <div className="field">
        <label htmlFor="xw-name">Its name (optional; a table can then be matched by name)</label>
        <select id="xw-name" value={name} onChange={(e) => setName(e.target.value)}>
          <option value="">None</option>
          {p.columns.filter((c) => c !== id).map((c) => <option key={c} value={c}>{c}</option>)}
        </select>
      </div>
      <div className="field">
        <label htmlFor="xw-level">Compare with the frame's</label>
        <select id="xw-level" value={level} onChange={(e) => setLevel(e.target.value)}>
          <option value="">Level closest in number of units</option>
          {props.levels.filter((l) => l.level > 0).map((l) => <option key={l.level} value={l.level}>{capitalise(l.name_plural ?? l.name ?? `level ${l.level}`)} ({count(l.n_units)})</option>)}
        </select>
      </div>
      <div className="data-actions">
        <button type="submit" className="btn btn-primary" disabled={props.busy || missing.length > 0}>
          <GitCompareArrows size={16} aria-hidden="true" /> Build the crosswalk</button>
        <button type="button" className="btn" onClick={props.onBack}>Back</button>
      </div>
      {missing.length > 0 && <p className="note">Still to choose: {missing.join(", ")}.</p>}
    </form>
  );
}

function Summary(props: { xw: Crosswalk; busy: boolean; shown: boolean; onKinds: (on: boolean) => void; onBridge: () => void; onBack: () => void }) {
  const { xw } = props;
  // The changed old units, each with its pieces (slivers aside).
  const changed = useMemo(() => {
    const by = new Map<string, Row[]>();
    for (const r of xw.rows ?? []) {
      if (!CHANGED.includes(r.kind)) continue;
      by.set(r.old_id, [...(by.get(r.old_id) ?? []), r]);
    }
    return [...by.values()];
  }, [xw]);
  return (
    <div className="xw-summary">
      <dl className="facts">
        <div><dt>Old boundaries</dt><dd>{xw.file}</dd></div>
        <div><dt>Compared with</dt><dd>{capitalise(xw.level_name)} (level {xw.level})</dd></div>
        <div><dt>Id</dt><dd>{xw.id_column}{xw.name_column ? `, name ${xw.name_column}` : ""}</dd></div>
        <div><dt>Sliver below</dt><dd className="num">{pct.format(xw.sliver_tolerance)}</dd></div>
      </dl>
      <ul className="kind-chips" aria-label="Old units by kind">
        {ALL_KINDS.filter((k) => xw.counts[k]).map((k) => {
          const m = MAP_KINDS.find((x) => x.kind === k);
          return (
            <li key={k} className="kind-chip" data-kind={k}>
              {m ? <span className="swatch" style={{ background: `var(--biv-${m.step})` }} aria-hidden="true" /> : null}
              <span className="num">{count(xw.counts[k]!)}</span> {k}
            </li>
          );
        })}
      </ul>
      <p className="note">Old units by kind; “new” counts {xw.level_name} units no old unit covers, “sliver” the pieces
        below the tolerance (edge noise, never used as weights).</p>
      <div className="data-actions">
        <button type="button" className="btn" aria-pressed={props.shown} disabled={!xw.built} onClick={() => props.onKinds(!props.shown)}>
          <MapIcon size={16} aria-hidden="true" /> {props.shown ? "On the map: remove" : "Show the kinds on the map"}</button>
        <button type="button" className="btn btn-primary xw-bridge" disabled={!xw.built || props.busy} onClick={props.onBridge}>
          <Upload size={16} aria-hidden="true" /> Bridge a table onto these units</button>
      </div>
      {changed.length > 0 && (
        <section className="xw-changed" aria-labelledby="xw-changed-title">
          <h3 id="xw-changed-title">Split, merged and redrawn <span className="count num">{count(changed.length)}</span></h3>
          <div className="cj-table-wrap" tabIndex={0} role="region" aria-label="The changed old units and their pieces">
            <table className="cj-table">
              <thead>
                <tr><th scope="col">Old unit</th><th scope="col">{capitalise(xw.level_name)}</th>
                  <th scope="col" className="num">Of the old</th><th scope="col" className="num">Of the {xw.level_name}</th></tr>
              </thead>
              {changed.map((rows) => (
                <tbody key={rows[0]!.old_id}>
                  {rows.map((r, i) => (
                    <tr key={r.unit_id || i}>
                      {i === 0 && <th scope="row" rowSpan={rows.length}>{r.old_name || r.old_id} <span className="muted">({r.old_id})</span><br /><span className="tag">{r.kind}</span></th>}
                      <td>{r.unit_name || "—"} {r.unit_id && <span className="muted">({r.unit_id})</span>}</td>
                      <td className="num">{share(r.share_of_old)}</td>
                      <td className="num">{share(r.share_of_new)}</td>
                    </tr>
                  ))}
                </tbody>
              ))}
            </table>
          </div>
        </section>
      )}
      <h3 className="xw-checks-title">Checks</h3>
      <CheckList rows={sortChecks(xw.checks)} />
      <div className="data-actions">
        <button type="button" className="btn" onClick={props.onBack}>Back to the crosswalks</button>
      </div>
    </div>
  );
}

type Role = "" | "extensive" | "intensive";

function BridgeForm(props: {
  xw: Crosswalk;
  preview: Preview;
  datasets: Dataset[] | null;
  busy: boolean;
  onBack: () => void;
  onSubmit: (key: string, body: Record<string, unknown>) => void;
}) {
  const p = props.preview;
  // A CSV is read in the reading the preview was read in (the server's proposal), named below and sent with the import.
  const d = (p as FilePreview).dialect;
  const [key, setKey] = useState(p.key);
  const [keyColumn, setKeyColumn] = useState("");
  const [by, setBy] = useState<"code" | "name">(props.xw.name_column ? "name" : "code");
  const [roles, setRoles] = useState<Record<string, Role>>({});
  const [weights, setWeights] = useState("area");
  const ext = p.columns.filter((c) => c !== keyColumn && roles[c] === "extensive");
  const int = p.columns.filter((c) => c !== keyColumn && roles[c] === "intensive");
  const missing = [!key.trim() && "a name", !keyColumn && "the key column", !ext.length && !int.length && "a value column"].filter(Boolean) as string[];
  function submit(e: FormEvent) {
    e.preventDefault();
    if (missing.length) return;
    props.onSubmit(key.trim(), { kind: "bridged", sha256: p.sha256, filename: p.filename, crosswalk: props.xw.key,
      key_column: keyColumn, by, extensive: ext, intensive: int, weights,
      ...(d ? { encoding: d.encoding, delimiter: d.delimiter, decimal: d.decimal } : {}) });
  }
  return (
    <form className="data-form" onSubmit={submit}>
      <Lead why={<>Its keys are matched to the old units (exact matches taken, every other key confirmed one by one),
        then each value is moved onto the {props.xw.level_name} units by the shares of the pieces.{d && <> {d.found} The
        import reads it so.</>}</>}>{p.filename}: {plural(p.n_rows, "row")}, keyed by the old units of {props.xw.key}.</Lead>
      <div className="field">
        <label htmlFor="br-key">Name in this project</label>
        <input id="br-key" value={key} onChange={(e) => setKey(e.target.value)} spellCheck={false} autoComplete="off" />
      </div>
      <div className="field">
        <label htmlFor="br-keycol">Key column (the old unit)</label>
        <select id="br-keycol" value={keyColumn} onChange={(e) => setKeyColumn(e.target.value)}>
          <option value="" disabled>Choose a column</option>
          {p.columns.map((c) => <option key={c} value={c}>{c}</option>)}
        </select>
      </div>
      <fieldset className="field">
        <legend>The key holds the old unit's</legend>
        <label className="choice"><input type="radio" name="br-by" checked={by === "code"} onChange={() => setBy("code")} /> id ({props.xw.id_column})</label>
        <label className="choice"><input type="radio" name="br-by" checked={by === "name"} disabled={!props.xw.name_column} onChange={() => setBy("name")} />
          {" "}name{props.xw.name_column ? ` (${props.xw.name_column})` : " (the crosswalk has no names)"}</label>
      </fieldset>
      <fieldset className="field">
        <legend>Value columns</legend>
        {p.columns.filter((c) => c !== keyColumn).map((c) => (
          <div key={c} className="br-role">
            <label htmlFor={`br-role-${c}`}>{c}</label>
            <select id={`br-role-${c}`} value={roles[c] ?? ""} onChange={(e) => setRoles((r) => ({ ...r, [c]: e.target.value as Role }))}>
              <option value="">Not used</option>
              <option value="extensive">A total (extensive): split between units</option>
              <option value="intensive">A rate or mean (intensive): averaged</option>
            </select>
          </div>
        ))}
      </fieldset>
      <div className="field">
        <label htmlFor="br-weights">Weights</label>
        <select id="br-weights" value={weights} onChange={(e) => setWeights(e.target.value)}>
          <option value="area">Area: each piece by its share of the area</option>
          {(props.datasets ?? []).filter((d) => d.layer && !d.retired).map((d) => (
            <optgroup key={d.key} label={`Population: ${d.key}`}>
              {d.columns.map((c) => <option key={c.name} value={`population:${d.key}.${c.name}`}>{columnTitle(c, c.name)}</option>)}
            </optgroup>
          ))}
        </select>
        <p className="note">A population (a layer at the {props.xw.level_name} level) is spread evenly over each unit's area; a
          value bridged with it is modelled.</p>
      </div>
      <div className="data-actions">
        <button type="submit" className="btn btn-primary" disabled={props.busy || missing.length > 0}>Match</button>
        <button type="button" className="btn" onClick={props.onBack}>Back</button>
      </div>
      {missing.length > 0 && <p className="note">Still to choose: {missing.join(", ")}.</p>}
    </form>
  );
}
