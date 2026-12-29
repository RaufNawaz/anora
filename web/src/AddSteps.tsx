// The data sheet's steps for the kinds of file that have no matching step (docs/PLAN_1_0.md 0.2, "One drop zone"):
// points (a table's latitude and longitude, with the DHS displacement as a choice; src/anora/ingest/points.py), a
// raster (src/anora/ingest/raster.py) and values on polygons (src/anora/ingest/interpolate.py). Each sends a person's
// choices to POST /api/datasets/{key}/add; the server reads, places and checks, and the data sheet shows its checks.
// Nothing is chosen for the person: every column and statistic starts unchosen or at the importer's own default.
import { useEffect, useState, type FormEvent, type ReactNode } from "react";
import { count, plural } from "./format";
import { formatName, type FilePreview } from "./DropZone";
import { Lead } from "./Why";

// --- points ------------------------------------------------------------------------------------------------

/** The points choices of a table's preview step. */
export interface PointsChoice {
  lat: string;
  lon: string;
  displacement: "none" | "dhs";
  urban: string;
  value: string;
  stat: "sum" | "mean";
  maxOutside: string;
}

export const NO_POINTS: PointsChoice = { lat: "", lon: "", displacement: "none", urban: "", value: "", stat: "sum", maxOutside: "0" };

/** What is still to choose before the points can be imported. */
export function pointsMissing(v: PointsChoice): string[] {
  const n = Number(v.maxOutside);
  return [
    !v.lat && "the latitude column", !v.lon && "the longitude column",
    v.displacement === "dhs" && !v.urban && "the urban/rural column",
    !(v.maxOutside.trim() !== "" && Number.isInteger(n) && n >= 0) && "how many points may lie outside (a whole number, 0 or more)",
  ].filter(Boolean) as string[];
}

/** POST /api/datasets/{key}/add's body for points (ingest_routes.py). */
export function pointsBody(v: PointsChoice): Record<string, unknown> {
  return {
    kind: "points", lat: v.lat, lon: v.lon, displacement: v.displacement, urban_column: v.displacement === "dhs" ? v.urban : "",
    value_column: v.value, value_stat: v.stat, max_outside: Number(v.maxOutside),
  };
}

/** The points fields: coordinates, the DHS displacement, a value column, what may lie outside. */
export function PointsFields(props: { columns: string[]; value: PointsChoice; onChange: (v: PointsChoice) => void }) {
  const v = props.value;
  const set = (patch: Partial<PointsChoice>) => props.onChange({ ...v, ...patch });
  const column = (id: string, label: string, val: string, onPick: (c: string) => void, optional = false, note?: ReactNode) => (
    <div className="field">
      <label htmlFor={id}>{label}</label>
      <select id={id} value={val} onChange={(e) => onPick(e.target.value)}>
        <option value="" disabled={!optional}>{optional ? "None" : "Choose a column"}</option>
        {props.columns.map((c) => <option key={c} value={c}>{c}</option>)}
      </select>
      {note}
    </div>
  );
  return (
    <>
      {column("pts-lat", "Latitude column (degrees)", v.lat, (c) => set({ lat: c }))}
      {column("pts-lon", "Longitude column (degrees)", v.lon, (c) => set({ lon: c }))}
      <fieldset className="field">
        <legend>The positions are</legend>
        <label className="choice"><input type="radio" name="pts-displacement" value="none" checked={v.displacement === "none"}
          onChange={() => set({ displacement: "none" })} /> as published: each point is counted in the unit and hexagon that hold it</label>
        <label className="choice"><input type="radio" name="pts-displacement" value="dhs" checked={v.displacement === "dhs"}
          onChange={() => set({ displacement: "dhs" })} /> displaced by the DHS: each point is spread over a disc around its
          published position (2 km urban; 5 km rural, 10 km for 1 in 100), cut to the study area</label>
        {v.displacement === "dhs" && <p className="note">The counts are then expected counts, not whole numbers, and are
          recorded as modelled in the codebook, with the method.</p>}
      </fieldset>
      {v.displacement === "dhs" && column("pts-urban", "Urban/rural column (U, R, urban or rural)", v.urban, (c) => set({ urban: c }))}
      {column("pts-value", "A value to total or average per unit (optional)", v.value, (c) => set({ value: c }), true)}
      {v.value && (
        <fieldset className="field">
          <legend>Per unit, its</legend>
          <label className="choice"><input type="radio" name="pts-stat" value="sum" checked={v.stat === "sum"} onChange={() => set({ stat: "sum" })} /> sum</label>
          <label className="choice"><input type="radio" name="pts-stat" value="mean" checked={v.stat === "mean"} onChange={() => set({ stat: "mean" })} /> mean</label>
        </fieldset>
      )}
      <div className="field">
        <label htmlFor="pts-outside">Points that may lie outside the study area</label>
        <input id="pts-outside" type="number" min={0} step={1} inputMode="numeric" value={v.maxOutside}
          onChange={(e) => set({ maxOutside: e.target.value })} />
        <p className="note">Each one is listed by its row in the checks; more than this many fails the import.</p>
      </div>
      <p className="note">Coordinates stay in the pinned file under build/sources (never tracked); the layer holds counts only.</p>
    </>
  );
}

// --- a raster ----------------------------------------------------------------------------------------------

/** The raster step: its facts, then the band, the statistic and whether negative cells are values. */
export function RasterStep(props: {
  preview: FilePreview;
  existing: string[];
  busy: boolean;
  onImport: (key: string, body: Record<string, unknown>) => void;
  onBack: () => void;
}) {
  const p = props.preview;
  const r = p.raster;
  const [key, setKey] = useState(p.key);
  const [band, setBand] = useState(1);
  const [stat, setStat] = useState<"mean" | "sum">("mean");
  const [negatives, setNegatives] = useState(false);
  const missing = [!key.trim() && "a name"].filter(Boolean) as string[];

  function submit(e: FormEvent) {
    e.preventDefault();
    if (missing.length) return;
    props.onImport(key.trim(), { kind: "raster", sha256: p.sha256, filename: p.filename, band, stat, negatives_valid: negatives });
  }

  return (
    <form className="data-form" onSubmit={submit}>
      <dl className="facts">
        <div><dt>Size</dt><dd className="num">{r ? `${count(r.width)} x ${count(r.height)} cells` : "?"}</dd></div>
        <div><dt>Bands</dt><dd className="num">{r ? count(r.bands) : "?"}</dd></div>
        <div><dt>Cell</dt><dd>{r?.resolution ?? "?"}</dd></div>
        <div><dt>CRS</dt><dd>{r?.crs ?? "none"}</dd></div>
        <div><dt>Type</dt><dd>{r?.dtype ?? "?"}</dd></div>
        <div><dt>No data</dt><dd className="num">{r?.nodata ?? "not set"}</dd></div>
        <div><dt>Format</dt><dd>{formatName(p.format)}</dd></div>
        <div><dt>Size on disk</dt><dd className="num">{count(p.size)} bytes</dd></div>
      </dl>
      <Lead why={<>Each cell is weighted by the share of its area inside the unit. It is never resampled. A raster that
        does not cover the study area fails the import's checks.</>}>A raster is placed on every unit of every level and
        on every hexagon.</Lead>
      <div className="field">
        <label htmlFor="raster-key">Name in this project</label>
        <input id="raster-key" value={key} onChange={(e) => setKey(e.target.value)} spellCheck={false} autoComplete="off" />
        {props.existing.includes(key.trim()) && <p className="note">A dataset of this name exists: its recipe is replaced.</p>}
      </div>
      {r && r.bands > 1 && (
        <div className="field">
          <label htmlFor="raster-band">Band</label>
          <select id="raster-band" value={band} onChange={(e) => setBand(Number(e.target.value))}>
            {Array.from({ length: r.bands }, (_, i) => <option key={i} value={i + 1}>{i + 1}</option>)}
          </select>
        </div>
      )}
      <fieldset className="field">
        <legend>Per unit, the cells'</legend>
        <label className="choice"><input type="radio" name="raster-stat" value="mean" checked={stat === "mean"} onChange={() => setStat("mean")} /> mean
          <span className="muted"> (a density, a rate, a height)</span></label>
        <label className="choice"><input type="radio" name="raster-stat" value="sum" checked={stat === "sum"} onChange={() => setStat("sum")} /> sum
          <span className="muted"> (a count per cell, such as people)</span></label>
      </fieldset>
      <label className="choice"><input type="checkbox" checked={negatives} onChange={(e) => setNegatives(e.target.checked)} />
        {" "}Negative cells are values <span className="muted">(otherwise each is counted and reported in the checks)</span></label>
      <p className="note">A mean weighted by a second raster on the same grid (such as population) is added with
        {" "}<code>anora data add --weights</code>.</p>
      <div className="data-actions">
        <button type="submit" className="btn btn-primary" disabled={props.busy || missing.length > 0}>Import</button>
        <button type="button" className="btn" onClick={props.onBack}>Choose another file</button>
      </div>
    </form>
  );
}

// --- polygons ----------------------------------------------------------------------------------------------

type Role = "" | "extensive" | "intensive";

/** Polygons: values on them, interpolated onto the frame by area, or old boundaries (Boundary years). */
export function PolygonsStep(props: {
  preview: FilePreview;
  existing: string[];
  busy: boolean;
  onImport: (key: string, body: Record<string, unknown>) => void;
  onBoundary: () => void;
  onBack: () => void;
  /** Read the file's columns from another of its layers (the preview lists one layer's). */
  onLayer?: (layer: string) => void;
}) {
  const p = props.preview;
  const [use, setUse] = useState<"" | "values" | "boundary">("");
  const [key, setKey] = useState(p.key);
  const layer = p.layer ?? p.layers?.[0] ?? "";
  const [id, setId] = useState("");
  const [roles, setRoles] = useState<Record<string, Role>>({});
  // Another layer read: its columns are others, so the id and value columns are chosen again.
  useEffect(() => { setId(""); setRoles({}); }, [p.layer]);
  const values = p.columns.filter((c) => c !== id);
  const chosen = (r: Role) => values.filter((c) => roles[c] === r);
  const missing = [!key.trim() && "a name", !id && "the id column",
    !chosen("extensive").length && !chosen("intensive").length && "a value column (a total or a rate)"].filter(Boolean) as string[];

  function submit(e: FormEvent) {
    e.preventDefault();
    if (use !== "values" || missing.length) return;
    props.onImport(key.trim(), { kind: "polygons", sha256: p.sha256, filename: p.filename, id_column: id,
      extensive: chosen("extensive"), intensive: chosen("intensive"), layer: layer || null });
  }

  return (
    <form className="data-form" onSubmit={submit}>
      <dl className="facts">
        <div><dt>Polygons</dt><dd className="num">{count(p.n_rows)}</dd></div>
        <div><dt>Attributes</dt><dd className="num">{count(p.columns.length)}</dd></div>
        <div><dt>CRS</dt><dd>{p.crs ?? "none"}</dd></div>
        <div><dt>Format</dt><dd>{formatName(p.format)}</dd></div>
      </dl>
      <fieldset className="field">
        <legend>These polygons are</legend>
        <label className="choice"><input type="radio" name="poly-use" value="values" checked={use === "values"} onChange={() => setUse("values")} /> areas
          that carry values, to place on the frame's units by area</label>
        <label className="choice"><input type="radio" name="poly-use" value="boundary" checked={use === "boundary"} onChange={() => setUse("boundary")} /> older
          boundaries of one of the frame's levels, for a crosswalk (Boundary years)</label>
      </fieldset>
      {use === "boundary" && (
        <div className="data-actions">
          <button type="button" className="btn btn-primary" onClick={props.onBoundary}>Continue in Boundary years</button>
        </div>
      )}
      {use === "values" && (
        <>
          <div className="field">
            <label htmlFor="poly-key">Name in this project</label>
            <input id="poly-key" value={key} onChange={(e) => setKey(e.target.value)} spellCheck={false} autoComplete="off" />
            {props.existing.includes(key.trim()) && <p className="note">A dataset of this name exists: its recipe is replaced.</p>}
          </div>
          {(p.layers?.length ?? 0) > 1 && (
            <div className="field">
              <label htmlFor="poly-layer">Layer</label>
              <select id="poly-layer" value={layer} disabled={props.busy || !props.onLayer} onChange={(e) => props.onLayer?.(e.target.value)}>
                {p.layers!.map((l) => <option key={l} value={l}>{l}</option>)}
              </select>
            </div>
          )}
          <div className="field">
            <label htmlFor="poly-id">Id column (one per polygon)</label>
            <select id="poly-id" value={id} onChange={(e) => setId(e.target.value)}>
              <option value="" disabled>Choose a column</option>
              {p.columns.map((c) => <option key={c} value={c}>{c}</option>)}
            </select>
          </div>
          <fieldset className="field">
            <legend>Value columns</legend>
            {values.map((c) => (
              <label key={c} className="choice poly-role">{c}{" "}
                <select aria-label={`How ${c} is placed`} value={roles[c] ?? ""} onChange={(e) => setRoles((r) => ({ ...r, [c]: e.target.value as Role }))}>
                  <option value="">not imported</option>
                  <option value="extensive">a total: split by the share of the polygon's area in each unit</option>
                  <option value="intensive">a rate or mean: averaged by area over the part of the unit covered</option>
                </select>
              </label>
            ))}
            <p className="note">Values placed by area are modelled, and the codebook says so, with the method. The first
              {" "}{plural(Math.min(p.rows.length, 20), "polygon")} are in the preview; the server reads every one.</p>
          </fieldset>
          <div className="data-actions">
            <button type="submit" className="btn btn-primary" disabled={props.busy || missing.length > 0}
              aria-describedby={missing.length ? "poly-missing" : undefined}>Import</button>
          </div>
          {missing.length > 0 && <p id="poly-missing" className="note">Still to choose: {missing.join(", ")}.</p>}
        </>
      )}
      <div className="data-actions">
        <button type="button" className="btn" onClick={props.onBack}>Choose another file</button>
      </div>
    </form>
  );
}
