// The Study home (docs/VISION_1_0.md, "Study home"; docs/SPEC_NAVIGATION.md section 10): where Data opens once the
// project has a dataset. Every fact is read from a route that already says it, and none is judged: the frame (its
// source, licence, whether it may travel, its checks: GET /api/project and /api/checks), each dataset's health line
// (GET /api/datasets/health, Health.tsx), the analysis log's count and latest tests with a link to it (GET
// /api/analyses; the Log is not copied), the tests that ran on data changed since (the health's stale ids), the chain
// badge (ChainBadge.tsx) and the backup line (GET /api/backup). A project with no dataset opens on Add data instead.
import { useEffect, useState } from "react";
import { api, type Analyses, type Backup, type CheckRow, type Dataset, type Project, type TestId } from "./api";
import ChainBadge from "./ChainBadge";
import { capitalise, count, plural } from "./format";
import { healthItems, useHealth, type Health } from "./Health";
import { Skeleton } from "./Panels";

const PROVIDER_LABEL: Record<string, string> = { gadm: "GADM", ocha: "OCHA COD-AB", local: "local files" };
/** How many of the latest tests the Study home names; the rest are in the Log. */
const LATEST = 3;

/** A route's answer, or why it could not be had. */
type Read<T> = { ok: T } | { error: string } | null;

function useRead<T>(fetch: () => Promise<T>, rev: unknown = 0): Read<T> {
  const [r, setR] = useState<Read<T>>(null);
  useEffect(() => {
    let live = true;
    fetch().then((ok) => live && setR({ ok }), (e) => live && setR({ error: e instanceof Error ? e.message : String(e) }));
    return () => {
      live = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [rev]);
  return r;
}

/** Whether the boundaries may travel, as the project records it (anora.toml's redistributable; GADM's is always false). */
function travel(p: Project): string {
  const b = p.boundaries;
  if (!b) return "Not recorded: this is a bare frame folder, with no anora.toml.";
  if (b.redistributable) return "Yes: the project records these boundaries as redistributable, so they may be shared on the licence's terms.";
  if (p.provider === "gadm") return "No: GADM's boundaries may not be shared. They are fetched on this computer and kept under build/, never committed.";
  return "No: the project records these boundaries as not redistributable, so they may not be shared; keep them out of git.";
}

/** The frame: where its boundaries come from, their licence, whether they may travel, and its checks counted. */
function Frame(props: { project: Read<Project>; checks: Read<CheckRow[]> }) {
  const p = props.project;
  if (!p) return <Skeleton rows={2} />;
  if ("error" in p) return <p className="note">The frame's facts cannot be read: {p.error}</p>;
  const pr = p.ok, b = pr.boundaries;
  const publishers = [...new Set((b?.sources ?? []).map((s) => s.publisher).filter(Boolean))];
  const files = b?.sources.length ?? 0;
  const c = props.checks;
  const n = (r: string) => (c && "ok" in c ? c.ok.filter((x) => x.result === r).length : 0);
  return (
    <dl className="facts study-frame">
      <div><dt>Source</dt><dd>{PROVIDER_LABEL[pr.provider] ?? pr.provider}{pr.version ? ` ${pr.version}` : ""}
        {publishers.length ? `, published by ${publishers.join(", ")}` : ""}
        {files ? `; ${plural(files, "file")} pinned by SHA-256 (sources.tsv)` : ""}</dd></div>
      <div><dt>Licence</dt><dd>{b?.licence ? b.licence : "Not recorded in anora.toml"}</dd></div>
      <div><dt>May it travel?</dt><dd>{travel(pr)}</dd></div>
      <div><dt>Checks</dt><dd className="study-checks">{!c ? "Reading the checks…" : "error" in c ? `The checks cannot be read: ${c.error}`
        : `${count(n("pass"))} pass, ${count(n("warn"))} warn, ${count(n("FAIL"))} FAIL (the checks chip lists them)`}</dd></div>
    </dl>
  );
}

/** The tests that ran on data changed since, each with the datasets it reads that say so. */
function Stale(props: { health: Health | null }) {
  const h = props.health;
  if (!h) return null;
  if (h.stale_error) return <p className="note study-stale">{capitalise(h.stale_error)}.</p>;
  const by = new Map<string, { id: TestId; keys: string[] }>();
  for (const d of h.datasets) {
    for (const id of d.stale ?? []) {
      const e = by.get(String(id)) ?? { id, keys: [] };
      e.keys.push(d.key);
      by.set(String(id), e);
    }
  }
  if (!h.datasets.some((d) => (d.tests ?? 0) > 0)) return <p className="note study-stale">No logged test reads a dataset yet.</p>;
  if (!by.size) return <p className="note study-stale">Logged tests: none ran on data changed since.</p>;
  return (
    <ul className="plain-list study-stale is-stale" aria-label="Tests run on data changed since">
      {[...by.values()].map((e) => <li key={String(e.id)}>Test {e.id} ran on data changed since (it reads {e.keys.join(", ")}).</li>)}
    </ul>
  );
}

/** The log: how many tests, the latest few by id and statement, a link to it, and the chain badge. */
function LogLine(props: { log: Read<Analyses>; announce: (t: string) => void; onLog: () => void }) {
  const l = props.log;
  const shown = l && "ok" in l ? l.ok.entries.filter((e) => !e.cleared) : [];
  const latest = shown.slice(-LATEST).reverse();
  return (
    <div className="study-log">
      <p className="note">{!l ? "Reading the log…" : "error" in l ? `The log cannot be read: ${l.error}`
        : !l.ok.entries.length ? "No test logged yet."
          : `${plural(l.ok.entries.length, "test")} logged${l.ok.hidden ? `, ${count(l.ok.hidden)} hidden from the list` : ""}.`}</p>
      {latest.length > 0 && (
        <ul className="plain-list study-latest" aria-label="The latest tests">
          {latest.map((e) => <li key={String(e.id)}><span className="num">{e.id}</span> {e.statement || "(no statement)"}</li>)}
        </ul>
      )}
      <div className="study-log-actions">
        <button type="button" className="btn btn-small" onClick={props.onLog}>Open the analysis log</button>
        <ChainBadge rev={l && "ok" in l ? l.ok.entries.length : 0} announce={props.announce} />
      </div>
    </div>
  );
}

/** The Study home's backup line (GET /api/backup; docs/VISION_1_0.md, Study home): back up this folder, git holds the
 * recipes, not the data, and when git last committed it, then the manual's Backups page (served at manual/, relative to
 * the page, so under /p/<id>/ too). Nothing is shown while it is read or when it cannot be. */
function BackupLine() {
  const b = useRead<Backup>(api.backup);
  return b && "ok" in b ? (
    <>
      <p className="note backup-line">{b.ok.text}</p>
      <p className="note"><a className="link backup-manual" href="manual/backups/" target="_blank" rel="noopener">The manual's Backups page</a></p>
    </>
  ) : null;
}

export function StudyHome(props: { datasets: Dataset[]; announce: (t: string) => void; onLog: () => void }) {
  const project = useRead(api.project);
  const checks = useRead(api.checks);
  const log = useRead(api.analyses, props.datasets);
  const health = useHealth(props.datasets);
  return (
    <div className="study-home">
      <section aria-labelledby="study-frame-title">
        <h3 id="study-frame-title">The frame</h3>
        <Frame project={project} checks={checks} />
      </section>
      <section aria-labelledby="study-health-title">
        <h3 id="study-health-title">Datasets <span className="count num">{count(props.datasets.length)}</span></h3>
        {!health ? <Skeleton rows={2} /> : (
          <ul className="plain-list study-health">
            {health.datasets.map((h) => (
              <li key={h.key} data-key={h.key}>
                <strong>{h.key}</strong>{h.retired ? " (retired)" : ""}: {h.error ? `health cannot be read: ${h.error}`
                  : healthItems(h, health.stale_error).map(([, t]) => t).join("; ")}
              </li>
            ))}
          </ul>
        )}
        <Stale health={health} />
      </section>
      <section aria-labelledby="study-log-title">
        <h3 id="study-log-title">The analysis log</h3>
        <LogLine log={log} announce={props.announce} onLog={props.onLog} />
      </section>
      <section aria-labelledby="study-backup-title">
        <h3 id="study-backup-title">Backups</h3>
        <BackupLine />
      </section>
    </div>
  );
}
