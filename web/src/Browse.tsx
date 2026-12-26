// The data browser (docs/SPEC_WORKBENCH.md, 7 A): one dataset's variables, or every variable, as a table at a unit
// level, one row per unit. The server sorts, filters and pages (src/anora/analysis/browse.py), so a level of 125,000
// hexagons sends only the page shown; a column the plan blinds comes back with no values and cannot be sorted by.
import { useEffect, useRef, useState } from "react";
import { api, type CjUnit } from "./api";
import { rows, type BrowsePage } from "./browseApi";
import { figure } from "./Data";
import { capitalise, count } from "./format";
import { Failure, Skeleton } from "./Panels";

/** Rows per page (the server sends at most 500). */
const PAGE = 100;
/** The filter is sent this long after typing stops. */
const FILTER_WAIT_MS = 250;

function message(e: unknown): string {
  return e instanceof Error ? e.message : String(e);
}

/** The table: a level picker, a filter, sortable headers, a page of rows and Previous / Next. dataset null: every
 * variable at the level; level: the level to start at (the dataset's), else the finest that is not hexagons. */
export function BrowseTable(props: {
  dataset: string | null;
  level: number | null;
  onSelect: (unitId: string, level: number | null) => void;
  announce: (text: string) => void;
}) {
  const [units, setUnits] = useState<CjUnit[] | null>(null);
  const [unit, setUnit] = useState("");
  const [text, setText] = useState("");
  const [q, setQ] = useState("");
  const [sort, setSort] = useState<{ key: string; desc: boolean } | null>(null);
  const [offset, setOffset] = useState(0);
  const [page, setPage] = useState<BrowsePage | null>(null);
  const [pageSort, setPageSort] = useState<typeof sort>(null);   // the order of the rows shown, which aria-sort says
  const [error, setError] = useState<string | null>(null);
  const asked = useRef(0);                          // the latest request: an answer to an earlier one is dropped

  function loadUnits() {
    setError(null);
    api.variables().then((v) => {
      setUnits(v.units);
      const start = v.units.find((u) => props.level !== null && u.level === props.level) ?? v.units.find((u) => u.key !== "hex") ?? v.units[0];
      setUnit((now) => now || start?.key || "");
    }).catch((e) => setError(message(e)));
  }
  // eslint-disable-next-line react-hooks/exhaustive-deps
  useEffect(loadUnits, []);

  useEffect(() => {
    const t = window.setTimeout(() => {
      setQ(text.trim());
      setOffset(0);
    }, FILTER_WAIT_MS);
    return () => window.clearTimeout(t);
  }, [text]);

  const u = units?.find((x) => x.key === unit);
  async function load() {
    if (!unit) return;
    const n = ++asked.current;
    setError(null);
    try {
      const asking = sort;
      const d = await rows({ unit, dataset: props.dataset, sort: sort?.key, desc: sort?.desc, q, offset, limit: PAGE });
      if (n !== asked.current) return;
      setPage(d);
      setPageSort(asking);
      props.announce(d.matched ? `Rows ${count(d.offset + 1)} to ${count(d.offset + d.rows.length)} of ${count(d.matched)}.` : "No row matches.");
    } catch (e) {
      if (n === asked.current) setError(capitalise(message(e)));
    }
  }
  useEffect(() => {
    void load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [unit, q, sort, offset, props.dataset]);

  /** A header click: ascending, then descending, then the table's own order. */
  function sortBy(key: string) {
    setOffset(0);
    setSort((s) => (s?.key !== key ? { key, desc: false } : !s.desc ? { key, desc: true } : null));
  }
  // Said of the rows on screen, not of the order asked for: until the sorted page arrives, the old rows are shown.
  const ariaSort = (key: string) => (pageSort?.key === key ? (pageSort.desc ? "descending" : "ascending") : "none");

  const many = u?.plural ?? "units";
  const shown = page && page.unit === unit ? page : null;
  const to = shown ? shown.offset + shown.rows.length : 0;
  return (
    <section className="browse" aria-labelledby="browse-title">
      <h3 id="browse-title" className="visually-hidden">{props.dataset ? `Browse ${props.dataset}` : "Browse all variables"}</h3>
      <div className="browse-picks">
        <label>
          <span>Unit</span>
          <select value={unit} disabled={!units} onChange={(e) => {
            setUnit(e.target.value);
            setSort(null);
            setOffset(0);
          }}>
            {units?.map((x) => <option key={x.key} value={x.key}>{capitalise(x.plural)} ({count(x.n)})</option>)}
          </select>
        </label>
        <label>
          <span>Filter by name or id</span>
          <input type="search" value={text} onChange={(e) => setText(e.target.value)} spellCheck={false} autoComplete="off" />
        </label>
      </div>
      {error && <Failure text={error} onRetry={units ? () => void load() : loadUnits} />}
      {!shown && !error && <><p className="visually-hidden">Loading the rows.</p><Skeleton rows={4} /></>}
      {shown && (
        <>
          {!shown.columns.length && <p className="note">{props.dataset ? `${props.dataset} has no` : "No variable has"} values
            at the {many}; the {many} are listed alone.</p>}
          {shown.matched === 0 ? (
            <p className="note">{q ? `No ${u?.name ?? "unit"} has “${q}” in its name or id.` : `There are no ${many}.`}</p>
          ) : (
            <div className="browse-wrap" tabIndex={0} role="region" aria-label={`The ${many}, ${count(shown.offset + 1)} to ${count(to)}`}>
              <table className="preview browse-table">
                <thead>
                  <tr>
                    <th scope="col" aria-sort={ariaSort("name")}>
                      <button type="button" className="browse-sort" onClick={() => sortBy("name")}>Name</button>
                    </th>
                    {shown.columns.map((c) => (
                      <th key={c.key} scope="col" aria-sort={c.blinded ? undefined : ariaSort(c.key)} title={c.key}>
                        {c.blinded
                          ? <>{c.label}<span className="browse-why">blinded until the plan is sealed</span></>
                          : <button type="button" className="browse-sort" onClick={() => sortBy(c.key)}>
                            {c.label}{c.measure ? ` (${c.measure})` : ""}</button>}
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {shown.rows.map((r) => (
                    // The name is a button for the keyboard; a click anywhere on the row selects the unit.
                    <tr key={r.id} onClick={() => props.onSelect(r.id, u?.level ?? null)}>
                      <th scope="row">
                        <button type="button" className="link" title={`Show ${r.name} on the map`}>{r.name}</button>
                        <span className="muted"> {r.id}</span>
                      </th>
                      {r.values.map((v, j) => <td key={shown.columns[j]!.key} className="num">{v === null ? "" : figure(v)}</td>)}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
          {shown.matched > 0 && (
            <div className="browse-pager">
              <span className="num">{count(Math.min(shown.offset + 1, shown.matched))}–{count(to)} of {count(shown.matched)}
                {shown.matched !== shown.total ? ` (of ${count(shown.total)})` : ""}</span>
              <button type="button" className="btn btn-small" disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - PAGE))}>Previous</button>
              <button type="button" className="btn btn-small" disabled={to >= shown.matched} onClick={() => setOffset(offset + PAGE)}>Next</button>
            </div>
          )}
        </>
      )}
    </section>
  );
}
