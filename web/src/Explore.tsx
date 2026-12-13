// Exploration (src/anora/analysis/explore.py, served by src/anora/server/explore_routes.py): one variable's
// distribution at a unit, or two against each other, before a conjecture is written. Descriptive only: no p-value
// (the server's note says why), and a planned outcome is withheld while the plan is blinded (the server refuses it;
// the lists say so before it is picked).
import { useEffect, useId, useRef, useState, type PointerEvent } from "react";
import { Download, Map as MapIcon } from "lucide-react";
import { api, type CjUnit, type ByGroup, type Inequality, type Rates, type Neighbours, type Oaxaca, type Scale, type WardClusters, type ClusterMethod, type Segregation, type Correlogram, type CorrMatrix, type Described, type Exploration, type ExplorePair, type ExploreVar, type Lisa, type LisaCluster, type LisaStat, type Variables } from "./api";
import type { KindsMap } from "./Crosswalk";
import { groupBy, TF_TEXT } from "./Conjecture";
import { classify, classText } from "./Data";
import { save as download } from "./figure";
import { capitalise, count, csvCell, withKey } from "./format";
import { rows } from "./browseApi";
import { Failure, Skeleton } from "./Panels";
import { fn, termName } from "./ResultCard";
import { useWidth } from "./ResultExtras";
import type { Col, LevelKey } from "./hash";
import "./outputs.css";

interface Pick { key: string; tf: string }

const minus = (s: string) => s.replace(/^-/, "−");

/** Round axis ticks: about n of them, steps of 1, 2 or 5 times a power of ten. */
function ticks(lo: number, hi: number, n = 5): number[] {
  const span = hi - lo || Math.abs(hi) || 1;
  const mag = 10 ** Math.floor(Math.log10(span / n));
  const step = [1, 2, 5, 10].map((m) => m * mag).find((s) => span / s <= n) ?? 10 * mag;
  const out: number[] = [];
  for (let t = Math.ceil(lo / step) * step; t <= hi + step * 1e-9; t += step) out.push(Number(t.toPrecision(12)));
  return out;
}

const tickFmt = new Intl.NumberFormat("en", { maximumFractionDigits: 3 });
const tickFmtBig = new Intl.NumberFormat("en", { notation: "compact", maximumFractionDigits: 1 });
function tick(t: number, top: number): string {
  return minus((Math.abs(top) >= 1e4 ? tickFmtBig : tickFmt).format(t));
}

/** The explore view: one variable, or two, at a unit (GET /api/explore), and the describe, correlation, correlogram, by-group and cluster panes. */
export default function ExploreView(props: {
  vars: Variables; announce: (t: string) => void;
  /** Draw the variables on the map at the unit's level (App): one as a layer, two compared. */
  onMap?: (cols: Col[], level: LevelKey) => void;
  /** Draw the clusters of local Moran's I on the map (App), as kinds. */
  onKinds?: (k: KindsMap) => void;
}) {
  const v = props.vars;
  const [unit, setUnit] = useState(() => (v.units.find((u) => u.key !== "hex") ?? v.units[0])?.key ?? "");
  const here = v.variables.filter((z) => z.units.includes(unit));
  // the groupings (provinces, districts) a unit level can be split by, with their plural names
  const groupsAt = (u: string) => Object.entries(v.groups).filter(([, us]) => us.includes(u)).map(([g]) => ({ key: g, plural: v.units.find((z) => z.key === g)?.plural ?? g }));
  const [x, setX] = useState<Pick>(() => ({ key: here[0]?.key ?? "", tf: "none" }));
  const [picked, setPicked] = useState(false);        // the reader chose x: a late blinded list does not move it
  const [y, setY] = useState<Pick>({ key: "", tf: "none" });
  /** One control for the binned scatter (the API takes several). */
  const [ctl, setCtl] = useState<Pick>({ key: "", tf: "none" });
  const [blinded, setBlinded] = useState<string[]>([]);
  const [data, setData] = useState<Exploration | null>(null);
  const [error, setError] = useState<string | null>(null);
  const asked = useRef(0);                          // the latest request: an answer to an earlier one is dropped
  const label = (k: string) => v.variables.find((z) => z.key === k)?.label ?? k;

  useEffect(() => {
    api.plan().then((p) => setBlinded(p.state.blinded)).catch(() => setBlinded([]));
  }, []);
  const firstOpen = () => here.find((z) => !blinded.includes(z.key))?.key ?? "";
  // Start on a variable the plan does not blind, once the blinded list is known.
  useEffect(() => {
    if (!picked && blinded.includes(x.key)) setX({ key: firstOpen(), tf: "none" });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [blinded]);
  // A unit without the chosen variables: the first open one that is there, and no second.
  useEffect(() => {
    if (!here.some((z) => z.key === x.key)) setX({ key: firstOpen(), tf: "none" });
    if (y.key && !here.some((z) => z.key === y.key)) setY({ key: "", tf: "none" });
    if (ctl.key && !here.some((z) => z.key === ctl.key)) setCtl({ key: "", tf: "none" });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [unit]);

  async function load() {
    if (!x.key || !here.some((z) => z.key === x.key) || blinded.includes(x.key)) return;
    const n = ++asked.current;
    setError(null);
    try {
      const d = await api.explore({ unit, x: x.key, tfx: x.tf, ...(y.key ? { y: y.key, tfy: y.tf } : {}),
        ...(y.key && ctl.key ? { c: `${ctl.key}:${ctl.tf}` } : {}) });
      if (n !== asked.current) return;
      setData(d);
      props.announce(d.y ? `${count(d.n_pairs ?? 0)} ${d.units} with both values.` : `${count(d.x.n)} ${d.units} with a value.`);
    } catch (e) {
      if (n !== asked.current) return;
      setData(null);
      setError(capitalise((e as Error).message));
    }
  }
  useEffect(() => {
    void load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [unit, x.key, x.tf, y.key, y.tf, ctl.key, ctl.tf, blinded]);

  // The map draws dataset columns as imported (no transform); a variable without a layer cannot be drawn.
  const cols = data ? [data.x, data.y].filter((s): s is ExploreVar => !!s)
    .map((s) => ({ key: v.variables.find((z) => z.key === s.key)?.layer ?? "", column: s.key })) : [];
  const u = v.units.find((z) => z.key === data?.unit);
  // the populations an untransformed count drawn alone can be a rate per (the local statistics' EB, smoothed rates)
  const pops = data && !data.y && data.x.tf === "none" && v.variables.find((z) => z.key === data.x.key)?.count
    ? here.filter((z) => v.expo.includes(z.key) && z.key !== data.x.key && !blinded.includes(z.key)).map((z) => ({ key: z.key, label: z.label }))
    : [];
  const mapIt = props.onMap && u && cols.length && cols.every((c) => c.key)
    ? () => {
      props.onMap!(cols, u.key === "hex" ? "hexagons" : (u.level ?? "hexagons"));
      props.announce(cols.length === 2 ? "The two variables compared on the map, untransformed." : "The variable drawn on the map, untransformed.");
    }
    : undefined;

  const options = (...skip: string[]) => groupBy(here.filter((z) => !skip.includes(z.key))).map(([g, xs]) => (
    <optgroup key={g} label={g}>
      {xs.map((z) => (
        <option key={z.key} value={z.key} disabled={blinded.includes(z.key)}>
          {withKey(z.label, z.key)}{blinded.includes(z.key) ? " (blinded until the plan is sealed)" : ""}
        </option>
      ))}
    </optgroup>
  ));
  const tfSelect = (p: Pick, set: (p: Pick) => void, id: string) => (
    <select id={id} className="cj-tf" value={p.tf} disabled={!p.key} aria-label={`Transform of ${label(p.key)}`}
      onChange={(e) => set({ ...p, tf: e.target.value })}>
      {v.transforms.map((t) => <option key={t} value={t}>{TF_TEXT[t] ?? t}</option>)}
    </select>
  );

  return (
    <section className="ex cj-form" aria-labelledby="ex-title">
      <h3 id="ex-title" className="visually-hidden">Explore the data</h3>
      <p className="note">Look at a variable, or two against each other, before writing a conjecture. Nothing here is
        logged or tested.{blinded.length > 0 && ` The plan blinds ${blinded.map(label).join(", ")} until it is sealed.`}</p>
      <div className="ex-picks">
        <div className="field">
          <label htmlFor="ex-unit">Unit</label>
          <select id="ex-unit" value={unit} onChange={(e) => setUnit(e.target.value)}>
            {v.units.map((u) => <option key={u.key} value={u.key}>{capitalise(u.plural)} ({count(u.n)})</option>)}
          </select>
        </div>
        <div className="field">
          <label htmlFor="ex-x">{y.key ? "Across (x)" : "Variable"}</label>
          <div className="ex-pick">
            <select id="ex-x" value={x.key} onChange={(e) => { setPicked(true); setX({ key: e.target.value, tf: x.tf }); }}>{options(y.key)}</select>
            {tfSelect(x, setX, "ex-tfx")}
          </div>
        </div>
        <div className="field">
          <label htmlFor="ex-y">Against (y)</label>
          <div className="ex-pick">
            <select id="ex-y" value={y.key} onChange={(e) => setY({ key: e.target.value, tf: y.tf })}>
              <option value="">nothing: its distribution</option>
              {options(x.key)}
            </select>
            {tfSelect(y, setY, "ex-tfy")}
          </div>
        </div>
        {y.key && (
          <div className="field">
            <label htmlFor="ex-c">Bins adjusted for</label>
            <div className="ex-pick">
              <select id="ex-c" value={ctl.key} onChange={(e) => setCtl({ key: e.target.value, tf: ctl.tf })}>
                <option value="">nothing</option>
                {options(x.key, y.key)}
              </select>
              {tfSelect(ctl, setCtl, "ex-tfc")}
            </div>
          </div>
        )}
      </div>
      {error ? <Failure text={error} onRetry={() => void load()} />
        : !data ? <Skeleton rows={4} />
          : <>
            <Result d={data} onMap={mapIt} />
            {u && <Clusters unit={u} x={{ key: data.x.key, tf: data.x.tf }} y={data.y ? { key: data.y.key, tf: data.y.tf } : undefined}
              rates={pops} onKinds={props.onKinds} announce={props.announce} />}
            {u && pops.length > 0 && <RatesPart unit={u} x={data.x.key} pers={pops} onKinds={props.onKinds} announce={props.announce} />}
            {!data.y && u && <CorrelogramPart unit={u.key} x={{ key: data.x.key, tf: data.x.tf }} />}
            {!data.y && u && <ByGroupPart unit={u.key} x={{ key: data.x.key, tf: data.x.tf }}
              groups={groupsAt(u.key)} />}
            {/* raw values only: RankPart ranks the column as imported, and n counts the transformed one */}
            {!data.y && u && data.x.tf === "none" && <RankPart unit={u.key} units={data.units} x={data.x.key} label={data.x.label} n={data.x.n}
              layer={v.variables.find((z) => z.key === data.x.key)?.layer ?? null} />}
            {!data.y && u && (data.x.min ?? -1) >= 0 && <InequalityPart unit={u.key} x={{ key: data.x.key, tf: data.x.tf }}
              weights={here.filter((z) => v.expo.includes(z.key) && z.key !== data.x.key && !blinded.includes(z.key)).map((z) => ({ key: z.key, label: z.label }))}
              groups={groupsAt(u.key)} />}
          </>}
      <Correlations unit={unit} vars={here.filter((z) => !blinded.includes(z.key))} u={v.units.find((z) => z.key === unit)}
        onKinds={props.onKinds} announce={props.announce} />
      <Describe unit={unit} vars={here.filter((z) => !blinded.includes(z.key))} blinded={here.filter((z) => blinded.includes(z.key)).length} />
      <OaxacaPart unit={unit} vars={here.filter((z) => !blinded.includes(z.key))} />
      <SegregationPart unit={unit} counts={here.filter((z) => z.count && !blinded.includes(z.key)).map((z) => ({ key: z.key, label: z.label }))}
        expo={v.expo} groups={groupsAt(unit)} />
    </section>
  );
}

const DESC_COLS = [["n", "n"], ["missing", "Missing"], ["mean", "Mean"], ["sd", "SD"], ["min", "Min"], ["q25", "25%"],
  ["median", "Median"], ["q75", "75%"], ["max", "Max"], ["skewness", "Skewness"], ["kurtosis", "Kurtosis"]] as const;

/** The gap in one variable between the units where a 0/1 variable is 1 and where it is 0, split by Oaxaca-Blinder
 * (GET /api/explore/oaxaca), on request. */
function OaxacaPart(props: { unit: string; vars: { key: string; label: string }[] }) {
  const [y, setY] = useState("");
  const [by, setBy] = useState("");
  const [xs, setXs] = useState<string[]>([]);
  const [d, setD] = useState<Oaxaca | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const has = (k: string) => props.vars.some((z) => z.key === k);
  const ky = has(y) ? y : "", kb = has(by) && by !== ky ? by : "";
  const kx = xs.filter((k) => has(k) && k !== ky && k !== kb);
  const want = `${props.unit}|${ky}|${kb}|${kx.join(",")}`;
  const shown = useRef(want);
  shown.current = want;
  useEffect(() => { setD(null); setError(null); setBusy(false); }, [want]);
  if (props.vars.length < 3) return null;
  const run = () => {
    const at = want;
    setBusy(true);
    setError(null);
    api.oaxaca({ unit: props.unit, y: ky, by: kb, x: kx })
      .then((r) => { if (at === shown.current) setD(r); })
      .catch((e) => { if (at === shown.current) setError(capitalise((e as Error).message)); })
      .finally(() => { if (at === shown.current) setBusy(false); });
  };
  const f = (v: number) => fn(v, 3);
  // No share of a gap that is rounding noise (it would print as -1e18 %)
  const share = (v: number) => (d && Math.abs(d.gap) > 1e-9 * (Math.abs(d.mean_a) + Math.abs(d.mean_b)) ? ` (${fn(100 * v / d.gap, 0)}%)` : "");
  return (
    <section className="ex-corr" aria-labelledby="ex-oax-title">
      <h4 id="ex-oax-title">A gap between two sets of units, split</h4>
      <div className="ex-actions">
        <label htmlFor="ex-oax-y">Gap in</label>
        <select id="ex-oax-y" value={ky} onChange={(e) => setY(e.target.value)}>
          <option value="">choose a variable</option>
          {props.vars.map((z) => <option key={z.key} value={z.key}>{z.label}</option>)}</select>
        <label htmlFor="ex-oax-by">between the units where</label>
        <select id="ex-oax-by" value={kb} onChange={(e) => setBy(e.target.value)}>
          <option value="">choose a 0/1 variable</option>
          {props.vars.filter((z) => z.key !== ky).map((z) => <option key={z.key} value={z.key}>{z.label}</option>)}</select>
        <span>is 1 and 0</span>
      </div>
      <fieldset className="ex-corr-pick">
        <legend className="note">Split by the levels of</legend>
        {props.vars.filter((z) => z.key !== ky && z.key !== kb).map((z) => (
          <label key={z.key} className="choice"><input type="checkbox" checked={kx.includes(z.key)}
            onChange={(e) => setXs((k) => (e.target.checked ? [...k, z.key] : k.filter((v) => v !== z.key)))} /> {z.label}</label>
        ))}
      </fieldset>
      <div className="ex-actions">
        <button type="button" className="btn btn-small" disabled={busy || !ky || !kb || kx.length < 1 || kx.length > 10} onClick={run}>
          {busy ? "Splitting…" : "Split the gap"}</button>
      </div>
      {error && <Failure text={error} onRetry={run} />}
      {d && <div className="cj-table-wrap">
        <table className="cj-table">
          <caption className="note">{d.y.label}: {f(d.mean_a)} over the {count(d.n_a)} {d.units} where {d.by.label} is 1 and {f(d.mean_b)} over
            the {count(d.n_b)} where it is 0, a gap of {f(d.gap)}{d.missing ? ` (${count(d.missing)} lacking a value left out)` : ""}. Split as Oaxaca and
            Blinder (Jann 2008; as Stata’s oaxaca with swap, pooled and swap, threefold, which put the 0s first by default): the part from the two sets’ different levels of the variables, and the part from their different
            coefficients, which also holds whatever the variables leave out. Twofold: one OLS on both sets with the 0/1 variable gives the
            reference coefficients (pooled). Threefold: those of the units at 0. A split, not a reason for the gap; no p-values.</caption>
          <thead><tr><th scope="col">Part</th><th scope="col">Twofold (pooled)</th><th scope="col">Threefold (the 0s’ coefficients)</th></tr></thead>
          <tbody>
            <tr><th scope="row">From different levels</th><td className="num">{f(d.twofold.levels)}{share(d.twofold.levels)}</td>
              <td className="num">{f(d.threefold.levels)}{share(d.threefold.levels)}</td></tr>
            {d.x.map((x, i) => (
              <tr key={x.key}><th scope="row" className="ex-sub">of which {x.label}</th><td className="num">{f(d.twofold.by[i]!)}</td>
                <td className="num">{f(d.threefold.by[i]!)}</td></tr>
            ))}
            <tr><th scope="row">From different coefficients</th><td className="num">{f(d.twofold.coefficients)}{share(d.twofold.coefficients)}</td>
              <td className="num">{f(d.threefold.coefficients)}{share(d.threefold.coefficients)}</td></tr>
            <tr><th scope="row">Both at once (interaction)</th><td className="num">—</td>
              <td className="num">{f(d.threefold.interaction)}{share(d.threefold.interaction)}</td></tr>
            <tr><th scope="row">Gap</th><td className="num">{f(d.gap)}</td><td className="num">{f(d.gap)}</td></tr>
          </tbody>
        </table>
      </div>}
    </section>
  );
}

/** How unevenly two counts (two separate groups' populations) are spread over the units (GET /api/explore/segregation):
 * dissimilarity, isolation, exposure and Theil's H, and each within each province or district. expo: the population
 * variables, which hold any group of people, so pairing one with a group is warned against. */
function SegregationPart(props: { unit: string; counts: { key: string; label: string }[]; expo: string[]; groups: { key: string; plural: string }[] }) {
  const [a, setA] = useState("");
  const [b, setB] = useState("");
  const [group, setGroup] = useState("");
  const [d, setD] = useState<Segregation | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const ka = props.counts.some((z) => z.key === a) ? a : props.counts[0]?.key ?? "";
  // b defaults to a count that is not a population (a population holds the group, the trap the note names)
  const others = props.counts.filter((z) => z.key !== ka);
  const kb = others.some((z) => z.key === b) ? b : (others.find((z) => !props.expo.includes(z.key)) ?? others[0])?.key ?? "";
  const g = props.groups.some((z) => z.key === group) ? group : "";
  const want = `${props.unit}|${ka}|${kb}|${g}`;
  const shown = useRef(want);
  shown.current = want;
  useEffect(() => { setD(null); setError(null); setBusy(false); }, [want]);
  if (props.counts.length < 2) return null;
  const run = () => {
    const at = want;
    setBusy(true);
    setError(null);
    api.segregation({ unit: props.unit, a: ka, b: kb, ...(g ? { group: g } : {}) })
      .then((r) => { if (at === shown.current) setD(r); })
      .catch((e) => { if (at === shown.current) setError(capitalise((e as Error).message)); })
      .finally(() => { if (at === shown.current) setBusy(false); });
  };
  const f = (v: number) => fn(v, 3);
  const pct = (v: number) => `${fn(100 * v, 1)}%`;
  const mixed = props.expo.includes(ka) !== props.expo.includes(kb);   // one a population, the other not
  return (
    <section className="ex-corr" aria-labelledby="ex-seg-title">
      <h4 id="ex-seg-title">How unevenly two counts are spread</h4>
      <p className="note">The two counts must be separate groups of the same kind, such as two religions’ populations or girls’ and boys’ enrolment:
        each unit’s total is taken as their sum, so a group paired with a population that already holds it gives wrong numbers.</p>
      <div className="ex-actions">
        <label className="visually-hidden" htmlFor="ex-seg-a">First count</label>
        <select id="ex-seg-a" value={ka} onChange={(e) => setA(e.target.value)}>
          {props.counts.map((z) => <option key={z.key} value={z.key}>{z.label}</option>)}</select>
        <label className="visually-hidden" htmlFor="ex-seg-b">Second count</label>
        <select id="ex-seg-b" value={kb} onChange={(e) => setB(e.target.value)}>
          {others.map((z) => <option key={z.key} value={z.key}>{z.label}</option>)}</select>
        {props.groups.length > 0 && <>
          <label className="visually-hidden" htmlFor="ex-seg-g">Within</label>
          <select id="ex-seg-g" value={g} onChange={(e) => setGroup(e.target.value)}>
            <option value="">Over all the units</option>
            {props.groups.map((z) => <option key={z.key} value={z.key}>And within each of the {z.plural}</option>)}</select></>}
        <button type="button" className="btn btn-small" disabled={busy} onClick={run}>{busy ? "Measuring…" : "Measure"}</button>
      </div>
      {mixed && <p className="note" role="status">One of these is a population: if it holds the other group, pair that group with the rest of the population instead.</p>}
      {error && <Failure text={error} onRetry={run} />}
      {d && <>
        <p className="note">Over {count(d.n)} {d.units}{d.missing ? ` (${count(d.missing)} lacking a count left out` : ""}{d.missing && d.empty ? "; " : d.empty ? " (" : ""}{d.empty ? `${count(d.empty)} where both are 0 left out` : ""}{d.missing || d.empty ? ")" : ""}:
          the dissimilarity index D is {f(d.d)}, the share of either {d.a_label.toLowerCase()} or {d.b_label.toLowerCase()} that would have to sit in other units
          for each unit to hold the two in the overall ratio (0 even, 1 apart; as Stata’s seg and dissim). The average one of {d.a_label.toLowerCase()} is in a unit
          that is {pct(d.isolation_a)} {d.a_label.toLowerCase()} (isolation; {pct(d.total_a / (d.total_a + d.total_b))} if evenly spread) and {pct(d.exposure_ab)} {d.b_label.toLowerCase()} (exposure);
          the average one of {d.b_label.toLowerCase()}, {pct(d.isolation_b)} and {pct(d.exposure_ba)}. Theil’s H is {f(d.h)}: how much less mixed the units are than
          the whole, as a share (0 each unit mixed as the whole, 1 each holding only one of the two). Each index depends on the units drawn: smaller units find more unevenness.</p>
        {d.groups && <div className="cj-table-wrap">
          <table className="cj-table">
            <caption className="note">Within each of the {d.groups.plural}, over its {d.units}
              {d.groups.without ? `; ${count(d.groups.without)} where one of the two is 0 throughout left out` : ""}{d.groups.no_group ? `; ${count(d.groups.no_group)} ${d.units} outside any` : ""}.</caption>
            <thead><tr><th scope="col">{capitalise(d.groups.name)}</th>{["Units", "D", `Isolation of ${d.a_label.toLowerCase()}`, "Theil’s H"].map((t) => <th key={t} scope="col">{t}</th>)}</tr></thead>
            <tbody>{d.groups.rows.map((r) => (
              <tr key={r.id}><th scope="row">{r.name}</th><td className="num">{count(r.units)}</td><td className="num">{f(r.d)}</td>
                <td className="num">{pct(r.isolation_a)}</td><td className="num">{f(r.h)}</td></tr>))}</tbody>
          </table>
        </div>}
      </>}
    </section>
  );
}

/** Every variable at the unit summarised in one table (Stata's summarize), on request, with a CSV. */
function Describe(props: { unit: string; vars: { key: string; label: string }[]; blinded: number }) {
  const [d, setD] = useState<Described | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const at = useRef(props.unit);                    // the unit on screen: a late answer for another is dropped
  at.current = props.unit;
  useEffect(() => { setD(null); setError(null); setBusy(false); }, [props.unit]);
  const run = () => {
    const unit = props.unit;
    setBusy(true);
    setError(null);
    api.describe(unit, props.vars.slice(0, 500).map((v) => v.key))          // the server's limit
      .then((r) => { if (unit === at.current) setD(r); })
      .catch((e) => { if (unit === at.current) setError(capitalise((e as Error).message)); })
      .finally(() => { if (unit === at.current) setBusy(false); });
  };
  const save = (r: Described) => csvFile(`summary-${r.unit}.csv`, [["key", "label", ...DESC_COLS.map(([k]) => k)].join(","),
    ...r.rows.map((x) => [csvCell(x.key), csvCell(x.label), ...DESC_COLS.map(([k]) => (x[k] ?? "") + "")].join(","))]);
  if (!props.vars.length) return null;
  const shown = d && d.unit === props.unit ? d : null;
  return (
    <section className="ex-corr" aria-labelledby="ex-desc-title">
      <h4 id="ex-desc-title">Every variable</h4>
      <div className="ex-actions">
        <button type="button" className="btn btn-small" disabled={busy} onClick={run}>{busy ? "Summarising…" : `Summarise ${count(props.vars.length)} variables`}</button>
        {shown && <button type="button" className="btn btn-small" onClick={() => save(shown)}><Download size={14} aria-hidden="true" /> CSV</button>}
      </div>
      {error && <Failure text={error} onRetry={run} />}
      {shown && (
        <div className="cj-table-wrap">
          <table className="cj-table">
            <caption className="note">Untransformed, over the {shown.units}{props.blinded ? `; ${count(props.blinded)} blinded by the plan not shown` : ""}{props.vars.length > 500 ? `; the first 500 of ${count(props.vars.length)}` : ""}. Skewness and kurtosis as Stata’s summarize, detail reports them (0 and 3 for a normal variable; a long right tail, skewness well above 0, is the usual case for a log). {shown.note}</caption>
            <thead><tr><th scope="col">Variable</th>{DESC_COLS.map(([k, t]) => <th key={k} scope="col">{t}</th>)}</tr></thead>
            <tbody>{shown.rows.map((x) => (
              <tr key={x.key}><th scope="row">{x.label}</th>{DESC_COLS.map(([k]) => (
                <td key={k} className="num">{k === "n" || k === "missing" ? count(x[k]) : x[k] == null ? "—" : fn(x[k] as number, 3)}</td>
              ))}</tr>
            ))}</tbody>
          </table>
        </div>
      )}
      {shown && shown.patterns.length > 0 && (
        <div className="cj-table-wrap">
          <table className="cj-table">
            <caption className="note">How the gaps fall together (as Stata’s misstable patterns): {count(shown.complete)} {shown.units} have every
              variable; the commonest sets missing together{shown.rest ? `, and ${count(shown.rest)} more units in rarer sets` : ""}.</caption>
            <thead><tr><th scope="col">Missing together</th><th scope="col">Units</th></tr></thead>
            <tbody>{shown.patterns.map((p) => (
              <tr key={p.missing.join(",")}><th scope="row">{p.missing.map((k) => shown.rows.find((r) => r.key === k)?.label ?? k).join(", ")}</th>
                <td className="num">{count(p.n)}</td></tr>
            ))}</tbody>
          </table>
        </div>
      )}
    </section>
  );
}

/** Moran's I by distance band (GET /api/explore/correlogram), on request: how far the spatial dependence reaches,
 * for choosing the Conley cutoffs. */
function CorrelogramPart(props: { unit: string; x: Pick }) {
  const [d, setD] = useState<Correlogram | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const want = `${props.unit}|${props.x.key}|${props.x.tf}`;
  const shown = useRef(want);
  shown.current = want;
  useEffect(() => { setD(null); setError(null); setBusy(false); }, [want]);
  const run = () => {
    const at = want;
    setBusy(true);
    setError(null);
    api.correlogram({ unit: props.unit, x: props.x.key, tf: props.x.tf })
      .then((r) => { if (at === shown.current) setD(r); })
      .catch((e) => { if (at === shown.current) setError(capitalise((e as Error).message)); })
      .finally(() => { if (at === shown.current) setBusy(false); });
  };
  return (
    <section className="ex-corr" aria-labelledby="ex-cg-title">
      <h4 id="ex-cg-title">Moran’s I by distance</h4>
      <div className="ex-actions"><button type="button" className="btn btn-small" disabled={busy} onClick={run}>
        {busy ? "Computing…" : "Compute up to each Conley cutoff"}</button></div>
      {error && <Failure text={error} onRetry={run} />}
      {d && (
        <div className="cj-table-wrap">
          <table className="cj-table">
            <caption className="note">{count(d.n)} {d.units}, {count(d.perms)} permutations. {d.note}{d.variance != null
              ? ` The semivariance, half the mean squared difference between the pairs (as gstat’s variogram), rises towards the variance, ${fn(d.variance, 3)}, where the dependence runs out.` : ""}</caption>
            <thead><tr><th scope="col">Distance (km)</th><th scope="col">Pairs</th><th scope="col">Moran’s I</th><th scope="col">Pseudo p</th><th scope="col">Semivariance</th></tr></thead>
            <tbody>{d.rows.map((b) => (
              <tr key={b.hi}><th scope="row">{b.lo.toLocaleString()}–{b.hi.toLocaleString()}</th><td className="num">{count(b.pairs)}</td>
                <td className="num">{b.I == null ? "—" : minus(fn(b.I, 3))}</td><td className="num">{b.p == null ? "—" : fn(b.p, 3)}</td>
                <td className="num">{b.gamma == null ? "—" : fn(b.gamma, 3)}</td></tr>
            ))}</tbody>
          </table>
        </div>
      )}
    </section>
  );
}

/** One variable within each province or district (GET /api/explore/bygroup): box plots with the mean, and a table. */
function ByGroupPart(props: { unit: string; x: Pick; groups: { key: string; plural: string }[] }) {
  const [group, setGroup] = useState(props.groups[0]?.key ?? "");
  const [d, setD] = useState<ByGroup | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const g = props.groups.some((z) => z.key === group) ? group : props.groups[0]?.key ?? "";
  const want = `${props.unit}|${props.x.key}|${props.x.tf}|${g}`;
  const shown = useRef(want);
  shown.current = want;
  useEffect(() => { setD(null); setError(null); setBusy(false); }, [want]);
  if (!props.groups.length) return null;
  const run = () => {
    const at = want;
    setBusy(true);
    setError(null);
    api.byGroup({ unit: props.unit, x: props.x.key, tf: props.x.tf, group: g })
      .then((r) => { if (at === shown.current) setD(r); })
      .catch((e) => { if (at === shown.current) setError(capitalise((e as Error).message)); })
      .finally(() => { if (at === shown.current) setBusy(false); });
  };
  return (
    <section className="ex-corr" aria-labelledby="ex-bg-title">
      <h4 id="ex-bg-title">Within each group</h4>
      <div className="ex-actions">
        {props.groups.length > 1 && <>
          <label className="visually-hidden" htmlFor="ex-bg-g">Group by</label>
          <select id="ex-bg-g" value={g} onChange={(e) => setGroup(e.target.value)}>
            {props.groups.map((z) => <option key={z.key} value={z.key}>{capitalise(z.plural)}</option>)}
          </select></>}
        <button type="button" className="btn btn-small" disabled={busy} onClick={run}>
          {busy ? "Summarising…" : `Summarise by ${props.groups.find((z) => z.key === g)?.plural ?? g}`}</button>
      </div>
      {error && <Failure text={error} onRetry={run} />}
      {d && <>
        <BoxPlots d={d} />
        <div className="cj-table-wrap">
          <table className="cj-table">
            <caption className="note">{termName(d.label, d.tf)} over the {d.units} in each of {count(d.rows.length)} {d.plural}
              {d.no_group ? `; ${count(d.no_group)} outside any` : ""}. Standard deviation with n − 1.</caption>
            <thead><tr><th scope="col">{capitalise(d.name)}</th>{(["n", "Mean", "SD", "Min", "25%", "Median", "75%", "Max"]).map((t) => <th key={t} scope="col">{t}</th>)}</tr></thead>
            <tbody>{d.rows.map((r) => (
              <tr key={r.id}><th scope="row">{r.name}</th><td className="num">{count(r.n)}</td>
                {[r.mean, r.sd, r.min, r.q25, r.median, r.q75, r.max].map((v, i) => <td key={i} className="num">{v == null ? "—" : minus(fn(v, 3))}</td>)}</tr>
            ))}</tbody>
          </table>
        </div>
        <button type="button" className="btn btn-small" onClick={() => csvFile(`bygroup-${d.key}-${d.group}-${d.unit}.csv`,
          [[d.name, "n", "mean", "sd", "min", "q25", "median", "q75", "max"].map(csvCell).join(","),
            ...d.rows.map((r) => [r.name, r.n, r.mean, r.sd ?? "", r.min, r.q25, r.median, r.q75, r.max].map((c) => csvCell(String(c))).join(","))])}>
          <Download size={14} aria-hidden="true" /> The table (CSV)</button>
      </>}
    </section>
  );
}

interface Ranked { name: string; value: number }

/** The highest and lowest units on one variable as imported (GET /api/explore/rows, sorted each way): bars from 0. */
function RankPart(props: { unit: string; units: string; x: string; label: string; layer: string | null; n: number }) {
  const [top, setTop] = useState(10);
  const [d, setD] = useState<{ hi: Ranked[]; lo: Ranked[] } | null>(null);
  const [error, setError] = useState<string | null>(null);
  const want = `${props.unit}|${props.x}|${top}`;
  const shown = useRef(want);
  shown.current = want;
  useEffect(() => { setD(null); setError(null); }, [want]);
  // Every unit in one list when the two ends would meet.
  const all = props.n <= 2 * top;
  const run = () => {
    const at = want;
    setError(null);
    const page = (desc: boolean) => rows({ unit: props.unit, dataset: props.layer, sort: props.x, desc, limit: all ? props.n : top })
      .then((p) => {
        const j = p.columns.findIndex((c) => c.key === props.x);
        return p.rows.flatMap((r) => (r.values[j] == null ? [] : [{ name: r.name, value: r.values[j]! }]));
      });
    Promise.all([page(true), all ? Promise.resolve([]) : page(false).then((r) => r.reverse())])
      .then(([hi, lo]) => { if (at === shown.current) setD({ hi, lo }); })
      .catch((e) => { if (at === shown.current) setError(capitalise((e as Error).message)); });
  };
  if (props.n < 2) return null;
  return (
    <section className="ex-corr" aria-labelledby="ex-rank-title">
      <h4 id="ex-rank-title">Highest and lowest</h4>
      <div className="ex-actions">
        <label className="visually-hidden" htmlFor="ex-rank-n">How many at each end</label>
        <select id="ex-rank-n" value={top} onChange={(e) => setTop(Number(e.target.value))}>
          {[5, 10, 15, 20].map((k) => <option key={k} value={k}>{k} at each end</option>)}
        </select>
        <button type="button" className="btn btn-small" onClick={run}>Rank the {props.units}</button>
      </div>
      {error && <Failure text={error} onRetry={run} />}
      {d && <>
        <RankBars hi={d.hi} lo={d.lo} label={props.label} units={props.units} n={props.n} />
        <button type="button" className="btn btn-small" onClick={() => csvFile(`rank-${props.x}-${props.unit}.csv`,
          [["end", "name", props.label].map(csvCell).join(","),
            ...[...d.hi.map((b) => ["highest", b] as const), ...d.lo.map((b) => ["lowest", b] as const)]
              .map(([end, b]) => [end, b.name, String(b.value)].map(csvCell).join(","))])}>
          <Download size={14} aria-hidden="true" /> The ranking (CSV)</button>
      </>}
    </section>
  );
}

/** Horizontal bars, the highest first, then (after a gap) the lowest; 0 is the baseline, a value labels each bar's end. */
function RankBars(props: { hi: Ranked[]; lo: Ranked[]; label: string; units: string; n: number }) {
  const sid = useId();
  const box = useRef<HTMLDivElement>(null);
  const W = useWidth(box);
  const row = 20, left = 150, gap = props.lo.length ? 26 : 0, right = 64;
  const bars = [...props.hi, ...props.lo];
  const H = T + 16 + bars.length * row + gap + B;
  const lo = Math.min(0, ...bars.map((b) => b.value)), hi = Math.max(0, ...bars.map((b) => b.value));
  const sx = (v: number) => left + ((v - lo) / (hi - lo || 1)) * (W - left - right);
  const yOf = (i: number) => T + 16 + i * row + (i >= props.hi.length ? gap : 0);
  const head = (y: number, t: string) => <text className="plot-tick ex-rank-head" x={0} y={y}>{t}</text>;
  return (
    <div className="ex-plot" ref={box}>
      {W > 0 && (
        <svg width={W} height={H} role="img" aria-labelledby={`${sid}t ${sid}d`}>
          <title id={`${sid}t`}>{`${props.label}: the highest and lowest ${props.units}`}</title>
          <desc id={`${sid}d`}>{bars.map((b) => `${b.name} ${fn(b.value, 3)}`).join("; ")}</desc>
          {head(T + 8, props.lo.length ? `Highest ${props.hi.length}` : `All ${props.hi.length}, highest first`)}
          {props.lo.length > 0 && head(yOf(props.hi.length) - 8, `Lowest ${props.lo.length}`)}
          <g className="ex-axis">
            {ticks(lo, hi, 4).map((t) => <text key={t} x={sx(t)} y={H - B + 14} textAnchor="middle">{tick(t, Math.max(Math.abs(lo), Math.abs(hi)))}</text>)}
            <text className="ex-axis-name" x={left + (W - left - right) / 2} y={H - 4} textAnchor="middle">{props.label}</text>
          </g>
          {bars.map((b, i) => {
            const y = yOf(i), x0 = sx(Math.min(0, b.value)), w = Math.max(1, Math.abs(sx(b.value) - sx(0)));
            return (
              <g key={i}>
                <text className="plot-tick" x={left - 8} y={y + row / 2 + 4} textAnchor="end">{b.name.length > 22 ? `${b.name.slice(0, 21)}…` : b.name}</text>
                <rect className="ex-bar" x={x0} y={y + 3} width={w} height={row - 6} rx={2} />
                <text className="plot-tick" x={sx(Math.max(0, b.value)) + 4} y={y + row / 2 + 4}>{minus(fn(b.value, 3))}</text>
              </g>
            );
          })}
          <line className="ex-base" x1={sx(0)} x2={sx(0)} y1={T + 16} y2={H - B} />
        </svg>
      )}
      <p className="note">The variable as imported (no transform), of the {count(props.n)} {props.units} with a value; ties keep the table’s order.</p>
    </div>
  );
}

/** The smoothed rates' columns: [key, heading, what it is, its name in a sentence] in the table's order. */
const RATE_COLS = [["raw", "Raw rate", "events over population", "raw rate"],
  ["eb", "EB", "Empirical Bayes rate, towards the overall rate", "EB rate"],
  ["local", "Local EB", "Empirical Bayes rate, towards the unit and its neighbours", "local EB rate"],
  ["spatial", "Spatial rate", "unit and its neighbours pooled", "spatial rate"]] as const;

/** A count's rate per a population, raw and smoothed (GET /api/explore/rates), on request: the units with the highest
 * raw rates and where smoothing puts them, every unit as CSV, and any of the rates on the map in quantile classes. */
function RatesPart(props: { unit: CjUnit; x: string; pers: { key: string; label: string }[]; onKinds?: (k: KindsMap) => void;
  announce: (t: string) => void }) {
  const [per, setPer] = useState("");
  const [d, setD] = useState<Rates | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const pp = props.pers.some((z) => z.key === per) ? per : props.pers[0]?.key ?? "";
  const want = `${props.unit.key}|${props.x}|${pp}`;
  const shown = useRef(want);
  shown.current = want;
  useEffect(() => { setD(null); setError(null); setBusy(false); }, [want]);
  if (!pp) return null;
  const run = () => {
    const at = want;
    setBusy(true);
    setError(null);
    api.rates({ unit: props.unit.key, x: props.x, per: pp })
      .then((r) => { if (at === shown.current) setD(r); })
      .catch((e) => { if (at === shown.current) setError(capitalise((e as Error).message)); })
      .finally(() => { if (at === shown.current) setBusy(false); });
  };
  // shown per a power of 10, so the median positive rate reads as 1 or more (0.0004 is 4 per 10,000)
  const pos = d ? d.rows.map((r) => r.raw).filter((v) => v > 0).sort((a, b) => a - b) : [];
  const scale = pos.length ? 10 ** Math.max(0, Math.ceil(-Math.log10(pos[Math.floor(pos.length / 2)]!))) : 1;
  const per1 = `per ${count(scale)} ${d?.per.label.toLowerCase() ?? ""}`;
  const top = d ? [...d.rows].sort((a, b) => b.raw - a.raw).slice(0, 10) : [];
  const level = props.unit.level;
  const map = (c: (typeof RATE_COLS)[number]) => {
    if (!d || level === null || !props.onKinds) return;
    const cl = classify(Object.fromEntries(d.rows.map((r) => [r.id, r[c[0]] * scale])), "quantile");
    props.onKinds({ key: `rates:${d.key}:${d.per.key}:${c[0]}`, level, levelName: props.unit.name,
      choropleth: { level, steps: cl.steps, units: cl.units, noData: cl.noData },
      legend: { title: `${d.label}, ${c[3]} ${per1}`, kind: `Quantile classes of the ${c[2]}`,
        rows: cl.breaks.map((_, k) => ({ text: classText(cl, k), step: cl.steps[k]! })),
        noData: "No count or no population", source: "Rates as R’s spdep smooths them; how they compare, not why." },
      rest: true });
    props.announce(`The ${c[3]} is drawn on the map.`);
  };
  const head = ["id", "name", "events", "population", "raw", "expected", "excess", "eb", "local", "spatial"] as const;   // rates per 1
  const save = () => d && csvFile(`rates-${d.key}-${d.per.key}-${d.unit}.csv`,
    [head.join(","), ...d.rows.map((r) => head.map((h) => csvCell(String(r[h]))).join(","))]);
  return (
    <section className="ex-corr" aria-labelledby="ex-rt-title">
      <h4 id="ex-rt-title">The rate per population, smoothed</h4>
      <div className="ex-actions">
        <label className="visually-hidden" htmlFor="ex-rt-per">Per</label>
        <select id="ex-rt-per" value={pp} onChange={(e) => setPer(e.target.value)}>
          {props.pers.map((z) => <option key={z.key} value={z.key}>Per {z.label.toLowerCase()}</option>)}
        </select>
        <button type="button" className="btn btn-small" disabled={busy} onClick={run}>{busy ? "Smoothing…" : "Smooth the rate"}</button>
      </div>
      {error && <Failure text={error} onRetry={run} />}
      {d && <div className="cj-table-wrap">
        <table className="cj-table">
          <caption className="note">{d.label} {per1} over {count(d.n)} {d.units}{d.missing ? ` (${count(d.missing)} without both, or without a population, left out)` : ""}:
            {" "}{fn(d.b * scale, 3)} overall. A rate over a small population swings on a handful of events, so the highest raw rates are often
            {" "}the smallest {d.units}. Empirical Bayes (EB) pulls each rate towards the overall one, and local EB towards its neighbourhood
            {" "}({d.w}), the more so the smaller the population it rests on; the spatial rate pools each unit with its neighbours. Excess is the
            {" "}events over the number the overall rate expects. As R’s spdep (EBest, EBlocal as GeoDa, probmap) and GeoDa’s rate maps.
            {" "}The ten highest raw rates:</caption>
          <thead><tr><th scope="col">{capitalise(props.unit.name)}</th><th scope="col">Events</th><th scope="col">{d.per.label}</th>
            {RATE_COLS.map((c) => <th key={c[0]} scope="col">{c[1]}</th>)}<th scope="col">Excess</th></tr></thead>
          <tbody>{top.map((r) => (
            <tr key={r.id}><th scope="row">{r.name}</th>{[r.events, r.population].map((v, i) => <td key={i} className="num">{Number.isInteger(v) ? count(v) : fn(v, 2)}</td>)}
              {RATE_COLS.map((c) => <td key={c[0]} className="num">{fn(r[c[0]] * scale, 3)}</td>)}<td className="num">{fn(r.excess, 2)}</td></tr>
          ))}</tbody>
        </table>
        <div className="ex-actions">
          {level !== null && props.onKinds ? RATE_COLS.map((c) => (
            <button key={c[0]} type="button" className="btn btn-small" onClick={() => map(c)}><MapIcon size={14} aria-hidden="true" /> Map the {c[3]}</button>))
            : <p className="note">The map draws rates at a boundary level, not on hexagons.</p>}
          <button type="button" className="btn btn-small" onClick={save}><Download size={14} aria-hidden="true" /> Every {props.unit.name.toLowerCase()}’s rates (CSV)</button>
        </div>
      </div>}
    </section>
  );
}

/** How unequal one variable (0 or above) is across the units (GET /api/explore/inequality): Gini, Theil T and L
 * and CV, each unit optionally weighted by a population, and the Theil indices split within and between groups. */
function InequalityPart(props: { unit: string; x: Pick; weights: { key: string; label: string }[]; groups: { key: string; plural: string }[] }) {
  const [w, setW] = useState("");
  const [group, setGroup] = useState("");
  const [d, setD] = useState<Inequality | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const ww = props.weights.some((z) => z.key === w) ? w : "";
  const g = props.groups.some((z) => z.key === group) ? group : "";
  const want = `${props.unit}|${props.x.key}|${props.x.tf}|${ww}|${g}`;
  const shown = useRef(want);
  shown.current = want;
  useEffect(() => { setD(null); setError(null); setBusy(false); }, [want]);
  const run = () => {
    const at = want;
    setBusy(true);
    setError(null);
    api.inequality({ unit: props.unit, x: props.x.key, tf: props.x.tf, ...(ww ? { w: ww } : {}), ...(g ? { group: g } : {}) })
      .then((r) => { if (at === shown.current) setD(r); })
      .catch((e) => { if (at === shown.current) setError(capitalise((e as Error).message)); })
      .finally(() => { if (at === shown.current) setBusy(false); });
  };
  const f = (v: number | null) => v == null ? "—" : fn(v, 3);
  const pct = (v: number | null) => v == null ? "—" : `${fn(100 * v, 1)}%`;
  return (
    <section className="ex-corr" aria-labelledby="ex-iq-title">
      <h4 id="ex-iq-title">Inequality across the units</h4>
      <div className="ex-actions">
        {props.weights.length > 0 && <>
          <label className="visually-hidden" htmlFor="ex-iq-w">Weight each unit by</label>
          <select id="ex-iq-w" value={ww} onChange={(e) => setW(e.target.value)}>
            <option value="">Each unit counts once</option>
            {props.weights.map((z) => <option key={z.key} value={z.key}>Weighted by {z.label.toLowerCase()}</option>)}
          </select></>}
        {props.groups.length > 0 && <>
          <label className="visually-hidden" htmlFor="ex-iq-g">Split by</label>
          <select id="ex-iq-g" value={g} onChange={(e) => setGroup(e.target.value)}>
            <option value="">No split</option>
            {props.groups.map((z) => <option key={z.key} value={z.key}>Within and between {z.plural}</option>)}
          </select></>}
        <button type="button" className="btn btn-small" disabled={busy} onClick={run}>{busy ? "Measuring…" : "Measure inequality"}</button>
      </div>
      {error && <Failure text={error} onRetry={run} />}
      {d && <div className="cj-table-wrap">
        <table className="cj-table">
          <caption className="note">{termName(d.label, d.tf)} over {count(d.n)} {d.units}{d.weight_label ? `, each weighted by its ${d.weight_label.toLowerCase()}` : ""}
            {d.missing ? ` (${count(d.missing)} without a value${d.weight ? " or weight" : ""} left out)` : ""}. Gini 0 is equality and 1 is one unit
            holding all of it; Theil T weighs gaps at the top, Theil L (the mean log deviation) gaps at the bottom and is undefined with a 0
            {d.zeros ? ` (${count(d.zeros)} units are 0)` : ""}; CV is the standard deviation over the mean (as Stata’s ineqdec0, R’s ineq).</caption>
          <thead><tr><th scope="col">{d.groups ? capitalise(d.groups.name) : "Units"}</th>
            {(d.groups ? ["n", "Mean", "Gini", "Theil T", "Theil L", "CV", d.weight_label ? `Share of ${d.weight_label.toLowerCase()}` : "Share of units", "Share of total"] : ["n", "Mean", "Gini", "Theil T", "Theil L", "CV"]).map((t) => <th key={t} scope="col">{t}</th>)}</tr></thead>
          <tbody>
            <tr><th scope="row">All</th><td className="num">{count(d.n)}</td>{[d.mean, d.gini, d.theil_t, d.theil_l, d.cv].map((v, i) => <td key={i} className="num">{f(v)}</td>)}
              {d.groups && <><td className="num">—</td><td className="num">—</td></>}</tr>
            {d.groups?.rows.map((r) => (
              <tr key={r.id}><th scope="row">{r.name}</th><td className="num">{count(r.n)}</td>
                {[r.mean, r.gini, r.theil_t, r.theil_l, r.cv].map((v, i) => <td key={i} className="num">{f(v)}</td>)}
                <td className="num">{pct(r.pop_share)}</td><td className="num">{pct(r.value_share)}</td></tr>
            ))}
          </tbody>
        </table>
        <Lorenz d={d} />
        {d.groups && d.groups.total.theil_t > 1e-12 && <p className="note">
          Of Theil T over the {count(d.groups.total.n)} units in a {d.groups.name} ({f(d.groups.total.theil_t)}), {pct(d.groups.within_t / d.groups.total.theil_t)} is
          within {d.groups.plural} and {pct(d.groups.between_t / d.groups.total.theil_t)} between their means
          {d.groups.within_l != null && d.groups.between_l != null && (d.groups.total.theil_l ?? 0) > 1e-12
            ? `; of Theil L (${f(d.groups.total.theil_l)}), ${pct(d.groups.within_l / (d.groups.total.theil_l ?? 1))} within and ${pct(d.groups.between_l / (d.groups.total.theil_l ?? 1))} between` : ""}.
          The parts add up exactly (Shorrocks’s decomposition){d.groups.no_group ? `; ${count(d.groups.no_group)} units outside any ${d.groups.name} are left out of the split` : ""}.</p>}
      </div>}
    </section>
  );
}

/** The Lorenz curve (the share of the total held by the smallest share p of the units, or of their weight) against
 * the diagonal of equality; the Gini is twice the area between them. */
function Lorenz({ d }: { d: Inequality }) {
  const sid = useId();
  const S = 240, M = 40, E = 10, side = S - M - E;
  const sx = (p: number) => M + p * side, sy = (l: number) => E + (1 - l) * side;
  const who = d.weight_label ? `of ${d.weight_label.toLowerCase()}` : `of ${d.units}`;
  const name = termName(d.label, d.tf);
  return (
    <figure className="ex-lorenz">
      <svg viewBox={`0 0 ${S} ${S}`} width={S} height={S} role="img" aria-labelledby={`${sid}t`}>
        <title id={`${sid}t`}>{`Lorenz curve of ${name}: the share of the total held by the units with the least, against their share ${who}; Gini ${fn(d.gini ?? 0, 3)}`}</title>
        <g className="ex-axis">
          {[0, 0.5, 1].map((t) => <g key={t}>
            <line x1={M} x2={S - E} y1={sy(t)} y2={sy(t)} />
            <text x={M - 6} y={sy(t) + 4} textAnchor="end">{`${100 * t}%`}</text>
            <text x={sx(t)} y={S - M + 16} textAnchor="middle">{`${100 * t}%`}</text></g>)}
          <text className="ex-axis-name" x={M + side / 2} y={S - 4} textAnchor="middle">{`Share ${who}, least ${name} first`}</text>
          <text className="ex-axis-name" x={12} y={E + 2} transform={`rotate(-90 12 ${E + 2})`} textAnchor="end">{`Share of all ${name}`}</text>
        </g>
        <line className="ex-fit" x1={sx(0)} y1={sy(0)} x2={sx(1)} y2={sy(1)} />
        <polyline className="ex-density" points={d.lorenz.map((q) => `${sx(q.p)},${sy(q.l)}`).join(" ")} />
      </svg>
      <figcaption className="note">The curve: the share of all {name} held by the units with the least of it, against their share {who}; the dashed diagonal is
        equality, and the Gini ({fn(d.gini ?? 0, 3)}) is twice the area between them.</figcaption>
    </figure>
  );
}

/** Horizontal box plots, one per group: whiskers to min and max, the box the quartiles, a line at the median and a
 * dot at the mean (the mean Statalist asks for on box plots). */
function BoxPlots({ d }: { d: ByGroup }) {
  const sid = useId();
  const box = useRef<HTMLDivElement>(null);
  const W = useWidth(box);
  const rows = d.rows.slice(0, 40);
  const row = 22, left = 140;
  const H = T + rows.length * row + B;
  const lo = Math.min(...rows.map((r) => r.min)), hi = Math.max(...rows.map((r) => r.max));
  const sx = (v: number) => left + ((v - lo) / (hi - lo || 1)) * (W - left - R);
  const name = termName(d.label, d.tf);
  return (
    <div className="ex-plot" ref={box}>
      {W > 0 && rows.length > 0 && (
        <svg width={W} height={H} role="img" aria-labelledby={`${sid}t ${sid}d`}>
          <title id={`${sid}t`}>{`${name} within each ${d.name}`}</title>
          <desc id={`${sid}d`}>{rows.map((r) => `${r.name}: median ${fn(r.median, 3)}, mean ${fn(r.mean, 3)}, ${count(r.n)} ${d.units}`).join("; ")}</desc>
          <g className="ex-axis">
            {ticks(lo, hi).map((t) => <text key={t} x={sx(t)} y={H - B + 14} textAnchor="middle">{minus(fn(t, 3))}</text>)}
            <text className="ex-axis-name" x={left + (W - left - R) / 2} y={H - 4} textAnchor="middle">{name}</text>
          </g>
          {rows.map((r, i) => {
            const y = T + i * row + row / 2;
            return (
              <g key={r.id}>
                <text className="plot-tick" x={left - 8} y={y + 4} textAnchor="end">{r.name.length > 20 ? `${r.name.slice(0, 19)}…` : r.name}</text>
                <line className="plot-axis" x1={sx(r.min)} x2={sx(r.max)} y1={y} y2={y} />
                <rect className="plot-band" x={sx(r.q25)} y={y - 7} width={Math.max(1, sx(r.q75) - sx(r.q25))} height={14} />
                <line className="plot-line" x1={sx(r.median)} x2={sx(r.median)} y1={y - 7} y2={y + 7} />
                <circle className="ex-mean" cx={sx(r.mean)} cy={y} r={3}><title>{`Mean ${fn(r.mean, 3)}`}</title></circle>
              </g>
            );
          })}
        </svg>
      )}
      {d.rows.length > 40 && <p className="note">The first 40 of {count(d.rows.length)} {d.plural} are drawn; the table has them all.</p>}
      <p className="note">Each box spans the middle half of the {d.units} in the group, the line its median, the dot its mean,
        the whiskers its minimum and maximum.</p>
    </div>
  );
}

/** r on the diverging palette: teal negative, brown positive, the middle step neutral. */
export const rStep = (r: number) => (r <= -0.6 ? 1 : r <= -0.2 ? 2 : r < 0.2 ? 3 : r < 0.6 ? 4 : 5);

/** A correlation matrix of chosen variables (GET /api/explore/correlations), on request. */
function Correlations(props: { unit: string; vars: { key: string; label: string }[]; u?: CjUnit;
  onKinds?: (k: KindsMap) => void; announce: (t: string) => void }) {
  const [keys, setKeys] = useState<string[]>([]);
  const [how, setHow] = useState<"pearson" | "spearman">("pearson");
  const [d, setD] = useState<CorrMatrix | null>(null);
  const [sc, setSc] = useState<Scale | null>(null);
  const [wd, setWd] = useState<WardClusters | null>(null);
  const [error, setError] = useState<string | null>(null);
  const at = useRef(props.unit);
  at.current = props.unit;
  useEffect(() => { setD(null); setSc(null); setWd(null); setError(null); setKeys((k) => k.filter((x) => props.vars.some((v) => v.key === x))); },
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [props.unit]);
  const last = useRef<() => void>(() => undefined);   // what Retry repeats: the matrix or the index
  const run = () => {
    last.current = run;
    setError(null);
    const unit = props.unit;
    api.correlations(unit, keys, how).then((r) => { if (unit === at.current) setD(r); })
      .catch((e) => { if (unit === at.current) setError(capitalise((e as Error).message)); });
  };
  const runScale = () => {
    last.current = runScale;
    setError(null);
    const unit = props.unit;
    api.scale(unit, keys).then((r) => { if (unit === at.current) setSc(r); })
      .catch((e) => { if (unit === at.current) setError(capitalise((e as Error).message)); });
  };
  const wardSeq = useRef(0);                         // only the latest request's answer is shown
  const runWard = (k?: number, ks = keys, method: ClusterMethod = "ward", minSize = 1) => {
    last.current = () => runWard(k, ks, method, minSize);
    setError(null);
    const unit = props.unit, me = ++wardSeq.current;
    api.clusters(unit, ks, k, method, minSize).then((r) => { if (unit === at.current && me === wardSeq.current) setWd(r); })
      .catch((e) => { if (unit === at.current && me === wardSeq.current) setError(capitalise((e as Error).message)); });
  };
  if (props.vars.length < 2) return null;
  return (
    <section className="ex-corr" aria-labelledby="ex-corr-title">
      <h4 id="ex-corr-title">Correlation matrix</h4>
      <fieldset className="ex-corr-pick">
        <legend className="visually-hidden">Variables in the matrix</legend>
        {props.vars.map((v) => (
          <label key={v.key} className="choice"><input type="checkbox" checked={keys.includes(v.key)}
            onChange={(e) => setKeys((k) => (e.target.checked ? [...k, v.key] : k.filter((x) => x !== v.key)))} /> {v.label}</label>
        ))}
      </fieldset>
      <div className="ex-actions">
        <label className="visually-hidden" htmlFor="ex-corr-how">Correlation</label>
        <select id="ex-corr-how" value={how} onChange={(e) => setHow(e.target.value as typeof how)}>
          <option value="pearson">Pearson’s r</option>
          <option value="spearman">Spearman’s rho (ranks)</option>
        </select>
        <button type="button" className="btn btn-small" disabled={keys.length < 2 || keys.length > 30} onClick={run}>
        Correlate {count(keys.length)} variables</button>
        <button type="button" className="btn btn-small" disabled={keys.length < 2 || keys.length > 30} onClick={runScale}
          title="Cronbach’s alpha and the principal components: do these variables measure one thing?">As one index</button>
        <button type="button" className="btn btn-small" disabled={keys.length < 2 || keys.length > 10} onClick={() => runWard()}
          title="Ward’s hierarchical clustering: which units are alike on all of these at once?">Group alike units</button>
        <button type="button" className="btn btn-small" disabled={keys.length < 2 || keys.length > 10} onClick={() => runWard(undefined, keys, "skater")}
          title="SKATER: regions of units next to each other on the map and alike on all of these">Group into regions</button>
        <button type="button" className="btn btn-small" disabled={keys.length < 2 || keys.length > 10} onClick={() => runWard(undefined, keys, "medoids")}
          title="k-medoids (PAM): clusters around typical units, each a real one">Group around typical units</button>
        <button type="button" className="btn btn-small" disabled={keys.length < 2 || keys.length > 10} onClick={() => runWard(undefined, keys, "kmeans")}
          title="k-means from Ward’s clusters: each unit moved to the cluster with the nearest mean">Group by nearest mean</button></div>
      {error && <Failure text={error} onRetry={() => last.current()} />}
      {d && (
        <div className="cj-table-wrap">
          <table className="cj-table ex-corr-table">
            <caption className="note">{d.method === "spearman" ? "Spearman’s rho" : "Pearson’s r"} over the {d.units} with both values (hover a cell for the count). {d.note}</caption>
            <thead><tr><th scope="col"><span className="visually-hidden">Variable</span></th>{d.labels.map((l) => <th key={l} scope="col">{l}</th>)}</tr></thead>
            <tbody>{d.labels.map((l, i) => (
              <tr key={l}><th scope="row">{l}</th>{d.r[i]!.map((r, j) => (
                <td key={j} className="num" title={`${count(d.n[i]![j]!)} ${d.units}`}
                  style={r == null || i === j ? undefined : { background: `var(--div-${rStep(r)})`, color: Math.abs(r) >= 0.6 ? "var(--surface)" : undefined }}>
                  {r == null ? "—" : fn(r, 2)}</td>
              ))}</tr>
            ))}</tbody>
          </table>
        </div>
      )}
      {sc && <ScaleTable d={sc} />}
      {wd && <WardTable d={wd} u={props.u} onK={(k, min = wd.min_size) => runWard(k, wd.keys.map((x) => x.key), wd.method, min)} onKinds={props.onKinds} announce={props.announce} />}
    </section>
  );
}

/** Ward's, k-medoids' or k-means' clusters (or SKATER's regions) as a map layer: one categorical colour per cluster, the largest first. */
function wardKinds(d: WardClusters, u: CjUnit): KindsMap {
  const level = u.level!, sk = d.method === "skater", one = sk ? "Region" : "Cluster";
  const how = sk ? "SKATER regions" : d.method === "medoids" ? "k-medoids clusters" : d.method === "kmeans" ? "k-means clusters" : "Ward’s clusters";
  const steps = d.groups.map((g) => g.cluster);
  return {
    key: `${d.method}:${d.keys.map((k) => k.key).join(",")}:${d.k}`, level, levelName: u.name,
    choropleth: { level, steps, palette: "cat", units: steps.map((c) => d.members.filter((m) => m.cluster === c).map((m) => m.id)),
      noData: [] },
    legend: { title: `${one}s on ${d.keys.map((k) => k.label).join(", ")}`,
      kind: `${how} of the ${d.units}, the variables standardized`,
      rows: d.groups.map((g) => ({ text: `${one} ${g.cluster}`, step: g.cluster })), noData: "Without every variable",
      source: `Alike on these variables${sk ? " and next to each other" : ", wherever they lie on the map"}; not why.` },
    rest: true,
  };
}

/** Ward's clusters of the picked variables (GET /api/explore/clusters): how many, each one's means, the map. */
function WardTable(props: { d: WardClusters; u?: CjUnit; onK: (k: number | undefined, min?: number) => void; onKinds?: (k: KindsMap) => void;
  announce: (t: string) => void }) {
  const { d, u } = props;
  const sk = d.method === "skater", one = sk ? "region" : "cluster";
  const best = d.calinski.reduce((b, r) => ((r.f ?? -1) > (b.f ?? -1) ? r : b), d.calinski[0]!);
  const wide = d.calinski.reduce((b, r) => (r.silhouette > b.silhouette ? r : b), d.calinski[0]!);   // the widest silhouette
  const r2 = d.calinski.find((r) => r.k === d.k)?.r2 ?? 0;
  const map = props.onKinds && u && u.level !== null ? () => {
    props.onKinds!(wardKinds(d, u));
    props.announce(`The ${d.k} ${one}s are drawn on the map.`);
  } : undefined;
  const save = () => csvFile(`${one}s-${d.k}-${d.unit}.csv`,
    [`id,name,${one}`, ...d.members.map((m) => [m.id, m.name, m.cluster].map((x) => csvCell(String(x))).join(","))]);
  return (
    <div className="cj-table-wrap">
      <div className="ex-actions">
        <label htmlFor="ex-ward-k">{capitalise(one)}s</label>
        <select id="ex-ward-k" value={d.k} onChange={(e) => props.onK(Number(e.target.value))}>
          {d.calinski.map((r) => <option key={r.k} value={r.k}>{`${r.k}: pseudo-F ${r.f == null ? "—" : fn(r.f, 1)}, R² ${fn(r.r2, 2)}, silhouette ${minus(fn(r.silhouette, 2))}${r.k === best.k ? " (highest F)" : ""}${r.k === wide.k ? " (widest silhouette)" : ""}`}</option>)}
        </select>
        {sk && <>
          <label htmlFor="ex-ward-min">Smallest region</label>
          {/* a new least size re-cuts the tree, so the number of regions goes back to the highest pseudo-F */}
          <select id="ex-ward-min" value={d.min_size} onChange={(e) => props.onK(undefined, Number(e.target.value))}>
            {[1, 2, 3, 5, 10, 20, 50].filter((m) => m === 1 || 2 * m <= d.n).map((m) => <option key={m} value={m}>{m === 1 ? "Any size" : `${m} ${d.units}`}</option>)}
          </select></>}
      </div>
      <table className="cj-table">
        <caption className="note">{count(d.n)} {d.units} with every variable{d.missing ? ` (${count(d.missing)} lacking one left out)` : ""} in {d.k}
          {sk
            ? <> regions by SKATER (as R spdep’s skater): each region’s {d.units} are next to each other on the map, cut from the tree that links
              neighbours alike on the variables standardized{d.min_size > 1 ? `, none under ${count(d.min_size)} ${d.units}` : ""}.</>
            : d.method === "medoids"
              ? <> clusters by k-medoids (PAM, as R’s cluster::pam): each gathers the {d.units} nearest one of its own, its typical {u?.name.toLowerCase() ?? "unit"},
                on the variables standardized. The map is not used, so a cluster need not be one region.</>
              : d.method === "kmeans"
                ? <> clusters by k-means on the variables standardized, started from Ward’s clusters (as Stata’s cluster kmeans, start(group())):
                  each of the {d.units} is in the cluster whose mean is nearest. The map is not used, so a cluster need not be one region.</>
                : <> clusters by Ward’s method on the variables standardized (as Stata’s cluster wardslinkage and cluster generate). The map is not used,
                  so a cluster need not be one region.</>}
          {" "}They hold {fn(100 * r2, 0)}% of the standardized variation between them. The pseudo-F (Calinski and Harabasz, as Stata’s cluster stop)
          is highest at {best.k}, and the average silhouette width (as R’s cluster::silhouette: near 1 a unit sits well inside its own, near 0 between two,
          below 0 nearer another) is widest at {wide.k}; guides to how many, not tests. Means in each variable’s own units.
          {d.ties ? ` Some units are equally far apart, so another program may ${sk ? "cut other regions" : d.method === "medoids" ? "pick other typical units" : "join them in another order and cut other clusters"}.` : ""}</caption>
        <thead><tr><th scope="col">{capitalise(one)}</th><th scope="col">{capitalise(d.units)}</th>
          {d.method === "medoids" && <th scope="col">Typical {u?.name.toLowerCase() ?? "unit"}</th>}
          {d.keys.map((k) => <th key={k.key} scope="col">{k.label}</th>)}<th scope="col">Silhouette</th></tr></thead>
        <tbody>
          {d.groups.map((g) => (
            <tr key={g.cluster}><th scope="row"><span className="ex-swatch" style={{ background: `var(--cat-${g.cluster})` }} aria-hidden="true" /> {g.cluster}</th>
              <td className="num">{count(g.n)}</td>{g.medoid && <td>{g.medoid.name}</td>}
              {g.means.map((m, i) => <td key={i} className="num">{fn(m, 3)}</td>)}<td className="num">{minus(fn(g.silhouette, 2))}</td></tr>
          ))}
          <tr><th scope="row">All</th><td className="num">{count(d.n)}</td>{d.method === "medoids" && <td />}{d.means.map((m, i) => <td key={i} className="num">{fn(m, 3)}</td>)}
            <td className="num">{minus(fn(d.calinski.find((r) => r.k === d.k)?.silhouette ?? NaN, 2))}</td></tr>
        </tbody>
      </table>
      <ClusterProfile d={d} />
      <div className="ex-actions">
        {map ? <button type="button" className="btn btn-small" onClick={map}><MapIcon size={14} aria-hidden="true" /> Show them on the map</button>
          : u?.level === null && <p className="note">The map draws {one}s at a boundary level, not on hexagons.</p>}
        <button type="button" className="btn btn-small" onClick={save}><Download size={14} aria-hidden="true" /> Every {u?.name.toLowerCase() ?? "unit"}’s {one} (CSV)</button>
      </div>
    </div>
  );
}

/** Each cluster's mean on each variable in standard deviations from the mean of all (the scale the clusters were
 * formed on): one row per variable, one dot per cluster in its map colour, so what sets each apart reads at a glance. */
function ClusterProfile({ d }: { d: WardClusters }) {
  const sid = useId();
  const box = useRef<HTMLDivElement>(null);
  const W = useWidth(box);
  const one = d.method === "skater" ? "region" : "cluster";
  const z = d.groups.map((g) => g.means.map((m, i) => (m - d.means[i]!) / d.sd[i]!));
  const top = Math.max(1, ...z.flat().map(Math.abs));          // symmetric about 0, at least one SD each way
  const row = 26, left = 140;
  const H = T + d.keys.length * row + B;
  const sx = (v: number) => left + ((v + top) / (2 * top)) * (W - left - R);
  const sd = (c: number, i: number) => `${minus(fn(z[c]![i]!, 2))} SD`;
  return (
    <div className="ex-plot" ref={box}>
      {W > 0 && (
        <svg width={W} height={H} role="img" aria-labelledby={`${sid}t ${sid}d`}>
          <title id={`${sid}t`}>{`Each ${one}’s mean, in standard deviations from the mean of all`}</title>
          <desc id={`${sid}d`}>{d.keys.map((k, i) => `${k.label}: ${d.groups.map((g, c) => `${one} ${g.cluster} ${sd(c, i)}`).join(", ")}`).join("; ")}</desc>
          <g className="ex-axis">
            {ticks(-top, top).map((t) => <text key={t} x={sx(t)} y={H - B + 14} textAnchor="middle">{minus(fn(t, 3))}</text>)}
            <text className="ex-axis-name" x={left + (W - left - R) / 2} y={H - 4} textAnchor="middle">Standard deviations from the mean of all</text>
          </g>
          <line className="plot-axis" x1={sx(0)} x2={sx(0)} y1={T} y2={H - B} />
          {d.keys.map((k, i) => {
            const y = T + i * row + row / 2;
            return (
              <g key={k.key}>
                <text className="plot-tick" x={left - 8} y={y + 4} textAnchor="end">{k.label.length > 20 ? `${k.label.slice(0, 19)}…` : k.label}<title>{k.label}</title></text>
                {d.groups.map((g, c) => (
                  <circle key={g.cluster} className="ex-prof-dot" cx={sx(z[c]![i]!)} cy={y} r={5} style={{ fill: `var(--cat-${g.cluster})` }}>
                    <title>{`${capitalise(one)} ${g.cluster}, ${k.label}: ${fn(g.means[i]!, 3)} (${sd(c, i)})`}</title>
                  </circle>))}
              </g>
            );
          })}
        </svg>
      )}
      <p className="note">
        {d.groups.map((g) => <span key={g.cluster}><span className="ex-swatch" style={{ background: `var(--cat-${g.cluster})` }} aria-hidden="true" /> {capitalise(one)} {g.cluster} </span>)}
        — each dot is a {one}’s mean on a variable, right of the line above the mean of all {d.units}, left below it.
      </p>
    </div>
  );
}

/** Cronbach's alpha and the principal components of the picked variables (GET /api/explore/scale). */
function ScaleTable({ d }: { d: Scale }) {
  const shown = d.pca.eigenvalues.filter((e, i) => i === 0 || e >= 1).length;   // the first, and any above 1 (Kaiser)
  return (
    <div className="cj-table-wrap">
      <table className="cj-table">
        <caption className="note">How well the {d.items.length} variables hang together as one index, over the {count(d.n)} {d.units} with every one
          {d.missing ? ` (${count(d.missing)} lacking one left out)` : ""}. {d.alpha == null
            ? "Cronbach’s alpha is below 0 (shown as missing, as Stata’s alpha shows it): on average the variables move against each other, so together they make no index"
            : <>Cronbach’s alpha {fn(d.alpha, 3)}: near 1 the variables rank the units alike, and an item whose alpha without it is higher than {fn(d.alpha, 3)} agrees less with the others</>}
          {" "}(standardized {d.alpha_std == null ? "below 0" : fn(d.alpha_std, 3)}; mean correlation {fn(d.mean_r, 3)}; as Stata’s alpha, asis).
          The loadings are the principal components of their correlations (as pca), signed so they sum above 0; shown for the first component and any
          other whose eigenvalue is at least 1 (Kaiser’s rule; Stata’s pca lists them all).{d.items.some((i) => i.reversed) ? " Variables where lower is better are reversed first, as the composite reverses them." : ""}</caption>
        <thead><tr><th scope="col">Variable</th><th scope="col">With the rest (r)</th><th scope="col">Alpha without it</th>
          {Array.from({ length: shown }, (_, j) => <th key={j} scope="col">Component {j + 1}</th>)}</tr></thead>
        <tbody>
          {d.items.map((it, i) => (
            <tr key={it.key}><th scope="row">{it.label}{it.reversed ? " (reversed)" : ""}</th>
              <td className="num">{it.rest_r == null ? "—" : minus(fn(it.rest_r, 3))}</td><td className="num">{it.alpha_without == null ? "—" : minus(fn(it.alpha_without, 3))}</td>
              {Array.from({ length: shown }, (_, j) => <td key={j} className="num">{minus(fn(d.pca.loadings[i]![j]!, 3))}</td>)}</tr>
          ))}
          <tr><th scope="row">Eigenvalue (share of the variance)</th><td /><td />
            {Array.from({ length: shown }, (_, j) => <td key={j} className="num">{fn(d.pca.eigenvalues[j]!, 2)} ({fn(100 * d.pca.share[j]!, 1)}%)</td>)}</tr>
        </tbody>
      </table>
    </div>
  );
}

// The clusters' rows on the map's diverging palette: brown for high, teal for low, the middle step neutral.
export const LISA_ROWS: { c: LisaCluster; step: number; text: string }[] = [
  { c: "HH", step: 5, text: "High among high (HH)" }, { c: "HL", step: 4, text: "High among low (HL)" },
  { c: "ns", step: 3, text: "Not significant" }, { c: "LH", step: 2, text: "Low among high (LH)" },
  { c: "LL", step: 1, text: "Low among low (LL)" },
];
const GI_ROWS: { c: LisaCluster; step: number; text: string }[] = [
  { c: "hot", step: 5, text: "Hot spot" }, { c: "ns", step: 3, text: "Not significant" }, { c: "cold", step: 1, text: "Cold spot" },
];
const GEARY_ROWS: { c: LisaCluster; step: number; text: string }[] = [
  { c: "HH", step: 5, text: "High among high (HH)" }, { c: "OP", step: 4, text: "Other like neighbours" },
  { c: "ns", step: 3, text: "Not significant" }, { c: "NEG", step: 2, text: "Unlike its neighbours" },
  { c: "LL", step: 1, text: "Low among low (LL)" },
];
const JOIN_ROWS: { c: LisaCluster; step: number; text: string }[] = [
  { c: "join", step: 5, text: "1s together (join cluster)" }, { c: "ns", step: 4, text: "A 1 beside 1s, not significant" },
  { c: "zero", step: 3, text: "A 0, or a 1 with no 1 beside it" },
];
const GEARY_MV_ROWS: { c: LisaCluster; step: number; text: string }[] = [
  { c: "POS", step: 5, text: "Like its neighbours on both" }, { c: "ns", step: 3, text: "Not significant" },
  { c: "NEG", step: 1, text: "Unlike its neighbours" },
];
const MATCH_ROWS: { c: LisaCluster; step: number; text: string }[] = [
  { c: "match", step: 5, text: "Neighbours alike (match)" }, { c: "ns", step: 4, text: "Some alike, not significant" },
  { c: "none", step: 3, text: "No nearest neighbour alike" },
];
const LOSH_ROWS: { c: LisaCluster; step: number; text: string }[] = [
  { c: "volatile", step: 5, text: "More uneven than the map (volatile)" }, { c: "ns", step: 3, text: "Not significant" },
];
const rowsOf = (d: Lisa) => (d.stat === "losh" ? LOSH_ROWS : d.stat === "match" ? MATCH_ROWS : d.y && d.stat === "geary" ? GEARY_MV_ROWS : hot(d.stat) ? GI_ROWS : d.stat === "geary" ? GEARY_ROWS : d.stat === "join" ? JOIN_ROWS : LISA_ROWS);
/** Gi* or Gi: hot and cold spots, one view (Gi leaves the unit itself out of its neighbourhood's sum). */
const hot = (s: LisaStat) => s === "gi" || s === "g";
const STAT_TEXT = { moran: "Local Moran's I", gi: "Getis-Ord Gi*", g: "Getis-Ord Gi", geary: "Local Geary c", join: "Local join counts", match: "Local neighbour match", losh: "Local spatial heteroskedasticity" };
const method = (d: Lisa) => hot(d.stat)
  ? `${STAT_TEXT[d.stat]} z-scores, ${ADJUST_TEXT[d.adjust]} normal p ≤ ${d.alpha}`
  : d.stat === "join" ? `${STAT_TEXT.join} (binary weights), ${ADJUST_TEXT[d.adjust]} exact p ≤ ${d.alpha}`
  : d.stat === "match" ? `${STAT_TEXT.match} (${d.w}), ${ADJUST_TEXT[d.adjust]} exact p ≤ ${d.alpha}`
  : d.stat === "losh" ? `${STAT_TEXT.losh} (each unit with its neighbours), ${ADJUST_TEXT[d.adjust]} chi-square p ≤ ${d.alpha}`
  : `${d.y ? (d.stat === "geary" ? "Multivariate local Geary c" : "Bivariate local Moran’s I") : STAT_TEXT[d.stat]}, ${count(d.perms ?? 0)} permutations (seed ${d.seed}), ${ADJUST_TEXT[d.adjust]} pseudo p ≤ ${d.alpha}`;
const ADJUST_TEXT = { fdr: "Benjamini–Hochberg adjusted", bonferroni: "Bonferroni adjusted", none: "unadjusted" };

/** Local clusters as a map layer of kinds, in the diverging palette of the rows above. */
export function lisaKinds(d: Lisa, u: CjUnit): KindsMap {
  const level = u.level!;
  return {
    key: `${d.stat}:${d.key}:${d.tf}`, level, levelName: u.name,
    choropleth: { level, steps: rowsOf(d).map((r) => r.step), palette: "div",
      units: rowsOf(d).map((r) => d.rows.filter((x) => x.cluster === r.c).map((x) => x.id)),
      noData: d.rows.filter((x) => x.cluster === "isolate").map((x) => x.id) },
    legend: { title: `${hot(d.stat) ? "Hot spots" : "Clusters"}: ${termName(d.label, d.tf)}`, rows: rowsOf(d),
      noData: "No neighbour with a value", kind: method(d),
      source: `${capitalise(d.w)}. Where like values sit together, not why.` },
  };
}

/** The local statistics' neighbours: a shared boundary, the k nearest centroids, or a distance band (the least that
 * leaves no unit without a neighbour, as GeoDa's default). */
type LisaWeights = "contig" | "knn4" | "knn6" | "knn8" | "dist";

/** How the chosen neighbours look (GET /api/explore/weights), on request: islands and separate pieces change what a
 * local statistic or a spatial model can say about a unit. */
function NeighboursCheck(props: { unit: string; weights: LisaWeights }) {
  const [d, setD] = useState<Neighbours | null>(null);
  const [error, setError] = useState<string | null>(null);
  const want = `${props.unit}|${props.weights}`;
  const shown = useRef(want);
  shown.current = want;
  useEffect(() => { setD(null); setError(null); }, [want]);
  const run = () => {
    const at = want;
    setError(null);
    const knn = props.weights.startsWith("knn");
    api.neighbours(props.unit, knn ? "knn" : props.weights as "contig" | "dist", knn ? Number(props.weights.slice(3)) : 6)
      .then((r) => { if (at === shown.current) setD(r); })
      .catch((e) => { if (at === shown.current) setError(capitalise((e as Error).message)); });
  };
  if (error) return <Failure text={error} onRetry={run} />;
  if (!d) return <button type="button" className="btn btn-small" onClick={run}>Check these neighbours</button>;
  const few = d.islands.slice(0, 5).map((i) => i.name).join(", ");
  return (
    <p className="note">Over all {count(d.n)} {d.units}, before any without a value drop out. {capitalise(d.w)}: {fn(d.mean, 1)} neighbours each on average (median {fn(d.median, 1)},
      {" "}{count(d.min)} to {count(d.max)}; {d.histogram.map((h) => `${count(h.units)} with ${count(h.neighbours)}`).join(", ")}).
      {d.islands.length ? ` ${count(d.islands.length)} with none (${few}${d.islands.length > 5 ? ", …" : ""}): every local statistic leaves them out.` : " None without a neighbour."}
      {d.components > 1 ? ` The map falls into ${count(d.components)} separate pieces (the largest ${count(d.largest)} ${d.units}); a spatial lag never crosses between them.` : ""}
      {d.asymmetric ? ` ${d.asymmetric === 1 ? "1 link runs" : `${count(d.asymmetric)} links run`} one way only (a unit among another’s nearest but not the reverse), as nearest neighbours do.` : ""}
      {" "}As R’s spdep summarises them.</p>
  );
}

/** Local Moran's I of the variable (GET /api/lisa): asked for, not run on every pick (a thousand permutations). */
function Clusters(props: { unit: CjUnit; x: { key: string; tf: string }; y?: { key: string; tf: string };
  /** Populations a count can be a rate per (Empirical Bayes); empty when x is not an untransformed count. */
  rates: { key: string; label: string }[]; onKinds?: (k: KindsMap) => void; announce: (t: string) => void }) {
  const [d, setD] = useState<Lisa | null>(null);
  const [stat, setStat] = useState<LisaStat>("moran");
  /** Contiguity, or the k nearest centroids (a polygon level only; hexagons are always ring-1 neighbours). */
  const [weights, setWeights] = useState<LisaWeights>("contig");
  const [per, setPer] = useState("");
  const perNow = props.rates.some((r) => r.key === per) ? per : "";
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const asked = useRef(0);                          // the latest request: an answer to an earlier one is dropped
  // Any choice changed: the clusters shown no longer match it, so clear them and drop the answer in flight.
  useEffect(() => {
    asked.current++;
    setD(null);
    setError(null);
    setBusy(false);
  }, [props.unit.key, props.x.key, props.x.tf, props.y?.key, props.y?.tf, stat, weights, perNow]);
  async function run() {
    const n = ++asked.current;
    setBusy(true);
    setError(null);
    try {
      const r = await api.lisa({ unit: props.unit.key, x: props.x.key, tf: props.x.tf, stat: props.y ? (stat === "geary" || stat === "match" ? stat : "moran") : stat,
        weights: weights.startsWith("knn") ? "knn" : weights as "contig" | "dist", k: weights.startsWith("knn") ? weights.slice(3) : "6",
        ...(props.y ? { y: props.y.key, ty: props.y.tf } : {}), ...(perNow ? { per: perNow } : {}) });
      if (n !== asked.current) return;
      setD(r);
      props.announce(hot(r.stat) ? `${count(r.counts.hot ?? 0)} hot spots, ${count(r.counts.cold ?? 0)} cold spots.`
        : r.stat === "join" ? `${count(r.counts.join ?? 0)} units in join clusters.`
        : r.stat === "match" ? `${count(r.counts.match ?? 0)} units whose nearest neighbours are alike.`
        : r.stat === "losh" ? `${count(r.counts.volatile ?? 0)} volatile units.`
        : r.y && r.stat === "geary" ? `${count(r.counts.POS ?? 0)} like their neighbours on both, ${count(r.counts.NEG ?? 0)} unlike.`
        : `Clusters found: ${count(r.counts.HH ?? 0)} high among high, ${count(r.counts.LL ?? 0)} low among low`
          + (r.stat === "geary" ? `, ${count(r.counts.NEG ?? 0)} unlike their neighbours.` : "."));
    } catch (e) {
      if (n === asked.current) setError(capitalise((e as Error).message));
    } finally {
      if (n === asked.current) setBusy(false);
    }
  }
  const map = d && props.onKinds && props.unit.level !== null ? () => {
    props.onKinds!(lisaKinds(d, props.unit));
    props.announce("The clusters are drawn on the map.");
  } : undefined;
  return (
    <section className="ex-lisa" aria-labelledby="ex-lisa-title">
      <h4 id="ex-lisa-title">{props.y ? "Clusters of the two: each unit beside its neighbours" : "Clusters and hot spots"}</h4>
      {props.y ? <div className="field">
        <label htmlFor="ex-lisa-stat2">Statistic</label>
        <select id="ex-lisa-stat2" value={stat === "geary" || stat === "match" ? stat : "moran"} onChange={(e) => setStat(e.target.value as LisaStat)}>
          <option value="moran">Bivariate local Moran’s I: each unit’s first against its neighbours’ second</option>
          <option value="geary">Multivariate local Geary c: like or unlike its neighbours on both</option>
          <option value="match">Neighbour match: nearest on the map also nearest on both</option>
        </select>
      </div> : <div className="field">
        <label htmlFor="ex-lisa-stat">Statistic</label>
        <select id="ex-lisa-stat" value={stat} onChange={(e) => setStat(e.target.value as LisaStat)}>
          <option value="moran">Local Moran’s I: clusters and outliers</option>
          <option value="gi">Getis-Ord Gi*: hot and cold spots</option>
          <option value="g">Getis-Ord Gi: hot and cold spots, each unit left out of its own</option>
          <option value="geary">Local Geary c: like and unlike neighbours</option>
          <option value="join">Local join counts: 1s beside 1s (a 0/1 variable)</option>
          <option value="match">Neighbour match: nearest on the map also nearest in value</option>
          <option value="losh">Local spatial heteroskedasticity: where values are uneven</option>
        </select>
      </div>}
      {props.rates.length > 0 && (
        <div className="field">
          <label htmlFor="ex-lisa-per">As</label>
          <select id="ex-lisa-per" value={perNow} onChange={(e) => setPer(e.target.value)}>
            <option value="">the count itself</option>
            {props.rates.map((r) => <option key={r.key} value={r.key}>a rate per {r.label} (Empirical Bayes)</option>)}
          </select>
        </div>
      )}
      {props.unit.level !== null && (
        <div className="field">
          <label htmlFor="ex-lisa-w">Neighbours</label>
          <select id="ex-lisa-w" value={weights} onChange={(e) => setWeights(e.target.value as typeof weights)}>
            <option value="contig">Sharing a boundary</option>
            <option value="knn4">4 nearest centroids</option>
            <option value="knn6">6 nearest centroids</option>
            <option value="knn8">8 nearest centroids</option>
            <option value="dist">Centroids within the least distance that gives each a neighbour</option>
          </select>
          <p className="note">Clusters can move with the neighbours chosen: try more than one before reading much into them.</p>
        </div>
      )}
      <NeighboursCheck unit={props.unit.key} weights={props.unit.level === null ? "contig" : weights} />
      {error && <Failure text={error} onRetry={() => void run()} />}
      {!d ? (
        <button type="button" className="btn btn-small" disabled={busy} onClick={() => void run()}>
          {busy ? "Finding…" : hot(stat) && !props.y ? "Find hot spots" : "Find clusters"}</button>
      ) : (
        <>
          <ul className="ex-lisa-counts">
            {rowsOf(d).map((r) => (
              <li key={r.c}><span className="swatch" style={{ background: `var(--div-${r.step})` }} aria-hidden="true" />
                {r.text}: <span className="num">{count(d.counts[r.c] ?? 0)}</span></li>
            ))}
            {(d.counts.isolate ?? 0) > 0 && <li>No neighbour with a value: <span className="num">{count(d.counts.isolate ?? 0)}</span></li>}
          </ul>
          {d.stat === "moran" && !d.y && <MoranPlot d={d} />}
          {d.y && d.stat === "moran" && <p className="note">Global bivariate Moran’s I = {fn(d.global_I ?? null, 3)}: {termName(d.label, d.tf)} at a unit against
            {" "}{termName(d.y.label, d.y.tf)} among its neighbours, both standardised (0 when they are unrelated across space).</p>}
          {hot(d.stat) && (d.global_G ? <p className="note">Global General G = {fn(d.global_G.G, 4)} against {fn(d.global_G.EG, 4)} expected
            without clustering (z = {minus(fn(d.global_G.z, 2))}, two-sided normal p = {fn(d.global_G.p, 3)}; binary weights, Getis and Ord 1992):
            above it, high values sit near each other; below, low ones do.</p>
            : <p className="note">No global General G: it needs no negative value, at least 4 {d.units} and some neighbouring pairs
              with a positive sum.</p>)}
          {d.stat === "geary" && !d.y && <p className="note">Global Geary’s C = {fn(d.global_C ?? null, 3)} (1 when neighbours are no
            more alike than any two {d.units}; below 1 when they are).</p>}
          {d.per && <p className="note">Each unit’s rate per {d.per.label}, Empirical Bayes standardised (Assunção and Reis 1999, GeoDa’s EB
            rate): a rate over a small population, which varies more by chance, counts for less.</p>}
          <p className="note">{`${capitalise(d.w)}; ${method(d)}. `}{d.note}</p>
          <div className="ex-actions">
            {map ? <button type="button" className="btn btn-small" onClick={map}><MapIcon size={14} aria-hidden="true" /> Show them on the map</button>
              : props.unit.level === null && <p className="note">The map draws clusters at a boundary level, not on hexagons.</p>}
            <button type="button" className="btn btn-small" onClick={() => saveLisa(d)}>
              <Download size={14} aria-hidden="true" /> Every {d.units.replace(/s$/, "")}’s result (CSV)</button>
          </div>
        </>
      )}
    </section>
  );
}

/** The Moran scatterplot: each unit's centred value against its neighbours' mean, coloured by its cluster; the
 * line through the origin has the slope of the least-squares fit, which is the global Moran's I without isolates. */
export function MoranPlot({ d }: { d: Lisa }) {
  const sid = useId();
  const box = useRef<HTMLDivElement>(null);
  const W = useWidth(box);
  const H = Math.min(320, Math.max(200, W * 0.55));
  const mean = d.rows.reduce((s, r) => s + r.value, 0) / (d.rows.length || 1);
  const pts = d.rows.filter((r) => r.lag != null).map((r) => ({ id: r.id, x: r.value - mean, y: r.lag!, c: r.cluster }));
  if (!pts.length) return null;
  const m = pts.reduce((a, p) => Math.max(a, Math.abs(p.x), Math.abs(p.y)), 0) * 1.05 || 1;
  const slope = pts.reduce((s, p) => s + p.x * p.y, 0) / (pts.reduce((s, p) => s + p.x * p.x, 0) || 1);
  const sx = (v: number) => L + ((v + m) / (2 * m)) * (W - L - R);
  const sy = (v: number) => T + (1 - (v + m) / (2 * m)) * (H - T - B);
  const e = m / Math.max(1, Math.abs(slope));          // the line stays inside the square
  const step = (c: LisaCluster) => LISA_ROWS.find((r) => r.c === c)?.step ?? 3;
  const name = d.per ? `${d.label} per ${d.per.label} (EB standardised rate)` : termName(d.label, d.tf);
  return (
    <div className="ex-plot" ref={box}>
      {W > 0 && (
        <svg width={W} height={H} role="img" aria-labelledby={`${sid}t ${sid}d`}>
          <title id={`${sid}t`}>{`Moran scatterplot of ${name}`}</title>
          <desc id={`${sid}d`}>{`${count(pts.length)} ${d.units}: each one's value minus the mean across, its neighbours' mean of that up. Global Moran's I is ${fn(d.global_I ?? null, 3)}.`}</desc>
          <g className="ex-axis">
            <line x1={sx(0)} x2={sx(0)} y1={T} y2={H - B} /><line x1={L} x2={W - R} y1={sy(0)} y2={sy(0)} />
            <text className="ex-axis-name" x={L + (W - L - R) / 2} y={H - 4} textAnchor="middle">{name}, minus its mean</text>
            <text className="ex-axis-name" x={12} y={T + 2} transform={`rotate(-90 12 ${T + 2})`} textAnchor="end">Neighbours’ mean</text>
          </g>
          <g className="ex-lisa-dots">{pts.map((p) => <circle key={p.id} cx={sx(p.x)} cy={sy(p.y)} r={pts.length > 2000 ? 2.5 : 4}
            style={{ fill: `var(--div-${step(p.c)})` }} />)}</g>
          <line className="ex-fit" x1={sx(-e)} x2={sx(e)} y1={sy(-e * slope)} y2={sy(e * slope)} />
        </svg>
      )}
      <p className="note">Global Moran’s I = {fn(d.global_I ?? null, 3)}{(d.counts.isolate ?? 0) > 0
        ? "; the line is the least-squares slope over the units with a neighbour, which differs from it when some have none"
        : ": the slope of the line"}. Upper right and lower left: like values together.</p>
    </div>
  );
}

function Result({ d, onMap }: { d: Exploration; onMap?: () => void }) {
  const name = (s: ExploreVar) => termName(s.label, s.tf);
  return (
    <div className="ex-result">
      {d.y && d.pairs
        ? <>
          <p className="ex-summary">
            {d.r == null ? `Too few ${d.units} with two varying values for a correlation.`
              : <>Pearson’s r = {fn(d.r, 2)}, Spearman’s ρ = {fn(d.rho, 2)}, over {count(d.n_pairs ?? 0)} {d.units} with both values.
                {d.lee != null && <> Lee’s L = {fn(d.lee, 2)} (as spdep’s lee, neighbours by shared boundary): the two compared after each is
                  averaged over a unit’s neighbours, so it is near r where both change smoothly across the map and near 0 where either jumps from place to place.</>}</>}
          </p>
          <Scatter d={d} />
          {d.binned && d.binned.length > 0 && <p className="note">{binsText(d)}</p>}
          {d.lowess && d.lowess.length > 1 && <p className="note">The line: a lowess smooth of all the {d.units} with both values, as Stata’s lowess
            draws it (bandwidth 0.8, local linear, not adjusted for any control).</p>}
        </>
        : <Histogram s={d.x} units={d.units} />}
      {d.between && d.between.length > 0 && (
        <p className="note">{d.between.map((b) => `${(100 * b.share).toFixed(0)}% of the variance lies between the ${count(b.G)} ${b.plural}`).join("; ")}
          {" "}(the rest within them): fixed effects by a group would absorb its share, and clustering by it matters more the larger the share.</p>
      )}
      <p className="note">{d.note}</p>
      <div className="cj-table-wrap">
        <table className="cj-table ex-stats">
          <thead><tr><th scope="col"><span className="visually-hidden">Statistic</span></th><th scope="col">{name(d.x)}</th>{d.y && <th scope="col">{name(d.y)}</th>}</tr></thead>
          <tbody>
            {([["n", "units with a value"], ["missing", "no value"], ["mean", "mean"], ["sd", "standard deviation"], ["min", "minimum"],
              ["q25", "25th percentile"], ["median", "median"], ["q75", "75th percentile"], ["max", "maximum"]] as const).map(([k, t]) => (
              <tr key={k}>
                <th scope="row">{t}</th>
                {[d.x, d.y].filter((s): s is ExploreVar => !!s).map((s) => (
                  <td key={s.key} className="num">{k === "n" || k === "missing" ? count(s[k]) : fn(s[k])}</td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <div className="ex-actions">
      {onMap && <button type="button" className="btn btn-small ex-map" onClick={onMap}>
        <MapIcon size={14} aria-hidden="true" /> {d.y ? "Compare the two on the map" : "Show on the map"}</button>}
      {d.pairs && <button type="button" className="btn btn-small ex-csv" onClick={() => saveCsv(d)}>
        <Download size={14} aria-hidden="true" /> Every {d.units.replace(/s$/, "")}’s pair (CSV)</button>}
      </div>
    </div>
  );
}

function binsText(d: Exploration): string {
  const ctl = d.binned_controls ?? [];
  const yn = termName(d.y!.label, d.y!.tf);
  return `Diamonds: the mean of ${yn} in each of ${d.binned!.length} bins of equal count along the x axis`
    + (ctl.length ? `, adjusted for ${ctl.map((c) => termName(c.label, c.tf)).join(", ")} as Cattaneo et al. (2024) do: one regression of y on the bins and the controls, the controls at their mean (${count(d.binned_n ?? 0)} ${d.units} with every value).`
      + (d.partial_r != null ? ` Partial r given them: ${minus(fn(d.partial_r, 3))} (x and y each with the controls' linear part removed).` : "") : ".");
}

/** A local statistic's every unit (value, lag, statistic, p, adjusted p, cluster) as CSV. */
function saveLisa(d: Lisa) {
  const cols = d.stat === "losh" ? ["lag", "H", "p", "p_adj", "cluster"] as const : d.stat === "match" ? ["matches", "prob", "p", "p_adj", "cluster"] as const : hot(d.stat) || (d.stat === "geary" && d.y) ? [hot(d.stat) ? "z" : "c", "p", "p_adj", "cluster"] as const : d.stat === "join" ? ["joins", "p", "p_adj", "cluster"] as const
    : d.stat === "geary" ? ["lag", "c", "p", "p_adj", "cluster"] as const : ["lag", "I", "p", "p_adj", "cluster"] as const;
  const head = ["id", "name", d.per ? `${d.label} per ${d.per.label} (EB standardised)` : termName(d.label, d.tf), ...(d.y ? [termName(d.y.label, d.y.tf)] : []), ...cols].map(csvCell).join(",");
  const rows = d.rows.map((r) => [r.id, r.name, r.value, ...(d.y ? [r.y ?? ""] : []), ...cols.map((c) => r[c] ?? "")].map((v) => csvCell(String(v))).join(","));
  csvFile(`${hot(d.stat) ? "hotspots" : d.stat === "geary" ? "geary" : d.stat === "join" ? "joins" : "lisa"}-${d.key}${d.y ? `-${d.y.key}` : ""}-${d.unit}.csv`, [head, ...rows]);
}

/** Every pair of a scatter (x against y) as CSV. */
function saveCsv(d: Exploration) {
  csvFile(`${d.x.key}-${d.y?.key}-${d.unit}.csv`, [["id", "name", termName(d.x.label, d.x.tf), termName(d.y!.label, d.y!.tf)].map(csvCell).join(","),
    ...(d.pairs ?? []).map((p) => [p.id, p.name, p.x, p.y].map((c) => csvCell(String(c))).join(","))]);
}

/** Download CSV lines (the header first, cells already escaped) as name. */
function csvFile(name: string, lines: string[]) {
  download(name, new Blob([lines.join("\n") + "\n"], { type: "text/csv" }));
}

// --- the charts ---------------------------------------------------------------------------------

interface Tip { left: number; top: number; lines: string[] }

function TipBox({ tip, W }: { tip: Tip | null; W: number }) {
  return tip && (
    <div className="ex-tip" role="presentation" style={{ left: Math.min(Math.max(tip.left, 90), W - 90), top: tip.top }}>
      {tip.lines.map((l, i) => <div key={i} className={i ? "" : "ex-tip-head"}>{l}</div>)}
    </div>
  );
}

const L = 48, R = 12, T = 10, B = 34;

function Histogram({ s, units }: { s: ExploreVar; units: string }) {
  const sid = useId();
  const box = useRef<HTMLDivElement>(null);
  const W = useWidth(box);
  const [tip, setTip] = useState<Tip | null>(null);
  const [on, setOn] = useState<number | null>(null);
  const H = Math.min(260, Math.max(180, W * 0.45));
  const bins = s.bins;
  if (!bins.length) return <p className="note">No {units} have a value.</p>;
  // One value everywhere is one bin as wide as the axis: a solid block of colour, not a distribution.
  if (s.min === s.max) return <p className="note">Every one of the {count(s.n)} {units} with a value has {fn(s.min)}: there is no spread to draw.</p>;
  const kd = s.density;
  // The density in counts per bar (density x units x bar width; the bars are of equal width), so it shares the axis.
  const per = s.n * (bins[bins.length - 1]!.hi - bins[0]!.lo) / bins.length;
  const x0 = Math.min(bins[0]!.lo, kd?.at[0] ?? Infinity), x1 = Math.max(bins[bins.length - 1]!.hi, kd?.at[kd.at.length - 1] ?? -Infinity);
  const top = bins.reduce((m, b) => Math.max(m, b.n), kd ? kd.density.reduce((m, v) => Math.max(m, v * per), 0) : 0);
  const yt = ticks(0, top, 4).filter((t) => Number.isInteger(t));
  const y1 = Math.max(top, yt[yt.length - 1] ?? top);
  const sx = (v: number) => L + ((v - x0) / (x1 - x0 || 1)) * (W - L - R);
  const sy = (v: number) => T + (1 - v / (y1 || 1)) * (H - T - B);
  const xt = ticks(x0, x1, W < 520 ? 4 : 6).filter((t) => t >= x0 && t <= x1);
  const name = termName(s.label, s.tf);
  const show = (i: number, e: PointerEvent) => {
    const b = bins[i]!;
    const r = box.current!.getBoundingClientRect();
    setOn(i);
    setTip({ left: e.clientX - r.left, top: sy(b.n) - 8,
      lines: [`${fn(b.lo)} to ${fn(b.hi)}`, `${count(b.n)} ${b.n === 1 ? units.replace(/s$/, "") : units}`] });
  };
  return (
    <div className="ex-plot" ref={box} onPointerLeave={() => { setTip(null); setOn(null); }}>
      {W > 0 && (
        <svg width={W} height={H} role="img" aria-labelledby={`${sid}t ${sid}d`}>
          <title id={`${sid}t`}>{`Distribution of ${name} over ${count(s.n)} ${units}`}</title>
          <desc id={`${sid}d`}>{`${bins.length} bins from ${fn(bins[0]!.lo)} to ${fn(bins[bins.length - 1]!.hi)}${kd ? ", with a kernel density curve" : ""}. The table below gives the quartiles.`}</desc>
          <g className="ex-axis">
            {yt.map((t) => <g key={t}><line x1={L} x2={W - R} y1={sy(t)} y2={sy(t)} /><text x={L - 6} y={sy(t) + 4} textAnchor="end">{tick(t, y1)}</text></g>)}
            {xt.map((t) => <text key={t} x={sx(t)} y={H - B + 16} textAnchor="middle">{tick(t, Math.max(Math.abs(x0), Math.abs(x1)))}</text>)}
            <text className="ex-axis-name" x={L + (W - L - R) / 2} y={H - 4} textAnchor="middle">{name}</text>
          </g>
          {bins.map((b, i) => {
            const xa = sx(b.lo) + 1, xb = sx(b.hi) - 1, w = Math.max(1, xb - xa), ya = sy(b.n), yb = sy(0);
            const rr = Math.min(4, w / 2, yb - ya);
            return (
              <g key={i}>
                {b.n > 0 && <path className={`ex-bar${on === i ? " ex-on" : ""}`}
                  d={`M${xa},${yb}V${ya + rr}Q${xa},${ya} ${xa + rr},${ya}H${xa + w - rr}Q${xa + w},${ya} ${xa + w},${ya + rr}V${yb}Z`} />}
                <rect className="ex-hit" x={xa - 1} y={T} width={w + 2} height={H - T - B} onPointerMove={(e) => show(i, e)} onPointerDown={(e) => show(i, e)} />
              </g>
            );
          })}
          {kd && <polyline className="ex-density" points={kd.at.map((a, i) => `${sx(a)},${sy(kd.density[i]! * per)}`).join(" ")} />}
          <line className="ex-base" x1={L} x2={W - R} y1={sy(0)} y2={sy(0)} />
        </svg>
      )}
      <TipBox tip={tip} W={W} />
      {kd && <p className="note">The line: a kernel density, as Stata’s kdensity draws it (Epanechnikov, its default bandwidth {Number(kd.h.toPrecision(3)).toLocaleString()}), scaled to the bars.</p>}
    </div>
  );
}

function Scatter({ d }: { d: Exploration }) {
  const sid = useId();
  const box = useRef<HTMLDivElement>(null);
  const W = useWidth(box);
  const [on, setOn] = useState<ExplorePair | null>(null);
  const pairs = d.pairs ?? [];
  const H = Math.min(420, Math.max(240, W * 0.62));
  if (!pairs.length) return <p className="note">No {d.units} have both values.</p>;
  // A loop, not Math.min(...xs): a spread of tens of thousands of hexagons overflows the call stack.
  const range = (f: (p: ExplorePair) => number): [number, number] =>
    pairs.reduce<[number, number]>(([lo, hi], p) => [Math.min(lo, f(p)), Math.max(hi, f(p))], [Infinity, -Infinity]);
  const pad = ([lo, hi]: [number, number]): [number, number] => { const m = (hi - lo || 1) * 0.04; return [lo - m, hi + m]; };
  const [x0, x1] = pad(range((p) => p.x));
  const bins = d.binned ?? [], lw = d.lowess ?? [];
  const [y0, y1] = pad([...bins, ...lw].reduce<[number, number]>(([lo, hi], b) => [Math.min(lo, b.y), Math.max(hi, b.y)], range((p) => p.y)));
  const sx = (v: number) => L + ((v - x0) / (x1 - x0)) * (W - L - R);
  const sy = (v: number) => T + (1 - (v - y0) / (y1 - y0)) * (H - T - B);
  const xt = ticks(x0, x1, W < 520 ? 4 : 6).filter((t) => t >= x0 && t <= x1);
  const yt = ticks(y0, y1, 5).filter((t) => t >= y0 && t <= y1);
  const r = pairs.length > 2000 ? 2.5 : 4;
  const xn = termName(d.x.label, d.x.tf), yn = termName(d.y!.label, d.y!.tf);
  // The nearest unit within 16px of the pointer (a scan: a few thousand units at most).
  const find = (e: PointerEvent) => {
    const b = box.current!.getBoundingClientRect();
    const px = e.clientX - b.left, py = e.clientY - b.top;
    let best: ExplorePair | null = null, bd = 16 * 16;
    for (const p of pairs) {
      const dd = (sx(p.x) - px) ** 2 + (sy(p.y) - py) ** 2;
      if (dd < bd) { bd = dd; best = p; }
    }
    setOn(best);
  };
  return (
    <div className="ex-plot" ref={box} onPointerMove={find} onPointerDown={find} onPointerLeave={() => setOn(null)}>
      {W > 0 && (
        <svg width={W} height={H} role="img" aria-labelledby={`${sid}t ${sid}d`}>
          <title id={`${sid}t`}>{`${yn} against ${xn}, ${count(pairs.length)} ${d.units}`}</title>
          <desc id={`${sid}d`}>{`Each dot is one of the ${d.units}. ${d.r == null ? "" : `Pearson's r is ${fn(d.r, 2)}. `}Every pair is in the CSV below.`}</desc>
          <g className="ex-axis">
            {yt.map((t) => <g key={`y${t}`}><line x1={L} x2={W - R} y1={sy(t)} y2={sy(t)} /><text x={L - 6} y={sy(t) + 4} textAnchor="end">{tick(t, Math.max(Math.abs(y0), Math.abs(y1)))}</text></g>)}
            {xt.map((t) => <text key={`x${t}`} x={sx(t)} y={H - B + 16} textAnchor="middle">{tick(t, Math.max(Math.abs(x0), Math.abs(x1)))}</text>)}
            <text className="ex-axis-name" x={L + (W - L - R) / 2} y={H - 4} textAnchor="middle">{xn}</text>
            <text className="ex-axis-name" x={12} y={T + 2} transform={`rotate(-90 12 ${T + 2})`} textAnchor="end">{yn}</text>
          </g>
          <g className={`ex-dots${bins.length ? " ex-faint" : ""}`}>
            {pairs.map((p) => <circle key={p.id} cx={sx(p.x)} cy={sy(p.y)} r={r} />)}
          </g>
          <g>{bins.map((b) => <rect key={b.lo} className="ex-bin" x={sx(b.x) - 5} y={sy(b.y) - 5} width={10} height={10}
            transform={`rotate(45 ${sx(b.x)} ${sy(b.y)})`} />)}</g>
          {lw.length > 1 && <polyline className="ex-density" points={lw.map((p) => `${sx(p.x)},${sy(p.y)}`).join(" ")} />}
          {on && <circle className="ex-on-dot" cx={sx(on.x)} cy={sy(on.y)} r={r + 2} />}
        </svg>
      )}
      <TipBox tip={on && { left: sx(on.x), top: sy(on.y) - r - 6, lines: [on.name, `${xn}: ${fn(on.x)}`, `${yn}: ${fn(on.y)}`] }} W={W} />
    </div>
  );
}
