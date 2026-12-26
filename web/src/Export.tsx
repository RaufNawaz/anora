// The replication package (src/anora/export): what a package holds and what it leaves out, each with
// the server's reason, then the package built as a zip under build/exports/ and offered for
// download. The server decides everything here; this sheet shows its manifest as written.
import { useEffect, useRef, useState, type CSSProperties, type Ref } from "react";
import { Download, Package } from "lucide-react";
import { api, apiUrl, type Exported, type Manifest } from "./api";
import { capitalise, count } from "./format";
import { Failure, Sheet, SheetHead, Skeleton, type SheetSize } from "./Panels";
import { toast } from "./Toasts";

/** The replication package sheet: the manifest (GET /api/export/manifest), then the zip built (POST /api/export). */
export function ExportSheet(props: { titleRef: Ref<HTMLHeadingElement>; size?: SheetSize; onClose: () => void; announce: (t: string) => void }) {
  const [man, setMan] = useState<Manifest | null>(null);
  const [manError, setManError] = useState<string | null>(null);
  const [building, setBuilding] = useState(false);
  const [built, setBuilt] = useState<Exported | null>(null);
  const [error, setError] = useState<string | null>(null);
  const alive = useRef(true);
  useEffect(() => () => {
    alive.current = false;
  }, []);
  const load = () => {
    setManError(null);
    api.manifest().then(setMan).catch((e) => setManError((e as Error).message));
  };
  useEffect(load, []);

  async function build() {
    setError(null);
    setBuilding(true);
    props.announce("Building the replication package.");
    try {
      const r = await api.exportPackage();
      if (!alive.current) return;
      setBuilt(r);
      setMan((m) => (m ? { ...m, included: r.included, excluded: r.excluded } : m));
      props.announce(`The replication package is built: ${count(r.included.length)} files. Its download link is in the sheet.`);
      toast(`Replication package built: ${r.name}.zip`);
    } catch (e) {
      if (!alive.current) return;
      setError(capitalise((e as Error).message));
      toast("The replication package was not built", false);
    } finally {
      if (alive.current) setBuilding(false);
    }
  }

  const name = man?.project.country_name ?? man?.project.country;
  return (
    <Sheet className="export-sheet" labelledBy="export-title" busy={(!man && !manError) || building} size={props.size}
      head={<SheetHead kicker={name ? `${name}: replication package` : "Replication package"} title="Export" titleId="export-title"
        titleRef={props.titleRef} closeLabel="Close the export sheet" onClose={props.onClose} size={props.size} what="export sheet" />}>
      {manError ? <Failure text={`What the package would hold could not be read: ${manError}`} onRetry={load} />
        : !man ? <><p className="visually-hidden">Reading what the package would hold.</p><Skeleton rows={6} /></> : (
          <div className="export-body">
            <p className="note">One folder that reproduces every logged estimate without Anora: the data matched to units,
              the code of each test in Stata, R and Python, the log with its Benjamini–Hochberg p, and a README in the AEA
              template's sections. Written as a zip under the project's build/exports/.</p>
            <div className="cj-actions">
              <button type="button" className="btn btn-primary export-build" disabled={building} onClick={() => void build()}>
                <Package size={15} aria-hidden="true" /> {building ? "Building the package…" : built ? "Build it again" : "Build the package"}</button>
              {built && !building && (
                <a className="btn export-download" href={apiUrl(built.download)} download><Download size={15} aria-hidden="true" /> Download {built.name}.zip</a>
              )}
            </div>
            <div role="status" aria-live="polite">
              {building && <><div className="progress" aria-hidden="true" /><p className="note">Writing the files and the zip; this takes a moment with many tests.</p></>}
              {built && !building && <p className="export-done">Built {built.name}: {count(built.included.length)} files in the zip.</p>}
            </div>
            {error && <Failure text={error} />}

            <section className="export-part" aria-labelledby="export-in">
              <h3 id="export-in">What goes in <span className="num muted">{count(man.included.length)}</span></h3>
              <ul className="export-list">
                {man.included.map((x, i) => (
                  <li key={x.path} style={{ "--i": Math.min(i, 20) } as CSSProperties}><code>{x.path}</code><span>{x.what}</span></li>
                ))}
              </ul>
            </section>
            <section className="export-part" aria-labelledby="export-out">
              <h3 id="export-out">What is left out, and why <span className="num muted">{count(man.excluded.length)}</span></h3>
              {man.excluded.length ? (
                <ul className="export-list export-out">
                  {man.excluded.map((x, i) => <li key={`${x.what}-${i}`}><span className="export-what">{capitalise(x.what)}</span><span>{x.why}</span></li>)}
                </ul>
              ) : <p className="note">Nothing.</p>}
            </section>
          </div>
        )}
    </Sheet>
  );
}
