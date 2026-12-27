// Lines (roads, rivers, rail, borders) measured on every unit of every level and every hexagon
// (src/anora/ingest/lines.py): the step of the data sheet after a line file's preview. It chooses
// the measures, an attribute filter and a population for the buffer share; the server measures and
// checks (conservation, length scale, what lies outside), and the data sheet shows its checks.
import { useState, type FormEvent } from "react";
import type { Dataset, Preview } from "./api";
import { columnTitle } from "./Data";
import { count, plural } from "./format";
import "./outputs.css";
import { Lead } from "./Why";

/** What POST /api/datasets/{key}/add takes for lines. */
export interface LinesRequest {
  kind: "lines";
  sha256: string;
  filename: string;
  measures: string[];
  filter: string;
  population: string;
  layer: string;
}

/** The lines step: measures, filter and population chosen here; onImport sends them (POST /api/datasets/{key}/add). */
export function LinesStep(props: {
  preview: Preview;
  datasets: Dataset[] | null;
  existing: string[];
  busy: boolean;
  onImport: (key: string, body: LinesRequest) => void;
  onBack: () => void;
}) {
  const p = props.preview;
  const [key, setKey] = useState(p.key);
  const [density, setDensity] = useState(true);
  const [distance, setDistance] = useState(true);
  const [buffer, setBuffer] = useState(false);
  const [km, setKm] = useState("2");
  const [filterColumn, setFilterColumn] = useState("");
  const [values, setValues] = useState<string[]>([]);
  const [population, setPopulation] = useState("");
  const [layer, setLayer] = useState(p.layers?.[0] ?? "");

  const kmValue = Number(km);
  const kmOk = !buffer || (km.trim() !== "" && Number.isFinite(kmValue) && kmValue > 0);
  const missing = [
    !key.trim() && "a name",
    !density && !distance && !buffer && "a measure",
    !kmOk && "the buffer's width in km (a number above 0)",
    filterColumn && !values.length && "the values the filter keeps",
  ].filter(Boolean) as string[];
  // The filter's choices: the values seen in the preview's rows (the server reads every feature).
  const col = p.columns.indexOf(filterColumn);
  const seen = col < 0 ? [] : [...new Set(p.rows.map((r) => r[col]).filter((v) => v !== null && v !== "").map(String))].sort();
  const pops = (props.datasets ?? []).filter((d) => d.layer && !d.retired);

  function submit(e: FormEvent) {
    e.preventDefault();
    if (missing.length) return;
    const measures = [density && "density", distance && "distance", buffer && `buffer:${kmValue}`].filter(Boolean) as string[];
    props.onImport(key.trim(), {
      kind: "lines", sha256: p.sha256, filename: p.filename, measures,
      filter: filterColumn ? `${filterColumn}=${values.join(",")}` : "",
      population: buffer ? population : "", layer,
    });
  }

  return (
    <form className="data-form" onSubmit={submit}>
      <dl className="facts">
        <div><dt>Lines</dt><dd className="num">{count(p.n_rows)}</dd></div>
        <div><dt>Attributes</dt><dd className="num">{count(p.columns.length)}</dd></div>
        <div><dt>Format</dt><dd>{p.format}</dd></div>
        <div><dt>Size</dt><dd className="num">{count(p.size)} bytes</dd></div>
      </dl>
      <Lead why={<>Each measure is taken on every unit of every level and on every hexagon, in the frame's equal-area
        projection.</>}>Every feature is a line.</Lead>

      <div className="field">
        <label htmlFor="lines-key">Name in this project</label>
        <input id="lines-key" value={key} onChange={(e) => setKey(e.target.value)} spellCheck={false} autoComplete="off" />
        {props.existing.includes(key.trim()) && <p className="note">A dataset of this name exists: its recipe is replaced.</p>}
      </div>
      {(p.layers?.length ?? 0) > 1 && (
        <div className="field">
          <label htmlFor="lines-layer">Layer</label>
          <select id="lines-layer" value={layer} onChange={(e) => setLayer(e.target.value)}>
            {p.layers!.map((l) => <option key={l} value={l}>{l}</option>)}
          </select>
        </div>
      )}

      <fieldset className="field">
        <legend>Measures</legend>
        <label className="choice"><input type="checkbox" name="lines-density" checked={density} onChange={(e) => setDensity(e.target.checked)} />
          {" "}Density <span className="muted">(km of line in the unit, and per km²)</span></label>
        <label className="choice"><input type="checkbox" name="lines-distance" checked={distance} onChange={(e) => setDistance(e.target.checked)} />
          {" "}Distance <span className="muted">(km from the unit's point to the nearest line)</span></label>
        <div className="lines-buffer">
          <label className="choice"><input type="checkbox" name="lines-buffer" checked={buffer} onChange={(e) => setBuffer(e.target.checked)} />
            {" "}Share within</label>
          <input id="lines-km" type="number" min={0} step="any" inputMode="decimal" value={km} disabled={!buffer}
            aria-label="Buffer width in km" aria-invalid={!kmOk} onChange={(e) => setKm(e.target.value)} />
          <span className="muted">km of a line</span>
        </div>
      </fieldset>

      <div className="field">
        <label htmlFor="lines-filter">Keep only the lines whose attribute is (optional)</label>
        <select id="lines-filter" value={filterColumn} onChange={(e) => { setFilterColumn(e.target.value); setValues([]); }}>
          <option value="">Every line</option>
          {p.columns.map((c) => <option key={c} value={c}>{c}</option>)}
        </select>
        {filterColumn && (seen.length ? (
          <div className="lines-values" role="group" aria-label={`Values of ${filterColumn} to keep`}>
            {seen.map((v) => (
              <label key={v} className="choice"><input type="checkbox" checked={values.includes(v)}
                onChange={(e) => setValues((prev) => (e.target.checked ? [...prev, v] : prev.filter((x) => x !== v)))} /> {v}</label>
            ))}
            <p className="note">The values in the first {plural(p.rows.length, "line")} of the preview.</p>
          </div>
        ) : <p className="note">No value of {filterColumn} in the preview's rows.</p>)}
      </div>

      {buffer && (
        <div className="field">
          <label htmlFor="lines-pop">Weight the share by population (optional)</label>
          <select id="lines-pop" value={population} onChange={(e) => setPopulation(e.target.value)}>
            <option value="">No: the share of the unit's area</option>
            {pops.map((d) => (
              <optgroup key={d.key} label={`${d.key} (${d.file})`}>
                {d.columns.map((c) => <option key={c.name} value={`${d.key}.${c.name}`}>{columnTitle(c, c.name)}</option>)}
              </optgroup>
            ))}
          </select>
          <p className="note">The share of the unit's people within the buffer, the population spread evenly within each
            of its cells or units; such a share is modelled.</p>
        </div>
      )}

      <div className="data-actions">
        <button type="submit" className="btn btn-primary" disabled={props.busy || missing.length > 0}
          aria-describedby={missing.length ? "lines-missing" : undefined}>Import</button>
        <button type="button" className="btn" onClick={props.onBack}>Choose another file</button>
      </div>
      {missing.length > 0 && <p id="lines-missing" className="note">Still to choose: {missing.join(", ")}.</p>}
    </form>
  );
}
