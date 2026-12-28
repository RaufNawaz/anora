// The updater (PLAN_1_0 P6; decision 15, "Never unasked; asked once, off by default"; src/anora/updates.py,
// src/anora/server/update_routes.py). Settings, About: this version, "Check for updates" and its answer inline, and the
// automatic check, on or off. The map's status line: the one question about the automatic check, on a launch a whole
// day or more after Anora was first opened here (the server says when: never in the first session), gone for good after Yes or
// No; and, when the automatic check is on and found a newer version, a small note with its release page, which the
// person can hide. Nothing is downloaded or installed: door A updates as the manual's Install page says, and the
// desktop app (door B, which the server names as "door": "desktop") is shown the same link, opened in the system's
// browser, and told to install the new desktop app from it, never the uv command; there is no Tauri updater, since it
// needs signed builds and signing is not decided (decision 8).
import { useEffect, useState } from "react";
import { X } from "lucide-react";
import { apiUrl, request, WRITE_TOKEN } from "./api";

export interface UpdateState { auto: "ask" | "on" | "off"; ask: boolean; due: boolean; current: string; host: string | null; off: string | null; door: "desktop" | "package" }
export type UpdateCheck =
  | { checked: true; current: string; latest: string; newer: boolean; url: string; published: string | null; host: string; t: string }
  | { checked: false; next: string };

const W = { "X-Anora": WRITE_TOKEN, "Content-Type": "application/json" };

export const updatesApi = {
  state: () => request<UpdateState>("GET", apiUrl("/api/updates")),
  setAuto: (auto: "on" | "off", from: "question" | "settings") =>
    request<UpdateState>("PUT", apiUrl("/api/updates"), { headers: W, body: JSON.stringify({ auto, from }) }, null),
  // The server gives the whole answer at most 10 s (updates.TIMEOUT_S); this limit is a little above it.
  check: (auto: boolean) => request<UpdateCheck>("POST", apiUrl("/api/updates/check"), { headers: W, body: JSON.stringify({ auto }) }, 20_000),
};

/** How to move to the new version: the manual's Install page for door A, the new desktop app for door B. */
function how(door: UpdateState["door"] | undefined): string {
  return door === "desktop"
    ? "To update, install the new release's desktop app from the release page; your projects are not touched."
    : "To update, download its files from the release page, run uv tool uninstall anora, then install them as the manual's Install page says; your projects are not touched.";
}

/** The answer of a check, in words. */
function said(c: Extract<UpdateCheck, { checked: true }>): string {
  const when = c.published ? `, published ${c.published}` : "";
  return c.newer ? `Anora ${c.latest} is out${when}; this is ${c.current}.` : `This is the latest version: ${c.current} (the newest release is ${c.latest}${when}).`;
}

/** <UpdatesLine>: the question, or the note of a newer version, in the map's status line. */
export function UpdatesLine(props: { announce: (text: string) => void }) {
  const [st, setSt] = useState<UpdateState | null>(null);
  const [found, setFound] = useState<Extract<UpdateCheck, { checked: true }> | null>(null);
  const [problem, setProblem] = useState<string | null>(null);

  useEffect(() => {
    let live = true;
    updatesApi.state().then((s) => {
      if (!live) return;
      setSt(s);
      // The automatic check, only when the person turned it on and the server says a day has passed since the last.
      if (s.due) updatesApi.check(true).then((c) => { if (live && c.checked && c.newer) setFound(c); }, () => {});
    }, () => {});
    return () => { live = false; };
  }, []);

  async function answer(auto: "on" | "off") {
    try {
      setSt(await updatesApi.setAuto(auto, "question"));
      props.announce(auto === "on" ? "Anora will check for a newer version once a day. Settings, About turns it off."
        : "Anora will not check for updates by itself. Settings, About has Check for updates.");
    } catch (e) {
      setProblem(`Your answer could not be kept: ${(e as Error).message}.`);
    }
  }

  if (found) {
    return (
      <span className="pill updates-line" role="status">Anora {found.latest} is out (this is {found.current}).{" "}
        <a className="link" href={found.url} target="_blank" rel="noopener noreferrer">The release page</a>. {how(st?.door)}
        <button type="button" className="icon-btn" aria-label="Hide this note" title="Hide this note" onClick={() => setFound(null)}><X size={14} /></button>
      </span>
    );
  }
  if (!st?.ask) return null;
  return (
    <span className="pill updates-line updates-ask" role="group" aria-label="Check for updates by itself?">
      Check once a day for a newer Anora? It asks {st.host} for the latest version&apos;s number and sends nothing of
      yours; each check is a line in the network ledger. Off until you say yes; Settings, About changes it.
      <button type="button" className="btn btn-small" onClick={() => void answer("on")}>Yes, once a day</button>
      <button type="button" className="btn btn-small" onClick={() => void answer("off")}>No</button>
      {problem && <span className="settings-warn" role="alert"> {problem}</span>}
    </span>
  );
}

/** <UpdatesAbout>: Settings, About's part: the version, Check for updates and the automatic check. */
export function UpdatesAbout(props: { announce: (text: string) => void }) {
  const [st, setSt] = useState<UpdateState | null | undefined>(undefined);
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<Extract<UpdateCheck, { checked: true }> | null>(null);
  const [problem, setProblem] = useState<string | null>(null);

  useEffect(() => {
    updatesApi.state().then(setSt, () => setSt(null));
  }, []);

  async function check() {
    setBusy(true);
    setProblem(null);
    setResult(null);
    try {
      const c = await updatesApi.check(false);
      if (c.checked) {
        setResult(c);
        props.announce(said(c));
      }
    } catch (e) {
      const text = `No answer about updates: ${(e as Error).message}.`;
      setProblem(text);
      props.announce(text);
    } finally {
      setBusy(false);
    }
  }

  async function auto(value: "on" | "off") {
    try {
      setSt(await updatesApi.setAuto(value, "settings"));
    } catch (e) {
      setProblem(`The choice could not be kept: ${(e as Error).message}.`);
    }
  }

  if (st === undefined) return null;
  if (st === null) return <p className="note">This server does not check for updates.</p>;
  return (
    <div className="updates-about">
      <p className="note">This is Anora {st.current}. {st.off ? `Checking for updates is not available: ${st.off}.`
        : `Check for updates asks ${st.host} for the latest release's version number, only when pressed; it sends nothing of yours, downloads nothing, and each check is a line in the network ledger.`}</p>
      {!st.off && (
        <>
          <div className="settings-buttons">
            <button type="button" className="btn" disabled={busy} onClick={() => void check()}>
              {busy ? "Checking…" : "Check for updates"}</button>
          </div>
          {result && (
            <p className="note updates-result" role="status">{said(result)}{result.newer && <>{" "}
              <a className="link" href={result.url} target="_blank" rel="noopener noreferrer">The release page</a>. {how(st.door)}</>}</p>
          )}
          {problem && <p className="settings-warn updates-result" role="alert">{problem}</p>}
          <div className="settings-row">
            <span id="settings-updates-auto" className="settings-name">Check by itself</span>
            <div className="settings-seg" role="radiogroup" aria-labelledby="settings-updates-auto">
              {(["on", "off"] as const).map((v) => (
                <label key={v}>
                  <input type="radio" name="settings-updates-auto" value={v} checked={st.auto === v}
                    onChange={() => void auto(v)} />
                  {v === "on" ? "Once a day" : "Off"}
                </label>
              ))}
            </div>
            <p className="note">{st.auto === "ask" ? "Off: you have not been asked yet. " : ""}Once a day, when Anora opens,
              it asks {st.host} the same question and shows a note only when a newer version is out.</p>
          </div>
        </>
      )}
    </div>
  );
}
