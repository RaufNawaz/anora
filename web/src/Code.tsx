// The Code view (docs/SPEC_WORKBENCH.md, section 7 B): the project folder as a file tree, open files as
// tabs, Monaco to edit them (read-only outside code/), Save that will not overwrite a change made on disk,
// Run with the program's output, and the variables a run made, each kept with a label or dropped.
// "Add to main file" shows the main file before and after in Monaco's diff and writes only on accept.
// The server decides everything (src/anora/server/code_routes.py); the calls are in codeApi.ts.
//
// Monaco is large: App.tsx imports this module lazily, so the map's first paint does not pay for it.
// Open tabs and their unsaved text live in Monaco's models, which outlast the sheet: closed and opened
// again, the sheet finds them as they were; leaving the page asks first while any tab is unsaved.
import { useCallback, useEffect, useRef, useState, type CSSProperties, type FormEvent, type ReactNode } from "react";
import { ChevronDown, ChevronRight, FilePlus, GitMerge, NotebookPen, Pencil, Play, Save, Sigma, Trash2, X } from "lucide-react";
// Monaco's API without its everything-bundle (monaco-editor's index: every language, the TypeScript and HTML
// services, every contribution): the editor's own behaviour that the Code view and the CSS box use, the
// highlighting of the languages a project holds (each fetched when a file of it opens), and the CSS and JSON
// services. A file of another kind opens as plain text. (codicon-modifiers.css, the icons' spin and dimming, is left
// out: the package's exports do not reach a .css file.)
import * as monaco from "monaco-editor/editor/editor.api";
import "monaco-editor/features/codicon/register";
import "monaco-editor/features/codeAction/register";
import "monaco-editor/features/colorPicker/register";
import "monaco-editor/features/documentSymbols/register";
import "monaco-editor/features/format/register";
import "monaco-editor/features/quickOutline/register";
import "monaco-editor/features/stickyScroll/register";
import "monaco-editor/editor/browser/coreCommands";
import "monaco-editor/editor/browser/widget/diffEditor/diffEditor.contribution";
import "monaco-editor/editor/common/standaloneStrings";
import "monaco-editor/editor/contrib/anchorSelect/browser/anchorSelect";
import "monaco-editor/editor/contrib/bracketMatching/browser/bracketMatching";
import "monaco-editor/editor/contrib/caretOperations/browser/caretOperations";
import "monaco-editor/editor/contrib/caretOperations/browser/transpose";
import "monaco-editor/editor/contrib/clipboard/browser/clipboard";
import "monaco-editor/editor/contrib/comment/browser/comment";
import "monaco-editor/editor/contrib/contextmenu/browser/contextmenu";
import "monaco-editor/editor/contrib/cursorUndo/browser/cursorUndo";
import "monaco-editor/editor/contrib/dnd/browser/dnd";
import "monaco-editor/editor/contrib/dropOrPasteInto/browser/copyPasteContribution";
import "monaco-editor/editor/contrib/dropOrPasteInto/browser/dropIntoEditorContribution";
import "monaco-editor/editor/contrib/find/browser/findController";
import "monaco-editor/features/find/register";
import "monaco-editor/editor/contrib/folding/browser/folding";
import "monaco-editor/editor/contrib/gotoError/browser/gotoError";
import "monaco-editor/editor/contrib/gotoError/browser/markerSelectionStatus";
import "monaco-editor/editor/contrib/hover/browser/hoverContribution";
import "monaco-editor/editor/contrib/indentation/browser/indentation";
import "monaco-editor/editor/contrib/insertFinalNewLine/browser/insertFinalNewLine";
import "monaco-editor/editor/contrib/lineSelection/browser/lineSelection";
import "monaco-editor/editor/contrib/linesOperations/browser/linesOperations";
import "monaco-editor/editor/contrib/links/browser/links";
import "monaco-editor/editor/contrib/longLinesHelper/browser/longLinesHelper";
import "monaco-editor/editor/contrib/middleScroll/browser/middleScroll.contribution";
import "monaco-editor/editor/contrib/multicursor/browser/multicursor";
import "monaco-editor/editor/contrib/placeholderText/browser/placeholderText.contribution";
import "monaco-editor/editor/contrib/readOnlyMessage/browser/contribution";
import "monaco-editor/editor/contrib/smartSelect/browser/smartSelect";
import "monaco-editor/editor/contrib/snippet/browser/snippetController2";
import "monaco-editor/editor/contrib/suggest/browser/suggestController";
import "monaco-editor/editor/contrib/toggleTabFocusMode/browser/toggleTabFocusMode";
import "monaco-editor/editor/contrib/tokenization/browser/tokenization";
import "monaco-editor/editor/contrib/unicodeHighlighter/browser/unicodeHighlighter";
import "monaco-editor/editor/contrib/unusualLineTerminators/browser/unusualLineTerminators";
import "monaco-editor/editor/contrib/wordHighlighter/browser/wordHighlighter";
import "monaco-editor/editor/contrib/wordOperations/browser/wordOperations";
import "monaco-editor/editor/contrib/wordPartOperations/browser/wordPartOperations";
import "monaco-editor/editor/standalone/browser/iPadShowKeyboard/iPadShowKeyboard";
import "monaco-editor/editor/standalone/browser/quickAccess/standaloneCommandsQuickAccess";
import "monaco-editor/editor/standalone/browser/quickAccess/standaloneGotoLineQuickAccess";
import "monaco-editor/editor/standalone/browser/quickAccess/standaloneHelpQuickAccess";
import "monaco-editor/editor/standalone/browser/toggleHighContrast/toggleHighContrast";
import "monaco-editor/languages/definitions/bat/register";
import "monaco-editor/languages/definitions/css/register";
import "monaco-editor/languages/definitions/html/register";
import "monaco-editor/languages/definitions/ini/register";
import "monaco-editor/languages/definitions/markdown/register";
import "monaco-editor/languages/definitions/python/register";
import "monaco-editor/languages/definitions/r/register";
import "monaco-editor/languages/definitions/shell/register";
import "monaco-editor/languages/definitions/xml/register";
import "monaco-editor/languages/definitions/yaml/register";
import "monaco-editor/languages/features/css/register";
import "monaco-editor/languages/features/json/register";
// Vite builds each worker as its own file (the ?worker import); Monaco asks for one by its label.
import EditorWorker from "monaco-editor/editor/editor.worker?worker";
import CssWorker from "monaco-editor/language/css/css.worker?worker";
import JsonWorker from "monaco-editor/language/json/json.worker?worker";
import { codeApi, pollRun, type CodeEntry, type CodeFile, type CodeLanguage, type CodeRun, type CodeState, type MainDiff, type NewVariable } from "./codeApi";
import { capitalise, count, plural } from "./format";
import { FormulaBox } from "./Formula";
import { NotesPreview } from "./Notes";
import { Failure, Sheet, SheetHead, Skeleton, type SheetSize } from "./Panels";
import { registerStata } from "./stataLang";
import "./code.css";

globalThis.MonacoEnvironment = {
  getWorker: (_id: string, label: string) => (label === "json" ? new JsonWorker()
    : label === "css" || label === "scss" || label === "less" ? new CssWorker() : new EditorWorker()),
};
registerStata(monaco);

const LANGUAGE_NAME: Record<CodeLanguage, string> = { stata: "Stata", r: "R", python: "Python" };

/** An open file: its hash when read or last saved (the base a save is checked against), and the model's
 * version then, so "unsaved" is the model's version having moved on (an undo back to it is saved again). */
interface Tab {
  path: string;
  sha256: string;
  writable: boolean;
  unit: string | null;
  saved: number;
}

/** The tabs, kept here while the sheet is closed (their text is in Monaco's models, by path). */
const kept: { tabs: Tab[]; active: string | null } = { tabs: [], active: null };
const uriOf = (path: string) => monaco.Uri.from({ scheme: "anora", path: `/${path}` });
const modelOf = (path: string) => monaco.editor.getModel(uriOf(path));
const isDirty = (t: Tab) => (modelOf(t.path)?.getAlternativeVersionId() ?? t.saved) !== t.saved;
window.addEventListener("beforeunload", (e) => {
  if (kept.tabs.some(isDirty)) e.preventDefault();
});

/** The editor on screen, for insertAtCursor. */
let live: monaco.editor.IStandaloneCodeEditor | null = null;

/** SLOT for the merge (project C's formula box): write `line` into the open file at the cursor, on a line
 * of its own (the cursor's line if it is blank, else a new line after it), as one edit the researcher can
 * undo. False when no file that can be changed is open. */
export function insertAtCursor(line: string): boolean {
  const ed = live;
  const model = ed?.getModel();
  const at = ed?.getPosition();
  if (!ed || !model || !at || ed.getOption(monaco.editor.EditorOption.readOnly)) return false;
  const ln = at.lineNumber;
  const blank = !model.getLineContent(ln).trim();
  const end = model.getLineMaxColumn(ln);
  ed.executeEdits("anora-formula", [{ range: new monaco.Range(ln, blank ? 1 : end, ln, end), text: blank ? line : `\n${line}`, forceMoveMarkers: true }]);
  ed.focus();
  return true;
}

/** SLOTS, each project C's by default (both come with this lazily loaded module, so KaTeX and markdown-it
 * stay out of the map's first paint):
 *  - renderFormula: the formula box (<FormulaBox unit language onInsert onClose />), opened by a "Formula"
 *    button over a code file; `onInsert` is insertAtCursor;
 *  - renderPreview: the notes preview (<NotesPreview text />), beside the editor while a .md tab is shown;
 *    `text` is the tab's text as typed, unsaved changes included. */
export interface CodeSlots {
  renderFormula?: (p: { unit: string; language: CodeLanguage; onInsert: (line: string) => void; onClose: () => void }) => ReactNode;
  renderPreview?: (text: string) => ReactNode;
}

type Form = { kind: "file" | "note"; name: string; unit: string } | { kind: "rename"; path: string; name: string } | { kind: "delete"; path: string };
/** A new variable's choices: its label, whether to replace one that exists, and what was done. */
interface PickState { label: string; replace: boolean; done?: "kept" | "dropped" }

const message = (e: unknown) => (e instanceof Error ? e.message : String(e));
const base = (path: string) => path.slice(path.lastIndexOf("/") + 1);
const num = (x: number | null) => (x === null ? "–" : String(Number(x.toPrecision(4))));
const themeOf = () => (document.documentElement.dataset.theme === "dark" ? "vs-dark" : "vs");

/** The Settings section's CSS box (Settings.tsx loads it lazily, as App loads this view, for Monaco): Monaco in CSS
 * mode on `initial`, each edit reported; `insert` is set to a function that types text at the cursor. Its text is
 * its own once made: the caller gives it a new key to start again from other text (a reset, an import). */
export function CssEditor(props: { initial: string; label: string; onChange: (css: string) => void; insert: { current: ((text: string) => void) | null } }) {
  const host = useRef<HTMLDivElement>(null);
  const onChange = useRef(props.onChange);
  onChange.current = props.onChange;
  useEffect(() => {
    const ed = monaco.editor.create(host.current!, {
      value: props.initial, language: "css", automaticLayout: true, minimap: { enabled: false }, scrollBeyondLastLine: false,
      theme: themeOf(), fontSize: 13, lineNumbers: "off", wordWrap: "on", ariaLabel: props.label,
      // Tab moves on to the controls after the box, as in any form field (the section has more below it).
      tabFocusMode: true,
      fontFamily: getComputedStyle(document.documentElement).getPropertyValue("--font-mono").trim() || undefined,
    });
    const sub = ed.onDidChangeModelContent(() => onChange.current(ed.getValue()));
    const watch = new MutationObserver(() => monaco.editor.setTheme(themeOf()));
    watch.observe(document.documentElement, { attributes: true, attributeFilter: ["data-theme"] });
    props.insert.current = (text) => {
      ed.executeEdits("anora-settings", [{ range: ed.getSelection()!, text, forceMoveMarkers: true }]);
      ed.focus();
    };
    return () => {
      props.insert.current = null;
      sub.dispose();
      watch.disconnect();
      ed.getModel()?.dispose();
      ed.dispose();
    };
  }, []); // eslint-disable-line react-hooks/exhaustive-deps
  // Its keys are the editor's, as the Code view's: not App's "/" (find) or Esc (close the section).
  return <div ref={host} className="settings-css" onKeyDown={(e) => e.stopPropagation()} />;
}

/** Where a new file goes: code/<name><ext>, or code/notes/<name>.md for a note (an extension typed is kept). */
function newPath(kind: "file" | "note", name: string, ext: string | null): string {
  const n = name.trim().replace(/^\/+/, "");
  const e = kind === "note" ? ".md" : (ext ?? "");
  return `${kind === "note" ? "code/notes/" : "code/"}${n.toLowerCase().endsWith(e.toLowerCase()) ? n : n + e}`;
}

/** What a finished run says to a screen reader. */
function said(r: CodeRun): string {
  return r.state === "failed" || !r.ok ? `${r.path} failed${r.error ? `: ${r.error}` : "."}`
    : `${r.path} ran in ${r.seconds ?? "?"} s${r.new.length ? `; ${plural(r.new.length, "new variable")} to keep or drop.` : "."}`;
}

/** The Code view: GET /api/code/state and /tree, files opened, edited, saved and run, variables kept. */
export default function CodeSheet(props: CodeSlots & {
  size?: SheetSize;
  onClose: () => void;
  announce: (t: string) => void;
  /** A variable was kept: the app's dataset list is read again, so it shows in every picker. */
  onKept?: () => void;
  /** A line written by the formula box in the Data sheet, for a file working on `unit`, until inserted or dismissed. */
  line?: { line: string; unit: string } | null;
  onLineDone?: () => void;
  /** Under the title: the rail's whole-width button (App). */
  headExtra?: ReactNode;
  /** A file to open (and list, as it may be new), then onFileDone. */
  file?: string | null;
  onFileDone?: () => void;
}) {
  const renderFormula = props.renderFormula ?? ((p) => <FormulaBox {...p} />);
  const renderPreview = props.renderPreview ?? ((text: string) => <NotesPreview text={text} />);
  const [st, setSt] = useState<CodeState | null>(null);
  const [entries, setEntries] = useState<CodeEntry[] | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [tabs, setTabs] = useState<Tab[]>(kept.tabs);
  const [active, setActive] = useState<string | null>(kept.active);
  // A render after each edit, so the unsaved marks and the preview follow the text.
  const [, setVer] = useState(0);
  const [error, setError] = useState<string | null>(null);
  /** A file whose save met a change made on disk since it was read. */
  const [conflict, setConflict] = useState<string | null>(null);
  /** A tab with unsaved changes that was asked to close. */
  const [closing, setClosing] = useState<string | null>(null);
  const [form, setForm] = useState<Form | null>(null);
  const [collapsed, setCollapsed] = useState<Set<string>>(() => new Set());
  const [runs, setRuns] = useState<CodeRun[]>([]);
  const [running, setRunning] = useState(false);
  const [picks, setPicks] = useState<Record<string, PickState>>({});
  const [diff, setDiff] = useState<{ path: string; d: MainDiff } | null>(null);
  const [formula, setFormula] = useState(false);
  const host = useRef<HTMLDivElement>(null);
  const diffHost = useRef<HTMLDivElement>(null);
  const editor = useRef<monaco.editor.IStandaloneCodeEditor | null>(null);
  const titleRef = useRef<HTMLHeadingElement>(null);
  const alive = useRef(true);
  // The tabs as of now, for the async steps and the editor's Ctrl+S (their closures outlive a render).
  const tabsNow = useRef(tabs);
  tabsNow.current = tabs;
  const saveActive = useRef<() => void>(() => {});

  const tab = tabs.find((t) => t.path === active) ?? null;
  const patch = (path: string, p: Partial<Tab>) => setTabs((ts) => ts.map((t) => (t.path === path ? { ...t, ...p } : t)));

  const load = useCallback(() => {
    setLoadError(null);
    Promise.all([codeApi.state(), codeApi.tree()]).then(([s, t]) => {
      if (!alive.current) return;
      setSt(s);
      setEntries(t.entries);
    }).catch((e) => alive.current && setLoadError(capitalise(message(e))));
  }, []);

  // The editor, made once; the title takes focus as every sheet's does (App cannot: this module comes late).
  useEffect(() => {
    alive.current = true;
    titleRef.current?.focus();
    load();
    const ed = monaco.editor.create(host.current!, {
      model: null, automaticLayout: true, minimap: { enabled: false }, scrollBeyondLastLine: false, theme: themeOf(), fontSize: 13,
      fontFamily: getComputedStyle(document.documentElement).getPropertyValue("--font-mono").trim() || undefined,
    });
    editor.current = live = ed;
    ed.addCommand(monaco.KeyMod.CtrlCmd | monaco.KeyCode.KeyS, () => saveActive.current());
    const sub = ed.onDidChangeModelContent(() => setVer((v) => v + 1));
    const watch = new MutationObserver(() => monaco.editor.setTheme(themeOf()));
    watch.observe(document.documentElement, { attributes: true, attributeFilter: ["data-theme"] });
    return () => {
      alive.current = false;
      sub.dispose();
      watch.disconnect();
      ed.dispose();
      if (live === ed) live = null;
      editor.current = null;
    };
  }, [load]);

  useEffect(() => {
    kept.tabs = tabs;
    kept.active = active;
  }, [tabs, active]);

  // The shown tab's model in the editor, read-only unless the server says the file can be changed.
  useEffect(() => {
    const ed = editor.current;
    if (!ed) return;
    ed.setModel(tab ? modelOf(tab.path) : null);
    ed.updateOptions({ readOnly: !tab?.writable, ariaLabel: tab ? `${tab.path}${tab.writable ? "" : ", read only"}` : "No file open" });
  }, [tab?.path, tab?.writable]); // eslint-disable-line react-hooks/exhaustive-deps

  // The main file before and after, side by side (inline where the sheet is narrow), until accepted or cancelled.
  useEffect(() => {
    if (!diff || !diffHost.current) return;
    const view = monaco.editor.createDiffEditor(diffHost.current, {
      readOnly: true, originalEditable: false, automaticLayout: true, minimap: { enabled: false }, renderSideBySide: true,
      ariaLabel: `${diff.d.main}: before on the left, after on the right`,
    });
    const at = (side: string) => monaco.Uri.from({ scheme: "anora-diff", path: `/${side}/${diff.d.main}` });
    const original = monaco.editor.createModel(diff.d.before, undefined, at("before"));
    const modified = monaco.editor.createModel(diff.d.after, undefined, at("after"));
    view.setModel({ original, modified });
    return () => {
      view.dispose();
      original.dispose();
      modified.dispose();
    };
  }, [diff]);

  /** A file read from the server, as a tab (a model with its text), shown. */
  function addTab(f: CodeFile) {
    modelOf(f.path)?.dispose();
    const m = monaco.editor.createModel(f.text, undefined, uriOf(f.path));
    setTabs((ts) => [...ts.filter((t) => t.path !== f.path), { path: f.path, sha256: f.sha256, writable: f.writable, unit: f.unit, saved: m.getAlternativeVersionId() }]);
    setActive(f.path);
    props.announce(`${f.path} is open${f.writable ? "" : ", read only"}.`);
  }

  async function open(path: string) {
    setError(null);
    if (tabsNow.current.some((t) => t.path === path)) {
      setActive(path);
      return;
    }
    try {
      const f = await codeApi.read(path);
      if (alive.current) addTab(f);
    } catch (e) {
      if (alive.current) setError(`${path} could not be opened: ${message(e)}`);
    }
  }

  /** Close a tab; one with unsaved changes asks first (unless `discard`). */
  function closeTab(path: string, discard = false) {
    const t = tabsNow.current.find((x) => x.path === path);
    if (!t) return;
    if (!discard && isDirty(t)) {
      setClosing(path);
      return;
    }
    setClosing(null);
    if (conflict === path) setConflict(null);
    const rest = tabsNow.current.filter((x) => x.path !== path);
    setTabs(rest);
    setActive((a) => (a === path ? rest.at(-1)?.path ?? null : a));
    const m = modelOf(path);
    if (editor.current?.getModel() === m) editor.current?.setModel(null);
    m?.dispose();
  }

  /** Save a tab's text, refused by the server if the file changed on disk since it was read (unless `over`).
   * True when nothing is left unsaved (a file not open, or not changed, counts). */
  async function save(path: string, over = false): Promise<boolean> {
    const t = tabsNow.current.find((x) => x.path === path);
    const m = modelOf(path);
    if (!t || !m || (!over && !isDirty(t))) return true;
    if (!t.writable) return false;
    const v = m.getAlternativeVersionId();
    setError(null);
    try {
      const r = await codeApi.write(path, m.getValue(), over ? null : t.sha256);
      patch(path, { sha256: r.sha256, saved: v });
      setConflict((c) => (c === path ? null : c));
      props.announce(`${path} saved.`);
      return true;
    } catch (e) {
      // A change on disk is a 409, which api.ts reports only in words: compare the file's hash now with the base.
      const now = await codeApi.read(path).then((f) => f.sha256, () => t.sha256);
      if (!alive.current) return false;
      if (now !== t.sha256) setConflict(path);
      setError(`${path} was not saved: ${message(e)}`);
      return false;
    }
  }
  saveActive.current = () => {
    if (tab) void save(tab.path);
  };

  useEffect(() => {
    if (!props.file) return;
    load();
    void open(props.file);
    props.onFileDone?.();
  }, [props.file]); // eslint-disable-line react-hooks/exhaustive-deps

  /** Read a file again from disk into its tab (its unsaved changes are lost). */
  async function reload(path: string) {
    try {
      const f = await codeApi.read(path);
      const m = modelOf(path);
      if (!alive.current || !m) return;
      m.setValue(f.text);
      patch(path, { sha256: f.sha256, writable: f.writable, saved: m.getAlternativeVersionId() });
      setConflict((c) => (c === path ? null : c));
      setError(null);
      props.announce(`${path} read again from disk.`);
    } catch (e) {
      if (alive.current) setError(`${path} could not be read: ${message(e)}`);
    }
  }

  /** Start runs (one file, or every main file in turn) and follow each until it ends. */
  async function start(ids: () => Promise<string[]>, what: string) {
    setRunning(true);
    setRuns([]);
    setError(null);
    props.announce(`Running ${what}.`);
    try {
      const done: CodeRun[] = [];
      for (const id of await ids()) {
        const r = await pollRun(id, (x) => setRuns([...done, x]), () => !alive.current);
        if (!r) return;
        done.push(r);
        // The run rewrites a file whose table lines are out of date (after a rename, or the level's groups
        // changing): read it again, unless it has edits of its own, so a save is not a conflict with that.
        const t = tabsNow.current.find((x) => x.path === r.path);
        if (t && r.sha256 && r.sha256 !== t.sha256 && !isDirty(t)) void reload(r.path);
      }
      props.announce(done.map(said).join(" "));
    } catch (e) {
      if (alive.current) setError(`The run could not be followed: ${message(e)}`);
    } finally {
      if (alive.current) setRunning(false);
    }
  }

  /** Run what is on disk: the file's unsaved text is saved first. */
  async function runFile(path: string) {
    if (await save(path)) await start(() => codeApi.run(path).then((r) => [r.id]), path);
  }

  async function runAll(mains: string[]) {
    for (const p of mains) if (!(await save(p))) return;
    await start(() => codeApi.runAll().then((r) => r.ids), "every main file in turn");
  }

  function setPick(key: string, p: Partial<PickState>) {
    setPicks((all) => ({ ...all, [key]: { label: "", replace: false, ...all[key], ...p } }));
  }

  async function keepVar(r: CodeRun, v: NewVariable) {
    const key = `${r.id}:${v.name}`;
    const p = picks[key] ?? { label: "", replace: false };
    setError(null);
    try {
      const k = await codeApi.keep(r.id, [{ name: v.name, label: p.label.trim(), replace: p.replace }]);
      if (!alive.current) return;
      // One pick sent, so any key back is this variable's (the key it is kept under may differ from its name).
      setPick(key, { done: k.kept.length ? "kept" : "dropped" });
      props.announce(k.kept.length ? `${v.name} kept: it is in the data list and every picker now.` : `${v.name} was not kept.`);
      props.onKept?.();
      load();
    } catch (e) {
      if (alive.current) setError(`${v.name} was not kept: ${message(e)}`);
    }
  }

  /** The main file with this file's body appended, shown; nothing is written yet. */
  async function showMain(path: string) {
    if (!(await save(path))) return;
    try {
      const d = await codeApi.addToMain(path, false, null);
      if (!alive.current) return;
      setDiff({ path, d });
      props.announce(`${d.main} before and after adding ${base(path)}. Accept to write it.`);
    } catch (e) {
      if (alive.current) setError(`${path} could not be added to the main file: ${message(e)}`);
    }
  }

  async function acceptMain() {
    if (!diff) return;
    try {
      // The hash the diff was made against: a change on disk in between is refused, not overwritten.
      const r = await codeApi.addToMain(diff.path, true, diff.d.sha256);
      if (!alive.current) return;
      setDiff(null);
      const t = tabsNow.current.find((x) => x.path === r.main);
      // An open main tab with unsaved text keeps it: its next save meets the change and asks.
      if (t && !isDirty(t)) void reload(r.main);
      load();
      props.announce(`${base(diff.path)} added to ${r.main}.`);
    } catch (e) {
      if (alive.current) setError(`${diff.d.main} was not changed: ${message(e)}`);
    }
  }

  async function choose(l: CodeLanguage) {
    try {
      const s = await codeApi.setLanguage(l);
      if (!alive.current) return;
      setSt(s);
      props.announce(`This project's code is in ${LANGUAGE_NAME[l]}.`);
    } catch (e) {
      if (alive.current) setError(`The language was not set: ${message(e)}`);
    }
  }

  async function submit(e: FormEvent) {
    e.preventDefault();
    if (!form || !st) return;
    setError(null);
    try {
      if (form.kind === "delete") {
        await codeApi.remove(form.path);
        closeTab(form.path, true);
        props.announce(`${form.path} deleted.`);
      } else if (form.kind === "rename") {
        const from = form.path;
        const r = await codeApi.rename(from, form.name.trim());
        const m = modelOf(from);
        if (m) {
          // A model's address is fixed: the text moves to a model at the new path (renaming needs it saved).
          const moved = monaco.editor.createModel(m.getValue(), undefined, uriOf(r.path));
          if (editor.current?.getModel() === m) editor.current.setModel(moved);
          m.dispose();
          setTabs((ts) => ts.map((t) => (t.path === from ? { ...t, path: r.path, saved: moved.getAlternativeVersionId() } : t)));
          if (active === from) setActive(r.path);
        }
        props.announce(`${from} renamed ${r.path}.`);
      } else {
        const f = await codeApi.create(newPath(form.kind, form.name, st.ext), form.kind === "note" ? null : form.unit);
        if (alive.current) addTab(f);
      }
      if (!alive.current) return;
      setForm(null);
      load();
    } catch (err) {
      if (alive.current) setError(capitalise(message(err)));
    }
  }

  const unitName = (key: string | null) => st?.units.find((u) => u.key === key)?.name ?? key ?? "";
  const mains = (st?.units ?? []).flatMap((u) => (u.main_exists && u.main ? [u.main] : []));
  const dirty = tab ? isDirty(tab) : false;
  const isMain = !!tab && !!st?.units.some((u) => u.main === tab.path);
  const shown = (entries ?? []).filter((e) => ![...collapsed].some((d) => e.path.startsWith(`${d}/`)));
  const preview = tab && tab.path.toLowerCase().endsWith(".md") ? renderPreview(modelOf(tab.path)?.getValue() ?? "") : null;

  // Keys typed in an editor are the editor's: "/" is not the map's find, Esc does not close the sheet.
  const ownKeys = { onKeyDown: (e: { stopPropagation: () => void }) => e.stopPropagation() };

  return (
    <Sheet className="code-sheet" labelledBy="code-title" busy={(!st && !loadError) || running} size={props.size}
      head={<SheetHead kicker={st?.language ? `The project's code, in ${LANGUAGE_NAME[st.language]}` : "The project's code"} title="Code"
        titleId="code-title" titleRef={titleRef} closeLabel="Close the code" onClose={props.onClose} size={props.size} what="code" extra={props.headExtra} />}>
      {loadError && <Failure text={`The project's files could not be read: ${loadError}`} onRetry={load} />}
      {st && st.language === null && (
        <section className="code-choose" aria-labelledby="code-choose-title">
          <h3 id="code-choose-title">Which language is this project's code in?</h3>
          <p className="note">One language for the whole project, chosen once, from the programs found on this computer.
            Each test's own code stays available in Stata, R and Python.</p>
          <div className="cj-actions" role="group" aria-label="Language">
            {st.available.map((l) => <button key={l} type="button" className="btn" onClick={() => void choose(l)}>{LANGUAGE_NAME[l]}</button>)}
          </div>
        </section>
      )}
      <div className="code-body">
        <div className="code-files">
          <div className="code-file-actions" role="group" aria-label="New">
            <button type="button" className="btn btn-small" disabled={!st?.language || !st.units.length}
              onClick={() => setForm({ kind: "file", name: "", unit: st?.units[0]?.key ?? "" })}><FilePlus size={14} aria-hidden="true" /> New file</button>
            <button type="button" className="btn btn-small" disabled={!st}
              onClick={() => setForm({ kind: "note", name: "", unit: "" })}><NotebookPen size={14} aria-hidden="true" /> New note</button>
          </div>
          {form && (
            <form className="code-form cj-form" onSubmit={(e) => void submit(e)} aria-label={form.kind === "delete" ? "Delete a file" : form.kind === "rename" ? "Rename a file" : form.kind === "note" ? "A new note" : "A new code file"}>
              {form.kind === "delete" ? <p className="note">Delete <code>{form.path}</code>? It cannot be brought back from here.</p> : (
                <label>{form.kind === "rename" ? "New path" : "Name"}
                  <input type="text" autoFocus required spellCheck={false} value={form.name}
                    placeholder={form.kind === "note" ? "e.g. derivation" : form.kind === "file" ? "e.g. literacy_gap" : undefined}
                    onChange={(e) => setForm({ ...form, name: e.target.value })} /></label>
              )}
              {form.kind === "file" && st && (
                <label>Works on
                  <select value={form.unit} onChange={(e) => setForm({ ...form, unit: e.target.value })}>
                    {st.units.map((u) => <option key={u.key} value={u.key}>{capitalise(u.plural || u.name)}</option>)}
                  </select></label>
              )}
              {form.kind === "file" && st && <p className="note">Written as <code>{newPath("file", form.name || "name", st.ext)}</code>, its table loaded in its first lines.</p>}
              <div className="cj-actions">
                <button type="submit" className="btn btn-small btn-primary">{form.kind === "delete" ? "Delete" : form.kind === "rename" ? "Rename" : "Create"}</button>
                <button type="button" className="btn btn-small" onClick={() => setForm(null)}>Cancel</button>
              </div>
            </form>
          )}
          {!entries && !loadError ? <Skeleton rows={5} /> : (
            <ul className="code-tree" aria-label="Files">
              {shown.map((e) => {
                const name = base(e.path);
                const style = { "--depth": e.path.split("/").length - 1 } as CSSProperties;
                return (
                  <li key={e.path} style={style}>
                    {e.kind === "dir" ? (
                      <button type="button" className="code-node code-dir" aria-expanded={!collapsed.has(e.path)}
                        onClick={() => setCollapsed((c) => { const n = new Set(c); if (!n.delete(e.path)) n.add(e.path); return n; })}>
                        {collapsed.has(e.path) ? <ChevronRight size={13} aria-hidden="true" /> : <ChevronDown size={13} aria-hidden="true" />}{name}/</button>
                    ) : (
                      <button type="button" className="code-node" aria-current={e.path === active ? "true" : undefined} title={e.path}
                        data-readonly={!e.writable || undefined} onClick={() => void open(e.path)}>
                        {name}{!e.writable && <span className="visually-hidden">, read only</span>}</button>
                    )}
                  </li>
                );
              })}
            </ul>
          )}
        </div>

        <div className="code-main">
          <div className="code-tabs" role="group" aria-label="Open files">
            {tabs.map((t) => {
              const d = isDirty(t);
              return (
                <span key={t.path} className="code-tab">
                  <button type="button" aria-pressed={t.path === active} title={t.path} onClick={() => setActive(t.path)}>
                    {base(t.path)}{d && <><span className="code-dirty" aria-hidden="true" /><span className="visually-hidden">, unsaved</span></>}
                  </button>
                  <button type="button" className="code-tab-x" aria-label={`Close ${base(t.path)}`} title="Close" onClick={() => closeTab(t.path)}>
                    <X size={13} aria-hidden="true" /></button>
                </span>
              );
            })}
          </div>

          <div className="code-tools" role="group" aria-label="This file">
            {tab?.writable && (
              <button type="button" className="btn btn-small" disabled={!dirty} onClick={() => void save(tab.path)}
                aria-keyshortcuts="Control+S"><Save size={14} aria-hidden="true" /> Save</button>
            )}
            {tab?.writable && tab.unit && (
              <button type="button" className="btn btn-small btn-primary" disabled={running} onClick={() => void runFile(tab.path)}>
                <Play size={14} aria-hidden="true" /> Run</button>
            )}
            {tab?.writable && tab.unit && !isMain && (
              <button type="button" className="btn btn-small" disabled={!!diff} onClick={() => void showMain(tab.path)}>
                <GitMerge size={14} aria-hidden="true" /> Add to main file</button>
            )}
            {tab?.writable && tab.unit && st?.language && (
              <button type="button" className="btn btn-small" aria-expanded={formula} onClick={() => setFormula((f) => !f)}>
                <Sigma size={14} aria-hidden="true" /> Formula</button>
            )}
            {tab?.writable && (
              <>
                <button type="button" className="btn btn-small" disabled={dirty} title={dirty ? "Save it first" : undefined}
                  onClick={() => setForm({ kind: "rename", path: tab.path, name: tab.path })}><Pencil size={14} aria-hidden="true" /> Rename</button>
                <button type="button" className="btn btn-small" onClick={() => setForm({ kind: "delete", path: tab.path })}>
                  <Trash2 size={14} aria-hidden="true" /> Delete</button>
              </>
            )}
            <span className="code-tools-gap" />
            {mains.length === 1 && (
              <button type="button" className="btn btn-small" disabled={running} title={mains[0]}
                onClick={() => void runFile(mains[0]!)}><Play size={14} aria-hidden="true" /> Run main</button>
            )}
            {mains.length > 1 && (
              <button type="button" className="btn btn-small" disabled={running} title={mains.join(", ")}
                onClick={() => void runAll(mains)}><Play size={14} aria-hidden="true" /> Run all</button>
            )}
          </div>

          {closing && (
            <div className="code-ask" role="alert">
              <p><code>{base(closing)}</code> has unsaved changes.</p>
              <button type="button" className="btn btn-small btn-primary" onClick={() => void save(closing).then((ok) => ok && closeTab(closing, true))}>Save and close</button>
              <button type="button" className="btn btn-small" onClick={() => closeTab(closing, true)}>Close without saving</button>
              <button type="button" className="btn btn-small" onClick={() => setClosing(null)}>Cancel</button>
            </div>
          )}
          {conflict && (
            <div className="code-ask" role="alert">
              <p><code>{base(conflict)}</code> changed on disk since it was opened here.</p>
              <button type="button" className="btn btn-small" onClick={() => void save(conflict, true)}>Save over it</button>
              <button type="button" className="btn btn-small" onClick={() => void reload(conflict)}>Read it again (your changes are lost)</button>
            </div>
          )}
          {error && <Failure text={error} />}
          {props.line && (
            <div className="code-ask" role="status">
              <p>From the formula box, for a file on {unitName(props.line.unit)}: <code>{props.line.line}</code></p>
              {tab?.writable && tab.unit === props.line.unit ? (
                <button type="button" className="btn btn-small btn-primary"
                  onClick={() => { if (insertAtCursor(props.line!.line)) props.onLineDone?.(); }}>Insert at the cursor</button>
              ) : <p className="note">Open or make a code file that works on {unitName(props.line.unit)}, then insert it.</p>}
              <button type="button" className="btn btn-small" onClick={() => props.onLineDone?.()}>Dismiss</button>
            </div>
          )}
          {formula && tab?.unit && st?.language && renderFormula({
            unit: tab.unit, language: st.language, onInsert: (line) => void insertAtCursor(line), onClose: () => setFormula(false),
          })}

          <div className="code-edit" data-preview={preview ? "true" : undefined} hidden={!!diff}>
            <div ref={host} id="code-editor" className="code-editor" {...ownKeys} />
            {!tab && <p className="code-empty note">Open a file from the list{st?.language ? ", or make a new one" : ""}.</p>}
            {preview && <div className="code-preview" aria-label="Preview">{preview}</div>}
          </div>
          {diff && (
            <section className="code-diff" aria-labelledby="code-diff-title">
              <h3 id="code-diff-title"><code>{diff.d.main}</code>: before and after adding <code>{base(diff.path)}</code></h3>
              <div ref={diffHost} className="code-diff-view" {...ownKeys} />
              <div className="cj-actions">
                <button type="button" className="btn btn-small btn-primary" onClick={() => void acceptMain()}>Accept and write it</button>
                <button type="button" className="btn btn-small" onClick={() => {
                  setDiff(null);
                  props.announce("Nothing was written.");
                }}>Cancel</button>
              </div>
            </section>
          )}

          <section className="code-out" aria-labelledby="code-out-title">
            <h3 id="code-out-title">Output {running && <span className="muted">running…</span>}</h3>
            {!runs.length && !running && <p className="note">Run a file to see what its program prints, and the variables it made.</p>}
            {runs.map((r) => (
              <div key={r.id} className="code-run">
                <p className="code-run-head"><code>{r.path}</code>{" "}
                  {r.state === "running" ? "running…" : r.state === "done" && r.ok ? `ran in ${r.seconds ?? "?"} s` : "failed"}</p>
                {r.error && <p className="error">{r.error}</p>}
                {r.output && <pre className="code-log" tabIndex={0} aria-label={`What ${r.path} printed`}>{r.output}</pre>}
                {!!r.dropped && (
                  <p className="note">The script dropped {plural(r.dropped, "unit")} of {count(r.units ?? 0)}{r.unit ? ` (${unitName(r.unit)})` : ""}:
                    they get no value for a new variable.</p>
                )}
                {r.new.length > 0 && (
                  <ul className="code-new" aria-label="New variables">
                    {r.new.map((v) => {
                      const key = `${r.id}:${v.name}`;
                      const p = picks[key] ?? { label: "", replace: false };
                      return (
                        <li key={key} className="code-var">
                          <p><code className="code-var-name">{v.name}</code>{" "}
                            <span className="muted num">{count(v.n)} with a value, {count(v.missing)} missing; min {num(v.min)}, mean {num(v.mean)}, max {num(v.max)}</span></p>
                          {p.done ? <p className="note">{p.done === "kept" ? "Kept." : "Dropped: not kept."}</p>
                            : v.exists && v.same ? <p className="note">The same values as the {v.name} already kept{v.owner ? ` from ${v.owner}` : ""}: nothing to do.</p>
                              : (
                                <div className="code-var-pick">
                                  <label>Label <input type="text" value={p.label} placeholder="what it measures" onChange={(e) => setPick(key, { label: e.target.value })} /></label>
                                  {v.exists && (
                                    <label className="choice"><input type="checkbox" checked={p.replace} onChange={(e) => setPick(key, { replace: e.target.checked })} />
                                      {v.name} exists{v.owner ? ` (from ${v.owner})` : ""} with other values. Replace it?</label>
                                  )}
                                  <button type="button" className="btn btn-small btn-primary" disabled={!p.label.trim() || (v.exists && !p.replace)}
                                    onClick={() => void keepVar(r, v)}>Keep</button>
                                  <button type="button" className="btn btn-small" onClick={() => {
                                    setPick(key, { done: "dropped" });
                                    props.announce(`${v.name} dropped.`);
                                  }}>Drop</button>
                                </div>
                              )}
                        </li>
                      );
                    })}
                  </ul>
                )}
                {r.refused.length > 0 && (
                  <ul className="code-refused" aria-label="Not offered">
                    {r.refused.map((x) => <li key={x.name}><code>{x.name}</code>: {x.why}</li>)}
                  </ul>
                )}
              </div>
            ))}
          </section>
        </div>
      </div>
    </Sheet>
  );
}
