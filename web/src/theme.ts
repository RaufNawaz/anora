// Light and dark: the Theme setting (settingsStore.ts), light, dark or the system's (followed live); the
// palette's "Use the dark theme" changes the same setting (decision 12: no header button).
//
// The resolved theme is always written to the root element as data-theme="light" or "dark", and
// tokens.css keys the dark colours on that attribute alone. index.html sets it before the first
// paint (no flash of the other theme); this module sets it again on load and keeps it in step
// with the setting and with the system. It is set in a layout effect, before any component's
// ordinary effects run, so MapView reads the new theme's tokens after a switch.
import { useLayoutEffect, useEffect, useState } from "react";
import { applySettings, setSettings, shown, useSettings, type Theme } from "./settingsStore";

export type { Theme };
const DARK = "(prefers-color-scheme: dark)";

function system(): Theme {
  return window.matchMedia?.(DARK).matches ? "dark" : "light";
}

function apply(theme: Theme) {
  const root = document.documentElement;
  if (root.dataset.theme !== theme) root.dataset.theme = theme;
  // Each theme has its own accent.
  applySettings();
}

const resolve = (choice: Theme | "system", sys: Theme): Theme => (choice === "system" ? sys : choice);

// At module start, in case index.html's script did not run.
apply(resolve(shown().theme, system()));

/** The theme in use and a toggle: the Theme setting, the system's while it says so, followed live. */
export function useTheme(): [Theme, () => void] {
  useSettings();          // a change of the setting renders again; shown() reads it (the app's own in safe mode)
  const [sys, setSys] = useState<Theme>(system);

  useEffect(() => {
    const mq = window.matchMedia?.(DARK);
    if (!mq) return;
    const on = () => setSys(mq.matches ? "dark" : "light");
    mq.addEventListener("change", on);
    return () => mq.removeEventListener("change", on);
  }, []);

  const theme = resolve(shown().theme, sys);
  useLayoutEffect(() => apply(theme), [theme]);

  const toggle = () => setSettings({ theme: theme === "dark" ? "light" : "dark" });
  return [theme, toggle];
}

/** Whether the user asked for less motion, in the browser or the Motion setting: the map then moves without animating. */
export function prefersReducedMotion(): boolean {
  return document.documentElement.dataset.motion === "reduced"
    || (window.matchMedia?.("(prefers-reduced-motion: reduce)").matches ?? false);
}
