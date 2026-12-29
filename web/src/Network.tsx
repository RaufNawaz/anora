// Settings' Network group (PLAN_1_0 0.3, decision 11): "What left this machine", the network ledger
// (src/anora/ledger.py, GET /api/ledger): what the page may reach besides Anora, the programs that may use the
// network on their own, and every request Anora made or permitted, newest first, with host, time, bytes and the action.
import { useEffect, useState } from "react";
import { ledgerApi, type Ledger, type LedgerLine } from "./ledger";
import { plural } from "./format";

const SHOWN = 50;
const WHAT: Record<LedgerLine["kind"], string> = {
  request: "Request", page: "Page", blocked: "Blocked", grant: "Permission", may: "May use the network", install: "R install",
};

function bytes(l: LedgerLine): string {
  if (l.kind === "grant") return l.on ? "permitted" : "withdrawn";
  const parts = [];
  if (l.n !== undefined) parts.push(plural(l.n, "request"));
  if (l.sent) parts.push(`${l.sent.toLocaleString()} B sent`);
  if (l.received !== undefined) parts.push(`${l.received.toLocaleString()} B received`);
  else if (l.kind === "page") parts.push("size not shown to the page");
  if (l.status !== undefined) parts.push(`HTTP ${l.status}`);
  if (l.error) parts.push(l.status !== undefined ? `broke off (${l.error})` : `no answer (${l.error})`);
  return parts.join(", ");
}

/** <NetworkGroup>: the group as Settings shows it. */
export function NetworkGroup() {
  const [ledger, setLedger] = useState<Ledger | null | undefined>(undefined);
  const [all, setAll] = useState(false);
  const read = () => ledgerApi.read().then(setLedger, () => setLedger(null));
  useEffect(() => {
    void read();
  }, []);
  const lines = ledger?.lines ?? [];
  return (
    <section className="settings-group" aria-labelledby="settings-network">
      <h3 id="settings-network">Network: what left this machine</h3>
      {ledger === undefined ? <p className="note">Reading the ledger…</p> : ledger === null ? <p className="note">This server keeps no ledger.</p> : (
        <>
          <ul className="settings-ledger-facts">
            {Object.entries(ledger.opt_ins).map(([k, o]) => (
              <li key={k}>{o.label} ({o.hosts.join(", ")}): {o.on ? "permitted, by your choice in Basemap. " : "not permitted. "}{o.why}</li>
            ))}
            <li>Stata and R may use the network when Anora reruns a test in them (an update, a package, a profile's code);
              Anora cannot see their requests, so each rerun is listed as one that may.{" "}
              {ledger.may.filter((m) => m.found).map((m) => m.program).join(" and ") || "Neither"} found here.</li>
            <li>Anora installs an R package only after you say yes, and lists the install here.</li>
          </ul>
          <p className="note">Every request Anora made or permitted: the host, never the address&apos;s path or anything of a
            project. Kept on this computer in {ledger.path}, outside every project.</p>
          {lines.length === 0 ? <p className="note">Nothing yet: Anora has asked no other computer for anything.</p> : (
            <div className="settings-ledger-wrap" tabIndex={0} role="region" aria-label="The network ledger">
              <table className="settings-ledger">
                <thead><tr><th scope="col">Time (UTC)</th><th scope="col">What</th><th scope="col">Host</th>
                  <th scope="col">Size</th><th scope="col">Caused by</th></tr></thead>
                <tbody>
                  {(all ? lines : lines.slice(0, SHOWN)).map((l, i) => (
                    <tr key={`${l.t}-${i}`}>
                      <td>{l.t.replace("T", " ").replace("Z", "")}</td><td>{WHAT[l.kind] ?? l.kind}</td>
                      <td>{l.host ?? "—"}{l.method ? ` (${l.method})` : ""}</td><td>{bytes(l)}</td><td>{l.action}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
          <div className="settings-buttons">
            <button type="button" className="btn btn-small" onClick={() => void read()}>Read it again</button>
            {lines.length > SHOWN && !all && (
              <button type="button" className="btn btn-small" onClick={() => setAll(true)}>Show all {lines.length}</button>
            )}
          </div>
        </>
      )}
    </section>
  );
}
