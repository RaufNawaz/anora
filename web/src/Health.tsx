// Dataset health on each dataset's card in Data (PLAN_1_0 0.3; GET /api/datasets/health, src/anora/ingest/health.py):
// what Anora already records about a dataset, counted and never judged: its keys by verdict, its checks by result,
// the columns marked modelled (with the method saying how) and those that say neither, and the logged tests that read
// it, naming those whose data changed since they ran (a codebook edit counts: the recipe is the record). Ids and
// counts only, never a value.
import { useCallback, useEffect, useState } from "react";
import { apiUrl, get, type Dataset } from "./api";
import { count, plural } from "./format";

/** One dataset's health; {key, error} when its recipe or checks cannot be read. */
export interface DatasetHealth {
  key: string;
  error?: string;
  kind?: string;
  layer?: boolean;
  retired?: boolean;
  keys?: { rows: number; exact: number; confirmed: number; left_out: number; to_decide: number } | null;
  checks?: { pass: number; warn: number; fail: number } | null;
  modelled?: { column: string; method: string }[];
  measured?: string[];
  not_stated?: string[];
  tests?: number;
  /** The ids of the tests that read it whose data changed since; null when that cannot be worked out. */
  stale?: (string | number)[] | null;
}
export interface Health { datasets: DatasetHealth[]; stale_error: string | null }

export const healthApi = { get: () => get<Health>(apiUrl("/api/datasets/health")) };

/** The health, asked again whenever the datasets change (an import, a codebook edit, a discard). */
export function useHealth(datasets: Dataset[] | null) {
  const [health, setHealth] = useState<Health | null>(null);
  const load = useCallback(() => {
    healthApi.get().then(setHealth).catch(() => setHealth(null));
  }, []);
  useEffect(() => {
    if (datasets) load();
  }, [datasets, load]);
  return health;
}

/** A dataset's health as facts, each [its class, its words]: the card lists them, the Study home joins them in a line. */
export function healthItems(h: DatasetHealth, staleError: string | null): [string, string][] {
  const k = h.keys, c = h.checks, tests = h.tests ?? 0;
  const items: [string, string][] = [];
  if (k) items.push(["keys", `Keys: ${count(k.exact)} exact, ${count(k.confirmed)} confirmed, ${count(k.left_out)} left out, ${count(k.to_decide)} to decide (of ${count(k.rows)})`]);
  items.push(["checks", c ? `Checks: ${count(c.pass)} pass, ${count(c.warn)} warn, ${count(c.fail)} FAIL` : "Checks: not run yet (not imported)"]);
  if (h.modelled?.length) items.push(["modelled", `Modelled: ${h.modelled.map((m) => (m.method ? `${m.column} (${m.method})` : m.column)).join("; ")}`]);
  if (h.measured?.length) items.push(["measured", `Measured, not modelled: ${h.measured.join(", ")}`]);
  if (h.not_stated?.length) items.push(["not-stated", `Not stated whether modelled: ${h.not_stated.join(", ")}`]);
  const stale = h.stale;
  items.push(["tests", !tests ? "No logged test read it"
    : stale === null || stale === undefined ? `${plural(tests, "logged test")} read it; ${staleError ?? "which tests are stale cannot be worked out"}`
      : stale.length ? `${plural(tests, "logged test")} read it; ${count(stale.length)} ran on data changed since: ${stale.join(", ")}`
        : `${plural(tests, "logged test")} read it; none ran on data changed since`]);
  return items;
}

/** The card's health: one short line per fact. */
export function HealthLine(props: { health: DatasetHealth | undefined; staleError: string | null }) {
  const h = props.health;
  if (!h) return null;
  if (h.error) return <p className="note health-error">Health cannot be read: {h.error}</p>;
  const items = healthItems(h, props.staleError), stale = h.stale;
  return (
    <ul className="plain-list health" aria-label={`Health of ${h.key}`}>
      {items.map(([cls, text]) => <li key={cls} className={`health-${cls}${cls === "tests" && stale?.length ? " is-stale" : ""}`}>{text}</li>)}
    </ul>
  );
}
