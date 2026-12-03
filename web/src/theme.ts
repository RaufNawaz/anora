// Light and dark: follows prefers-color-scheme until the reader picks one, which is remembered
// in localStorage (guarded: storage can be unavailable or throw).
//
// The resolved theme is always written to the root element as data-theme="light" or "dark", and
// tokens.css keys the dark colours on that attribute alone. index.html sets it before the first
// paint (no flash of the other theme); this module sets it again on load and keeps it in step
// with the reader's choice and with the system setting. It is set in a layout effect, before any
// component's ordinary effects run, so MapView reads the new theme's tokens after a switch.
import { useLayoutEffect, useEffect, useState } from "react";

export type Theme = "light" | "dark";
const KEY = "anora.theme";
const DARK = "(prefers-color-scheme: dark)";

function stored(): Theme | null {
  try {
    const v = window.localStorage.getItem(KEY);
    return v === "light" || v === "dark" ? v : null;
  } catch {
    return null;
  }
}

function system(): Theme {
  return window.matchMedia?.(DARK).matches ? "dark" : "light";
}

function apply(theme: Theme) {
  const root = document.documentElement;
  if (root.dataset.theme !== theme) root.dataset.theme = theme;
}

// At module start, in case index.html's script did not run.
apply(stored() ?? system());

/** The theme in use and a toggle: the stored choice if any, else the system's, followed live. */
export function useTheme(): [Theme, () => void] {
  const [choice, setChoice] = useState<Theme | null>(stored);
  const [sys, setSys] = useState<Theme>(system);

  useEffect(() => {
    const mq = window.matchMedia?.(DARK);
    if (!mq) return;
    const on = () => setSys(mq.matches ? "dark" : "light");
    mq.addEventListener("change", on);
    return () => mq.removeEventListener("change", on);
  }, []);

  const theme = choice ?? sys;
  useLayoutEffect(() => apply(theme), [theme]);

  const toggle = () => {
    const next: Theme = theme === "dark" ? "light" : "dark";
    setChoice(next);
    try {
      window.localStorage.setItem(KEY, next);
    } catch {
      /* not remembered; the choice still applies to this page */
    }
  };
  return [theme, toggle];
}

/** Whether the user asked for less motion: the map then moves without animating. */
export function prefersReducedMotion(): boolean {
  return window.matchMedia?.("(prefers-reduced-motion: reduce)").matches ?? false;
}
