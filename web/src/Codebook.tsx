// The codebook edited in the app (PLAN_1_0 0.3; PUT /api/datasets/{key}/codebook, anora.ingest.recipe.edit_codebook):
// each value column's label, unit, direction, year, caveat and flags, on the dataset's card in Data. The codebook is a
// project file (recipes/<key>.toml, tracked in git), and the edit is written there and nowhere else: the data id of a
// logged test that read the dataset names the recipe's bytes, so such a test then shows as run on data changed since,
// and the log is never rewritten. The form says so, naming the tests, before it is saved. Nothing is filled in: an
// empty field is "not stated". modelled and method are a table's to state; the other kinds' importers set them.
import { useState, type FormEvent } from "react";
import { apiUrl, send, type Codebook, type Dataset, type LevelInfo } from "./api";
import { capitalise, plural } from "./format";

/** A column's codebook as the recipe holds it, with the flags written only once stated. */
type Entry = Codebook & { modelled?: boolean | null; method?: string | null };
type Fields = Partial<Omit<Entry, "name">>;

export const codebookApi = {
  put: (key: string, column: string, fields: Fields) =>
    send<{ column: Entry; changed: boolean; stale: (string | number)[] | null }>(
      "PUT", apiUrl(`/api/datasets/${encodeURIComponent(key)}/codebook`), { column, fields }),
};

const TEXT = ["label", "unit", "year", "caveat"] as const;
const FLAGS: { field: "rate" | "count" | "population"; label: string; about: string }[] = [
  { field: "rate", label: "A rate or share", about: "its total means nothing" },
  { field: "count", label: "A count", about: "a count outcome Poisson may use" },
  { field: "population", label: "A population", about: "an exposure for a count" },
];
const DIRECTIONS = ["", "higher is better", "lower is better"];

/** true, false or null (not stated) as a select's value and back. */
const tri = (v: boolean | null | undefined) => (v === true ? "true" : v === false ? "false" : "");
const untri = (s: string) => (s === "true" ? true : s === "false" ? false : null);

function TriSelect(props: { id: string; label: string; value: boolean | null | undefined; disabled?: boolean; onChange: (v: boolean | null) => void }) {
  return (
    <label className="field" htmlFor={props.id}>
      <span>{props.label}</span>
      <select id={props.id} value={tri(props.value)} disabled={props.disabled} onChange={(e) => props.onChange(untri(e.target.value))}>
        <option value="">Not stated</option>
        <option value="true">Yes</option>
        <option value="false">No</option>
      </select>
    </label>
  );
}

/** One column's form: only the fields changed are sent. */
function ColumnForm(props: {
  dataset: Dataset; entry: Entry; levels: LevelInfo[]; levelText: (n: number, many?: boolean) => string;
  tests: (string | number)[]; busy: boolean;
  run: (what: string, fn: () => Promise<unknown>) => Promise<unknown>;
  onChanged: (said: string) => void;
}) {
  const d = props.dataset, e = props.entry;
  const [draft, setDraft] = useState<Entry>(e);
  const table = (d.kind ?? "table") === "table";
  const id = (f: string) => `cb-${d.key}-${e.name}-${f}`;
  const changed: Fields = {};
  for (const k of [...TEXT, "direction", "rate", "count", "population", "native_level", "modelled", "method"] as const) {
    const was = e[k] ?? null, now = draft[k] ?? null;
    if (was !== now && !(was === "" && now === null)) (changed as Record<string, unknown>)[k] = typeof now === "string" ? now.trim() : now;
  }
  const any = Object.keys(changed).length > 0;
  const set = (patch: Partial<Entry>) => setDraft((x) => ({ ...x, ...patch }));

  function save(ev: FormEvent) {
    ev.preventDefault();
    if (!any) return;
    void props.run(`Saving the codebook of ${e.name}`, () => codebookApi.put(d.key, e.name, changed)).then((r) => {
      if (!r) return;
      const res = r as Awaited<ReturnType<typeof codebookApi.put>>;
      const stale = res.stale ?? [];
      props.onChanged(`Codebook of ${d.key}.${e.name} saved in recipes/${d.key}.toml`
        + (stale.length ? `; ${plural(stale.length, "logged test")} now ${stale.length === 1 ? "shows" : "show"} as run on data changed since: ${stale.join(", ")}.` : "."));
    });
  }

  return (
    <form className="codebook-column" onSubmit={save} aria-label={`Codebook of ${e.name}`}>
      <h5>{e.name}</h5>
      <div className="codebook-fields">
        {TEXT.map((k) => (
          <label key={k} className="field" htmlFor={id(k)}>
            <span>{capitalise(k)}</span>
            {k === "caveat"
              ? <textarea id={id(k)} rows={2} value={draft[k] ?? ""} onChange={(ev) => set({ [k]: ev.target.value })} />
              : <input id={id(k)} type="text" value={draft[k] ?? ""} onChange={(ev) => set({ [k]: ev.target.value })} />}
          </label>
        ))}
        <label className="field" htmlFor={id("direction")}>
          <span>Direction</span>
          <select id={id("direction")} value={draft.direction ?? ""} onChange={(ev) => set({ direction: ev.target.value })}>
            {(DIRECTIONS.includes(e.direction) ? DIRECTIONS : [...DIRECTIONS, e.direction]).map((v) => <option key={v} value={v}>{v ? capitalise(v) : "Not stated"}</option>)}
          </select>
        </label>
        <label className="field" htmlFor={id("native_level")}>
          <span>Measured at</span>
          <select id={id("native_level")} value={draft.native_level ?? ""} onChange={(ev) => set({ native_level: ev.target.value === "" ? null : Number(ev.target.value) })}>
            <option value="">Not stated</option>
            {props.levels.map((l) => <option key={l.level} value={l.level}>{capitalise(props.levelText(l.level))}</option>)}
          </select>
        </label>
        {FLAGS.map((f) => (
          <TriSelect key={f.field} id={id(f.field)} label={`${f.label} (${f.about})`} value={draft[f.field]}
            disabled={f.field === "count" && d.kind === "points"} onChange={(v) => set({ [f.field]: v })} />
        ))}
        {table ? (
          <>
            <TriSelect id={id("modelled")} label="Modelled (estimated, not measured on the unit)" value={draft.modelled}
              onChange={(v) => set({ modelled: v })} />
            <label className="field" htmlFor={id("method")}>
              <span>Method (how it was made)</span>
              <input id={id("method")} type="text" value={draft.method ?? ""} onChange={(ev) => set({ method: ev.target.value })} />
            </label>
          </>
        ) : (
          <p className="note codebook-set">Modelled: {e.modelled === true ? "yes" : e.modelled === false ? "no" : "not stated"}{e.method ? `; ${e.method}` : ""}. Set by the {d.kind} import.</p>
        )}
      </div>
      {any && props.tests.length > 0 && (
        <p className="note codebook-warning" role="note">Saving changes recipes/{d.key}.toml, which the data id of
          {" "}{props.tests.length === 1 ? "the logged test" : `the ${plural(props.tests.length, "logged test")}`} that read it names
          ({props.tests.join(", ")}): {props.tests.length === 1 ? "it" : "they"} will show as run on data changed since. The log is
          never rewritten; changing the field back makes them current again.</p>
      )}
      <div className="codebook-actions">
        <button type="submit" className="btn btn-small" disabled={props.busy || !any}>Save {e.name}</button>
        {any && <button type="button" className="link" onClick={() => setDraft(e)}>Undo changes</button>}
      </div>
    </form>
  );
}

/** The dataset's codebook, folded on its card. */
export function CodebookEditor(props: {
  dataset: Dataset; levels: LevelInfo[]; levelText: (n: number, many?: boolean) => string;
  /** The logged tests that read the dataset (Remove.tsx's usage). */
  tests: (string | number)[]; busy: boolean;
  run: (what: string, fn: () => Promise<unknown>) => Promise<unknown>;
  onChanged: (said: string) => void;
}) {
  const d = props.dataset;
  if (!d.columns.length) return null;
  return (
    <details className="codebook">
      <summary>Codebook <span className="muted">({plural(d.columns.length, "column")}; recipes/{d.key}.toml)</span></summary>
      {d.columns.map((c) => (
        <ColumnForm key={`${c.name}:${JSON.stringify(c)}`} dataset={d} entry={c as Entry} levels={props.levels} levelText={props.levelText}
          tests={props.tests} busy={props.busy} run={props.run} onChanged={props.onChanged} />
      ))}
    </details>
  );
}
