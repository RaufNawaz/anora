// A person's settings (docs/SPEC_SETTINGS.md): how the app looks and their own CSS, kept in this
// browser's storage as one versioned object, never in the project (a co-author must not inherit them).
//
// A setting is applied on the root element: one data- attribute per choice (data-text="large",
// data-panels="floating", ...), which settings.css turns into the tokens of tokens.css; the accent as
// the --accent variable itself (a colour, not a choice); the person's CSS as the text of one <style>
// placed after the app's own styles. index.html does the same before the first paint (no flash) from
// the same stored object; this module keeps it in step from then on. Opened with ?safe in the
// address, the page applies none of it, so a CSS rule that hides the way back can be undone.
import { useSyncExternalStore } from "react";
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
};

export const DEFAULTS: Settings = {
  theme: "system", text: "medium", density: "comfortable", corners: "rounded", font: "app", motion: "on",
  panels: "docked", rail: "labels", basemapSource: "bundled", hexagons: "auto", accent: { light: null, dark: null }, css: "",
};
/** What each reset puts back. */
export const APPEARANCE = ["theme", "accent", "text", "density", "corners", "font", "motion"] as const;
export const LAYOUT = ["panels", "rail"] as const;

/** The storage key and the version of the object kept there and of an exported file (index.html reads both). */
const KEY = "anora.settings";
const VERSION = 1;
/** Where the theme was kept before settings: read once, while nothing is stored under KEY. */
const OLD_THEME_KEY = "anora.theme";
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
  return s;
}

function read(): Settings {
  try {
    const raw = window.localStorage.getItem(KEY);
    if (raw) return clean(JSON.parse(raw) as Record<string, unknown>);
    const old = window.localStorage.getItem(OLD_THEME_KEY);
    return clean({ theme: old });
  } catch {
    return clean({});
  }
}

let saved = read();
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

/** Change some settings: saved at once and applied to the page (not in safe mode, but for the theme). */
export function setSettings(patch: Partial<Settings>) {
  // Read again first: another tab of Anora may have saved since this one read them.
  saved = { ...read(), ...patch };
  if ("theme" in patch) themeTouched = true;
  if ("hexagons" in patch) hexagonsTouched = true;
  try {
    window.localStorage.setItem(KEY, JSON.stringify({ v: VERSION, ...saved }));
  } catch {
    /* not remembered; the change still applies to this page */
  }
  applySettings();
  for (const l of listeners) l();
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
  applySettings();
  for (const l of listeners) l();
});

// At module start, in case index.html's script did not run (and to set the defaults' attributes in safe mode).
applySettings();
