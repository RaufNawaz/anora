// Removing data on a dataset's card in Data (Rauf's ruling on decision 5, 26 December 2026): an import no logged
// test used is discarded with one button, its files moved to build/discarded/<date>/ (DELETE /api/datasets/{key}),
// and listed below the datasets with Undo (POST .../restore), which puts every file back as it was; a dataset a
// logged test used (a hidden one counts), a planned test names or another dataset needs is retired instead
// (POST .../retire): hidden from the pickers, every file kept, so the log still verifies and its tests re-run.
// Each card offers the one that fits and says in one line why the other is not offered (src/anora/ingest/remove.py).
import { useCallback, useEffect, useState } from "react";
import { apiUrl, get, request, send, WRITE_TOKEN, type Dataset } from "./api";
import { plural } from "./format";

/** A row of recipes/retired.tsv. */
export interface Retired { key: string; retired: string; by: string }
/** What holds a dataset (GET /api/datasets/usage): ids and keys only, never a value. */
export interface Use {
  tests: { id: string | number; hidden: boolean; via: string | null }[];
  planned: string[]; needed_by: string[]; made_from: string[]; retired: Retired | null;
  /** Why the build graph cannot be read (then discard is refused); null when it can. */
  graph_error: string | null;
  /** Why it cannot be discarded; null: it can. */
  discard: string | null;
}
/** A discard Undo can put back: build/discarded/<date>/<key>/manifest.json. */
export interface Discard { key: string; discarded: string; by: string; folder: string; files: { path: string; sha256: string }[] }
export interface Usage { datasets: Record<string, Use>; discarded: Discard[] }

const route = (key: string) => apiUrl(`/api/datasets/${encodeURIComponent(key)}`);

export const removeApi = {
  usage: () => get<Usage>(apiUrl("/api/datasets/usage")),
  discard: (key: string) => request<Discard>("DELETE", route(key), { headers: { "X-Anora": WRITE_TOKEN } }, null),
  retire: (key: string) => send<Retired>("POST", `${route(key)}/retire`),
  /** Un-retire, or put a discard back: the one in `folder` (a row of the Discarded list), else the latest. */
  restore: (key: string, folder?: string) =>
    send<{ restored: "retired" | "discarded" }>("POST", `${route(key)}/restore${folder ? `?folder=${encodeURIComponent(folder)}` : ""}`),
};

/** The usage, asked again whenever the datasets change (a discard, a retire, an import). */
export function useUsage(datasets: Dataset[] | null) {
  const [use, setUse] = useState<Usage | null>(null);
  const load = useCallback(() => {
    removeApi.usage().then(setUse).catch(() => setUse(null));
  }, []);
  useEffect(() => {
    if (datasets) load();
  }, [datasets, load]);
  return use;
}

/** "rauf-3, rauf-5 (hidden)": the tests that used a dataset. */
function testsText(u: Use): string {
  return u.tests.map((t) => `${t.id}${t.hidden ? " (hidden)" : ""}`).join(", ");
}

/** The card's part: Discard or Retire (or Un-retire), with the one line saying why the other is not offered. */
export function Removal(props: {
  dataset: Dataset; use: Use | undefined; busy: boolean;
  run: (what: string, fn: () => Promise<unknown>) => Promise<unknown>;
  /** After a change: list the datasets again (and with them the usage). */
  onChanged: (said: string) => void;
}) {
  const d = props.dataset, u = props.use;
  const key = d.key;
  if (d.retired) {
    return (
      <div className="removal">
        <p className="note">Retired {d.retired.retired.slice(0, 10)}{d.retired.by ? ` by ${d.retired.by}` : ""}: hidden
          from the pickers (outcome, explanatory, map, Explore, formula), never deleted, so the log still verifies
          {u?.tests.length ? ` and the ${u.tests.length === 1 ? "test" : plural(u.tests.length, "test")} that used it (${testsText(u)}) can be re-run` : ""}.</p>
        <button type="button" className="btn btn-small" disabled={props.busy}
          onClick={() => void props.run(`Un-retiring ${key}`, () => removeApi.restore(key)).then((r) => r && props.onChanged(`${key} un-retired: offered in the pickers again.`))}>
          Un-retire {key}</button>
      </div>
    );
  }
  if (!u) return null;
  if (u.discard === null) {
    return (
      <div className="removal">
        <button type="button" className="btn btn-small" disabled={props.busy}
          onClick={() => void props.run(`Discarding ${key}`, () => removeApi.discard(key)).then((r) => r && props.onChanged(`${key} discarded: its files moved to ${(r as Discard).folder}. Undo puts them back.`))}>
          Discard {key}</button>
        <p className="note">Retire is not offered: no logged test used it, so it can be discarded and put back with Undo.</p>
      </div>
    );
  }
  return (
    <div className="removal">
      <button type="button" className="btn btn-small" disabled={props.busy}
        onClick={() => void props.run(`Retiring ${key}`, () => removeApi.retire(key)).then((r) => r && props.onChanged(`${key} retired: hidden from the pickers, kept.`))}>
        Retire {key}</button>
      <p className="note">Discard is not offered: {u.discard}, so it is kept for the log; retiring hides it from the pickers.</p>
    </div>
  );
}

/** The discards Undo can put back, latest first. */
export function Discarded(props: {
  list: Discard[] | undefined; busy: boolean;
  run: (what: string, fn: () => Promise<unknown>) => Promise<unknown>;
  onChanged: (said: string) => void;
}) {
  if (!props.list?.length) return null;
  return (
    <section className="discarded" aria-labelledby="discarded-title">
      <h3 id="discarded-title">Discarded</h3>
      <ul className="plain-list">
        {props.list.map((x) => (
          <li key={x.folder}>
            <span>{x.key}, {x.discarded.slice(0, 10)}: {plural(x.files.length, "file")} in <code>{x.folder}</code></span>{" "}
            <button type="button" className="btn btn-small" disabled={props.busy} aria-label={`Undo: put ${x.key} back`}
              onClick={() => void props.run(`Putting ${x.key} back`, () => removeApi.restore(x.key, x.folder)).then((r) => r && props.onChanged(`${x.key} put back as it was.`))}>
              Undo</button>
          </li>
        ))}
      </ul>
    </section>
  );
}
