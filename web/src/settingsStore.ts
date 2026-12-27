// A person's settings (docs/SPEC_SETTINGS.md): how the app looks, their own CSS, each panel's width and how the map's
// classes are cut, kept in settings.json in Anora's settings folder (GET and PUT /api/settings, src/anora/userconf.py;
// SPEC_SETTINGS Call 6), never in the project (a co-author must not inherit them). One file for every port's page, so
// they survive a port change and the launcher's projects share them with `anora open`'s. This browser's storage keeps
// a copy, read before the first paint so the page does not flash; a value stored there by an Anora from before the
// file is moved into the file once.
//
// A setting is applied on the root element: one data- attribute per choice (data-text="large",
// data-panels="floating", ...), which settings.css turns into the tokens of tokens.css; the accent as
// the --accent variable itself (a colour, not a choice); the person's CSS as the text of one <style>
// placed after the app's own styles. index.html does the same before the first paint (no flash) from
// the same stored object; this module keeps it in step from then on. Opened with ?safe in the
// address, the page applies none of it, so a CSS rule that hides the way back can be undone.
import { useSyncExternalStore } from "react";
import { apiUrl, WRITE_TOKEN } from "./api";
import { CLASS_METHODS, type ClassMethod } from "./classes";
import { luminance } from "./figure";

export type Theme = "light" | "dark";

/** Each choice's values and words, in the order the Settings section shows them. */
export const CHOICES = {
  theme: { light: "Light", dark: "Dark", system: "Match the system" },
  text: { small: "Small", medium: "Medium", large: "Large" },
  density: { comfortable: "Comfortable", compact: "Compact" },
  corners: { square: "Square", rounded: "Rounded" },
  font: { app: "Geist (the app's)", system: "The system's", serif: "A serif" },
  motion: { on: "On", reduced: "Reduced" },
  panels: { docked: "Docked beside the rail", floating: "Floating over the map" },
  rail: { labels: "Labels under icons", icons: "Icons only" },
  basemapSource: {
    bundled: "Natural Earth, inside Anora", openfreemap: "OpenFreeMap (contacts tiles.openfreemap.org)", none: "None: a plain map",
  },
  hexagons: { auto: "Off when the map is drawn in software", on: "Always on" },
} as const;
type Choices = typeof CHOICES;
export type ChoiceKey = keyof Choices;

export type Settings = { [K in ChoiceKey]: keyof Choices[K] } & {
  /** Each theme's own accent (#rrggbb), or null for the app's: one picked for light fails in dark. */
  accent: Record<Theme, string | null>;
  css: string;
  /** Each rail section's panel width, one of Rail.tsx's SNAP_WIDTHS, by section id; a section not named takes its own. */
  widths: Record<string, number>;
  /** How the map's classes are cut (Data.tsx). */
  classes: ClassMethod;
};

export const DEFAULTS: Settings = {
  theme: "system", text: "medium", density: "comfortable", corners: "rounded", font: "app", motion: "on",
  panels: "docked", rail: "labels", basemapSource: "bundled", hexagons: "auto", accent: { light: null, dark: null }, css: "",
  widths: {}, classes: "quantile",
};
/** What each reset puts back. */
export const APPEARANCE = ["theme", "accent", "text", "density", "corners", "font", "motion"] as const;
export const LAYOUT = ["panels", "rail"] as const;

/** The storage key and the version of the object kept there and of an exported file (index.html reads both). */
const KEY = "anora.settings";
const VERSION = 1;
/** Where the theme was kept before settings: read once, while nothing is stored under KEY. */
const OLD_THEME_KEY = "anora.theme";
/** Where the panels' widths (one key per section) and the classes were kept before they were settings. */
const OLD_WIDTH_KEY = "anora.panel.";
const OLD_CLASSES_KEY = "anora.classes";
/** The two widths a panel takes (Rail.tsx's SNAP_WIDTHS; this module cannot import Rail). */
const WIDTHS = [420, 720];
const HEX = /^#[0-9a-f]{6}$/i;

/** The address asked for safe mode: neither the settings nor the person's CSS are applied. */
export const safe = new URLSearchParams(window.location.search).has("safe");

/** The known fields of `o` that hold a valid value, the rest from DEFAULTS; unknown keys are ignored. */
export function clean(o: Record<string, unknown>): Settings {
  const s: Settings = { ...DEFAULTS, accent: { ...DEFAULTS.accent } };
  for (const k of Object.keys(CHOICES) as ChoiceKey[]) {
    const v = o[k];
    if (typeof v === "string" && Object.hasOwn(CHOICES[k], v)) (s as Record<ChoiceKey, string>)[k] = v;
  }
  const a = o.accent as Record<string, unknown> | null | undefined;
  for (const t of ["light", "dark"] as const) {
    const v = a?.[t];
    if (typeof v === "string" && HEX.test(v)) s.accent[t] = v;
  }
  if (typeof o.css === "string") s.css = o.css;
  const w = o.widths as Record<string, unknown> | null | undefined;
  if (w && typeof w === "object") {
    for (const [id, px] of Object.entries(w)) if (/^[a-z][a-z0-9-]{0,39}$/.test(id) && WIDTHS.includes(px as number)) s.widths[id] = px as number;
  }
  if (CLASS_METHODS.some((m) => m.value === o.classes)) s.classes = o.classes as ClassMethod;
  return s;
}

/** The keys an Anora from before the file kept beside KEY: the theme, each panel's width, the classes. */
function oldKeys(): string[] {
  const ls = window.localStorage;
  return Array.from({ length: ls.length }, (_, i) => ls.key(i) ?? "")
    .filter((k) => k === OLD_THEME_KEY || k === OLD_CLASSES_KEY || (k.startsWith(OLD_WIDTH_KEY) && k.length > OLD_WIDTH_KEY.length));
}

/** This browser's copy, with what an Anora from before the file kept under the old keys; null when there is none. */
function cached(): Record<string, unknown> | null {
  try {
    const ls = window.localStorage;
    const raw = ls.getItem(KEY);
    const old = oldKeys();
    if (!raw && !old.length) return null;
    const o = (raw ? JSON.parse(raw) : { theme: ls.getItem(OLD_THEME_KEY) }) as Record<string, unknown>;
    if (!("classes" in o)) o.classes = ls.getItem(OLD_CLASSES_KEY);
    if (!("widths" in o)) {
      // A width from the drag-resize, before the snap, lands on the nearer of the two.
      o.widths = Object.fromEntries(old.filter((k) => k.startsWith(OLD_WIDTH_KEY)).flatMap((k) => {
        const v = Number(ls.getItem(k));
        return v > 0 ? [[k.slice(OLD_WIDTH_KEY.length), Math.abs(v - WIDTHS[0]!) <= Math.abs(v - WIDTHS[1]!) ? WIDTHS[0] : WIDTHS[1]]] : [];
      }));
    }
    return o;
  } catch {
    return null;
  }
}

const read = (): Settings => clean(cached() ?? {});

function keep() {
  try {
    window.localStorage.setItem(KEY, JSON.stringify({ v: VERSION, ...saved }));
  } catch {
    /* no copy in this browser; the file still holds them */
  }
}

let saved = read();
/** Changes made on this page before the file was read: kept over what the file says. Null once it has been read. */
let pending: Partial<Settings> | null = {};
/** The file's writes, one after another, so two quick changes reach it in the order they were made. */
let writes: Promise<unknown> = Promise.resolve();

function put(patch: Partial<Settings>) {
  writes = writes.then(() => fetch(apiUrl("/api/settings"), {
    method: "PUT", headers: { "X-Anora": WRITE_TOKEN, "Content-Type": "application/json" }, body: JSON.stringify(patch),
  })).catch(() => { /* not kept in the file (the server stopped): this browser's copy still has it */ });
  return writes;
}
/** In safe mode the theme stays the system's until it is changed on that page (the palette's command, or Settings);
 * so do the hexagons stay at the default (the software line's "Turn hexagons on", the palette's, or Settings). */
let themeTouched = false;
let hexagonsTouched = false;
const listeners = new Set<() => void>();

/** What the page shows: the saved settings, or in safe mode the app's own. */
export function shown(): Settings {
  return safe ? { ...DEFAULTS, theme: themeTouched ? saved.theme : "system", hexagons: hexagonsTouched ? saved.hexagons : "auto" } : saved;
}

/** Call l after each change of the settings (a module's subscription; components use useSettings). */
export const subscribe = (l: () => void) => {
  listeners.add(l);
  return () => {
    listeners.delete(l);
  };
};

/** The settings as saved, for a component; it re-renders on each change. */
export function useSettings(): Settings {
  return useSyncExternalStore(subscribe, () => saved);
}

function changed() {
  applySettings();
  for (const l of listeners) l();
}

/** Change some settings: saved at once (the file takes only the fields changed, so a page on another port keeps its
 * own changes to the others) and applied to the page (not in safe mode, but for the theme and the hexagons). */
export function setSettings(patch: Partial<Settings>) {
  saved = { ...saved, ...patch };
  if (pending) pending = { ...pending, ...patch };
  if ("theme" in patch) themeTouched = true;
  if ("hexagons" in patch) hexagonsTouched = true;
  keep();
  void put(patch);
  changed();
}

/** Read the file: it is the settings of record. With no file yet, this browser's copy, if it has one, is moved into
 * it once (not in safe mode, which leaves the file to an explicit change), and the old keys go. */
async function load() {
  let got: { settings: Record<string, unknown>; stored: boolean };
  try {
    const r = await fetch(apiUrl("/api/settings"));
    if (!r.ok) throw new Error(String(r.status));
    got = await r.json() as typeof got;
  } catch {
    pending = null;           // an Anora without the file, or none answering: this browser's copy stands
    return;
  }
  const local = pending ?? {};
  pending = null;
  if (got.stored) {
    saved = { ...clean(got.settings), ...local };
    keep();
    changed();
    return;
  }
  const copy = cached();
  if (copy && !safe) {
    await put({ ...clean(copy), ...local });
    try {
      for (const k of oldKeys()) window.localStorage.removeItem(k);
    } catch {
      /* the old keys stay; the file is read first from now on */
    }
  }
}

/** The person's CSS: index.html made it before the first paint; made here if it did not run. */
function userStyle(): HTMLStyleElement {
  let el = document.getElementById("anora-user-css") as HTMLStyleElement | null;
  if (!el) {
    el = document.createElement("style");
    el.id = "anora-user-css";
    // After <head>, so it comes after every stylesheet of the app, even the ones loaded later into the head.
    document.documentElement.append(el);
  }
  return el;
}

/** Write the shown settings on the root element (for the theme data-theme names now) and the CSS into its style. */
export function applySettings() {
  const s = shown();
  const root = document.documentElement;
  for (const k of Object.keys(CHOICES) as ChoiceKey[]) {
    if (k !== "theme" && root.dataset[k] !== s[k]) root.dataset[k] = s[k];
  }
  const accent = s.accent[root.dataset.theme === "dark" ? "dark" : "light"];
  if (accent) {
    root.style.setProperty("--accent", accent);
    root.dataset.accent = "custom";
  } else {
    root.style.removeProperty("--accent");
    delete root.dataset.accent;
  }
  const style = userStyle();
  if (style.textContent !== s.css) style.textContent = s.css;
}

/** One file of every setting, to carry to another computer. */
export function exportText(): string {
  return JSON.stringify({ anora: "settings", v: VERSION, ...saved }, null, 2);
}

/** Settings from an exported file, or the words saying why it cannot be used. */
export function parseImport(text: string): Settings | string {
  let o: unknown;
  try {
    o = JSON.parse(text);
  } catch {
    return "That file is not JSON, so it is not a settings file exported by Anora.";
  }
  if (!o || typeof o !== "object" || Array.isArray(o) || (o as { anora?: unknown }).anora !== "settings") {
    return "That file is JSON but not Anora's settings (it has no \"anora\": \"settings\").";
  }
  const v = (o as { v?: unknown }).v;
  if (v !== VERSION) return `That settings file is version ${String(v)}; this Anora reads version ${VERSION}.`;
  return clean(o as Record<string, unknown>);
}

/** WCAG 2.x contrast ratio of two #rrggbb colours (1 to 21). */
export function contrast(a: string, b: string): number {
  const [x, y] = [luminance(a), luminance(b)].sort((p, q) => q - p) as [number, number];
  return (x + 0.05) / (y + 0.05);
}

/** An off-machine address in a url( or an @import: loading it tells that site the app was opened. */
export function loadsFromAnotherSite(css: string): boolean {
  return /(?:url\(\s*["']?|@import\s+["']?)\s*(?:https?:)?\/\/(?!(?:localhost|127\.0\.0\.1|\[::1\])[:/"')])/i.test(css);
}

// Another tab of Anora saved its settings: this page takes them too.
window.addEventListener("storage", (e) => {
  if (e.key !== KEY) return;
  saved = read();
  changed();
});

// At module start, in case index.html's script did not run (and to set the defaults' attributes in safe mode).
applySettings();
/** Resolved once the file has been read (or could not be): the settings shown are then the file's. */
export const loaded = load();
