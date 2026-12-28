// The Settings section (docs/SPEC_SETTINGS.md), at the foot of the rail under AI: how the app looks, the
// layout, the person's own CSS with the names to write it against (shut under "Advanced: your CSS" until asked,
// PLAN_1_0 0.4), and resets and a file to carry it
// all to another computer. The settings are the person's, in the settings folder (settingsStore.ts), never the project's; every
// control changes the page at once. In safe mode (?safe) the controls still save, and nothing but the
// theme is applied, so a CSS rule that hid the way back can be undone here.
import { lazy, Suspense, useEffect, useRef, useState } from "react";
import { Sheet, SheetHead, Skeleton, type SheetSize } from "./Panels";
import {
  APPEARANCE, CHOICES, DEFAULTS, LAYOUT, MAX_CSS, contrast, cssTooLong, exportText, forgetSettings, loadsFromAnotherSite, parseImport, safe, setSettings,
  shown, useSettings,
  type ChoiceKey, type Settings, type Theme,
} from "./settingsStore";
import { plural } from "./format";
import { api, type User } from "./api";
import { InitialsField } from "./Initials";
import { NetworkGroup } from "./Network";
import { NoticesAbout } from "./Notices";
import { AboutGroup } from "./Report";
import { UpdatesAbout } from "./Updates";
import "./settings.css";

/** The CSS box: Monaco, loaded with the Code view's module the first time this section opens. */
const CssEditor = lazy(() => import("./Code").then((m) => ({ default: m.CssEditor })));

/** The CSS files whose "Class names kept stable" comment lists what a person's CSS may name; read when asked. */
const DOCS = import.meta.glob<string>(["./rail.css", "./app.css", "./settings.css"], { query: "?raw", import: "default" });

/** The pause after typing before the CSS applies (ms). */
const PAUSE_MS = 400;
/** Links and words in the accent need this contrast against the surface (WCAG AA for text). */
const TEXT_CONTRAST = 4.5;
/** The editor's own custom properties (its icons, about 1,700), which Monaco's stylesheet puts on the root too. */
const MONACO = /^--(vscode|monaco)-/;

const LABEL: Record<ChoiceKey, string> = {
  theme: "Theme", text: "Text size", density: "Density", corners: "Corners", font: "Font", motion: "Motion", panels: "Panels", rail: "Rail",
  basemapSource: "Drawn from", hexagons: "Hexagons",
};

/** A name to write CSS against: a token with its present value, or a documented class with its words. */
type Name = { name: string; note: string };

/** The documented names of each file's "Class names kept stable" comment: each entry's first word, and every
 * class or data- attribute its words mention, with the entry's words. */
async function documentedNames(): Promise<Name[]> {
  const out = new Map<string, string>();
  for (const load of Object.values(DOCS)) {
    const block = (await load()).match(/Class names kept stable[^\n]*\n([\s\S]*?)\*\//)?.[1] ?? "";
    // An entry starts at a line whose first word is a selector; deeper lines carry on its words.
    for (const entry of block.split(/\n(?=\s*[.#:[])/)) {
      const [, first = "", words = ""] = entry.trim().match(/^(\S+)\s*([\s\S]*)$/) ?? [];
      const note = words.replace(/\s+/g, " ");
      for (const n of [first.replace(/[,;]$/, ""), ...(words.match(/(?<![\w-])(?:\.[a-z][\w-]*|\[data-[a-z]+\])/g) ?? [])]) {
        if (n && !out.has(n)) out.set(n, note);
      }
    }
  }
  return [...out].map(([name, note]) => ({ name, note }));
}

/** What the section reads from the page as it is now: every token with its value (the computed style of the
 * root element, so a person's CSS and the theme are in it), and the surface and accent the contrast is of. */
function readLive() {
  const cs = getComputedStyle(document.documentElement);
  const tokens = [...cs].filter((p) => p.startsWith("--") && !MONACO.test(p)).sort().map((p) => ({ name: p, note: cs.getPropertyValue(p).trim() }));
  return { tokens, surface: hexOf("--surface"), accent: hexOf("--accent") };
}

/** A colour token as #rrggbb as the browser resolves it (the build writes #fff, a person's CSS may write a name), or "". */
function hexOf(token: string): string {
  const probe = document.createElement("i");
  probe.style.color = `var(${token})`;
  document.body.append(probe);
  const m = getComputedStyle(probe).color.match(/^rgb\((\d+), (\d+), (\d+)\)$/);
  probe.remove();
  return m ? `#${m.slice(1).map((x) => Number(x).toString(16).padStart(2, "0")).join("")}` : "";
}

/** <SettingsSheet>: the four groups of docs/SPEC_SETTINGS.md section 4. */
export function SettingsSheet(props: { size?: SheetSize; onClose: () => void; announce: (text: string) => void; theme: Theme }) {
  const s = useSettings();
  const [live, setLive] = useState(readLive);
  const [classes, setClasses] = useState<Name[]>([]);
  const [query, setQuery] = useState("");
  const [ask, setAsk] = useState<{ text: string; button: string; run: () => void } | null>(null);
  const [importError, setImportError] = useState<string | null>(null);
  const [cssLong, setCssLong] = useState<string | null>(null);      // CSS typed over what the settings file keeps
  /** A new CSS box (with the saved CSS) after a reset or an import: the box's text is its own while typed in. */
  const [boxKey, setBoxKey] = useState(0);
  const insert = useRef<((text: string) => void) | null>(null);
  const timer = useRef(0);
  const file = useRef<HTMLInputElement>(null);
  const [user, setUser] = useState<User | null | undefined>(undefined);     // null: a server without /api/user
  /** "Advanced: your CSS" open: the CSS box and the names to write it against (the tokens), shut until asked. */
  const [advanced, setAdvanced] = useState(false);

  // After the page has taken a change (App applies a theme in its own layout effect, after this one's would run).
  useEffect(() => setLive(readLive()), [s, props.theme]);
  useEffect(() => {
    documentedNames().then(setClasses).catch(() => setClasses([]));
    api.user().then(setUser, () => setUser(null));
  }, []);

  const t = props.theme;
  const accent = s.accent[t] ?? (live.accent || "#000000");
  const ratio = live.surface ? contrast(accent, live.surface) : null;
  const q = query.trim().toLowerCase();
  const names = [...live.tokens, ...classes].filter((n) => !q || n.name.toLowerCase().includes(q) || n.note.toLowerCase().includes(q));

  /** The CSS as typed applies after a short pause. */
  function typed(css: string) {
    window.clearTimeout(timer.current);
    setCssLong(css.length > MAX_CSS ? cssTooLong(css) : null);
    if (css.length <= MAX_CSS) timer.current = window.setTimeout(() => setSettings({ css }), PAUSE_MS);
  }

  /** Put some settings back as `patch` says, with a new CSS box and the words said. */
  function replace(patch: Partial<Settings>, said: string) {
    window.clearTimeout(timer.current);       // a pending edit would bring the old CSS back
    setCssLong(null);
    setSettings(patch);
    setBoxKey((k) => k + 1);
    setAsk(null);
    props.announce(said);
  }

  const pick = (keys: readonly (keyof Settings)[]) => Object.fromEntries(keys.map((k) => [k, DEFAULTS[k]])) as Partial<Settings>;
  const lines = s.css.split("\n").filter((l) => l.trim()).length;

  function exportFile() {
    const url = URL.createObjectURL(new Blob([exportText()], { type: "application/json" }));
    const a = document.createElement("a");
    a.href = url;
    a.download = "anora-settings.json";
    a.click();
    URL.revokeObjectURL(url);
    props.announce("Settings exported as anora-settings.json.");
  }

  async function importFile(f: File | undefined) {
    if (!f) return;
    const got = parseImport(await f.text());
    if (typeof got === "string") {
      setImportError(got);
      props.announce(got);
      return;
    }
    setImportError(null);
    replace(got, `Settings imported from ${f.name}.`);
  }

  const safeAddress = `${window.location.origin}${window.location.pathname}?safe`;
  return (
    <Sheet className="settings-sheet" labelledBy="settings-title" size={props.size}
      head={<SheetHead kicker="Yours, on this computer only" title="Settings" titleId="settings-title" size={props.size}
        closeLabel="Close the settings" onClose={props.onClose} what="settings" />}>
      {safe && (
        <p className="settings-ask">Safe mode: changes here are saved, but only a theme picked here applies until Anora is
          opened without <code>?safe</code>. <a className="link" href={`${window.location.pathname}${window.location.hash}`}>Open Anora without ?safe</a></p>
      )}

      <section className="settings-group" aria-labelledby="settings-appearance">
        <h3 id="settings-appearance">Appearance</h3>
        <Choice k="theme" s={s} />
        <div className="settings-row">
          <label className="settings-name" htmlFor="settings-accent">Accent colour</label>
          <div className="settings-accent">
            <input id="settings-accent" type="color" value={accent} aria-describedby="settings-accent-note"
              onChange={(e) => setSettings({ accent: { ...s.accent, [t]: e.target.value } })} />
            <button type="button" className="btn btn-small" disabled={!s.accent[t]}
              onClick={() => setSettings({ accent: { ...s.accent, [t]: null } })}>Use the app's</button>
          </div>
          <p id="settings-accent-note" className={ratio !== null && ratio < TEXT_CONTRAST ? "settings-warn" : "note"} aria-live="polite">
            {ratio === null ? `For the ${t} theme; the other keeps its own.`
              : ratio < TEXT_CONTRAST
                ? `Too faint: ${ratio.toFixed(2)}:1 against the surface, under the ${TEXT_CONTRAST}:1 that links and controls in the accent need.`
                : `${ratio.toFixed(2)}:1 against the surface. For the ${t} theme; the other keeps its own.`}
          </p>
        </div>
        {(["text", "density", "corners", "font", "motion"] as const).map((k) => <Choice key={k} k={k} s={s} />)}
      </section>

      <section className="settings-group" aria-labelledby="settings-layout">
        <h3 id="settings-layout">Layout</h3>
        <Choice k="panels" s={s} />
        <Choice k="rail" s={s} />
      </section>

      <section className="settings-group" aria-labelledby="settings-ids">
        <h3 id="settings-ids">Test ids</h3>
        <p className="note">Kept on this computer, not in this browser: user.json in Anora's settings folder, outside every project.</p>
        {user === undefined ? <Skeleton rows={1} /> : user === null ? <p className="note">This server does not keep initials.</p>
          : <InitialsField key={user.initials ?? ""} user={user} onDone={setUser} announce={props.announce} />}
      </section>

      <section className="settings-group" aria-labelledby="settings-basemap">
        <h3 id="settings-basemap">Basemap</h3>
        <Choice k="basemapSource" s={s} />
        <p className="note">Natural Earth's land, lakes and ice come with Anora, so drawing them asks no other computer.
          OpenFreeMap adds place names and finer coasts from tiles.openfreemap.org: tile requests show the area on screen
          to the tile host. Choosing it reloads the page once, so the page's security policy lets it reach that host. If it cannot be reached, the map keeps the basemap inside Anora and says so under the map. None
          draws a faint graticule and the coast, with "Basemap: none" under the map.</p>
        <Choice k="hexagons" s={s} />
        <p className="note">Where the browser draws the map in software, without the graphics card, the hexagons take seconds a
          frame: they start off and the units are drawn as outlines. Always on keeps them, slow as they are.</p>
      </section>

      <NetworkGroup />

      <section className="settings-group" aria-labelledby="settings-css-title">
        <h3 id="settings-css-title"><button type="button" className="settings-disclose" aria-expanded={advanced}
          aria-controls="settings-css-body" onClick={() => setAdvanced((a) => !a)}>Advanced: your CSS</button></h3>
        <p className="note">{lines ? `Your CSS: ${plural(lines, "line")}, applied over the app's own. ` : ""}Exports ignore
          it: a figure is drawn in the app's own colours.</p>
        {loadsFromAnotherSite(s.css) && (
          <p className="settings-warn" role="status">This CSS loads something from another site (a url( or an @import): that
            site will learn each time Anora is opened.</p>
        )}
        <div id="settings-css-body" hidden={!advanced}>{advanced && <>
        <p className="note">Rules apply as you type, after a short pause, over the app's own. If a rule hides something you
          need, open <code>{safeAddress}</code>: there neither your settings nor your CSS apply, and this section still works.</p>
        <Suspense fallback={<Skeleton rows={4} />}>
          <CssEditor key={boxKey} initial={s.css} label="Your CSS" onChange={typed} insert={insert} />
        </Suspense>
        {cssLong && <p className="settings-warn" role="status">{cssLong}</p>}
        <div className="settings-names">
          <label className="visually-hidden" htmlFor="settings-find">Find a token or a class name</label>
          <input id="settings-find" type="search" value={query} onChange={(e) => setQuery(e.target.value)} spellCheck={false}
            placeholder={`Find a token or a class name (${live.tokens.length + classes.length}); a click types it in`} />
          <ul aria-label="Tokens and class names">
            {names.map((n) => (
              <li key={n.name}>
                <button type="button" title={n.note} onClick={() => (insert.current ? insert.current(n.name) : setSettings({ css: s.css + n.name }))}>
                  <code>{n.name}</code><span className="muted">{n.note}</span>
                </button>
              </li>
            ))}
          </ul>
        </div>
        </>}</div>
      </section>

      <section className="settings-group" aria-labelledby="settings-files">
        <h3 id="settings-files">Reset and files</h3>
        <div className="settings-buttons">
          <button type="button" className="btn" onClick={() => setAsk({
            text: "This puts the theme, the accent colours, text size, density, corners, font and motion back to the app's own.",
            button: "Reset appearance", run: () => replace(pick(APPEARANCE), "Appearance reset to the app's own."),
          })}>Reset appearance</button>
          <button type="button" className="btn" onClick={() => setAsk({
            text: "This docks the panels beside the rail again and puts the words back under the rail's icons.",
            button: "Reset layout", run: () => replace(pick(LAYOUT), "Layout reset to the app's own."),
          })}>Reset layout</button>
          <button type="button" className="btn" disabled={!s.css} onClick={() => setAsk({
            text: `This deletes your CSS (${plural(lines, "line")}) from your settings. Export first to keep a copy.`,
            button: "Clear your CSS", run: () => replace({ css: "" }, "Your CSS is cleared."),
          })}>Clear your CSS</button>
          <button type="button" className="btn" onClick={exportFile}>Export</button>
          <button type="button" className="btn" onClick={() => file.current?.click()}>Import</button>
          <input ref={file} type="file" accept=".json,application/json" hidden
            onChange={(e) => {
              void importFile(e.target.files?.[0]);
              e.target.value = "";
            }} />
        </div>
        {ask && (
          <div className="settings-ask" role="alert">
            <p>{ask.text}</p>
            <div className="settings-buttons">
              <button type="button" className="btn btn-primary" onClick={ask.run}>{ask.button}</button>
              <button type="button" className="btn" onClick={() => setAsk(null)}>Keep them</button>
            </div>
          </div>
        )}
        {importError && <p className="settings-warn" role="alert">{importError}</p>}
        <p className="note">Export makes one file of every setting and your CSS, to import on another computer.</p>
      </section>

      <AboutGroup theme={props.theme} announce={props.announce}><UpdatesAbout announce={props.announce} /><NoticesAbout announce={props.announce} /><RemoveSettings announce={props.announce} /></AboutGroup>
    </Sheet>
  );
}

/** "Remove Anora's settings" (PLAN_1_0 0.5, State and uninstall; src/anora/userstate.py): what Anora keeps outside every
 * project, and the AI key in the keychain, after a confirm; never a project. The Windows uninstaller offers the same. */
function RemoveSettings(props: { announce: (text: string) => void }) {
  const [asking, setAsking] = useState(false);
  const [busy, setBusy] = useState(false);
  const [said, setSaid] = useState<string | null>(null);

  async function run() {
    setBusy(true);
    try {
      const got = await api.removeSettings();
      forgetSettings();
      const text = `Anora's settings are removed: ${plural(got.removed.length, "file")} from ${got.folder}`
        + `${got.key ? ", and the AI key from the keychain" : ""}. Your projects are as they were.`;
      setSaid(text);
      props.announce(text);
    } catch (e) {
      setSaid(`Nothing was removed: ${(e as Error).message}.`);
    } finally {
      setBusy(false);
      setAsking(false);
    }
  }

  return (
    <>
      <p className="note">Remove Anora&apos;s settings takes away what Anora keeps outside your projects: these settings,
        the AI&apos;s connection, its key in the keychain and its grants, your initials, the recent projects, the network
        opt-ins, Anora&apos;s log and the network ledger. It never touches a project folder.</p>
      <div className="settings-buttons">
        <button type="button" className="btn" disabled={busy} onClick={() => { setSaid(null); setAsking(true); }}>
          Remove Anora&apos;s settings</button>
      </div>
      {asking && (
        <div className="settings-ask" role="alert">
          <p>This removes Anora&apos;s settings, its log and the network ledger from this computer, and the AI key from
            the keychain; Anora asks for your initials again before your next test. Your projects stay as they are.</p>
          <div className="settings-buttons">
            <button type="button" className="btn btn-primary" disabled={busy} onClick={() => void run()}>Remove them</button>
            <button type="button" className="btn" onClick={() => setAsking(false)}>Keep them</button>
          </div>
        </div>
      )}
      {said && <p className="note" role="status">{said}</p>}
    </>
  );
}

/** One choice as a row of radio buttons: picking one applies it at once. */
function Choice(props: { k: ChoiceKey; s: Settings }) {
  const id = `settings-${props.k}`;
  return (
    <div className="settings-row">
      <span id={id} className="settings-name">{LABEL[props.k]}</span>
      <div className="settings-seg" role="radiogroup" aria-labelledby={id}>
        {Object.entries(CHOICES[props.k]).map(([v, words]) => (
          <label key={v}>
            {/* In safe mode the theme radios say the theme the page shows, so picking the saved one applies it. */}
            <input type="radio" name={id} value={v} checked={(props.k === "theme" && safe ? shown().theme : props.s[props.k]) === v}
              onChange={() => setSettings({ [props.k]: v } as Partial<Settings>)} />
            {words}
          </label>
        ))}
      </div>
    </div>
  );
}
