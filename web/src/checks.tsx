// The check registry (src/anora/analysis/registry.py, GET /api/analyses/checks): every on-demand check declared once
// on the server, read here for the result card's "All checks" (ResultCard.tsx: each check's name, question and why it
// cannot apply; its Part by key) and the command palette (App.tsx: a command per check, found by its name and words,
// "moran" among them). Fetched once per page: it is the same for every project and test.
import { useEffect, useState } from "react";
import { ListChecks } from "lucide-react";
import { api } from "./api";
import type { PaletteItem } from "./Palette";

/** One check as the registry declares it. */
export interface RegisteredCheck {
  key: string;
  name: string;
  /** Index into CheckRegistry.questions. */
  group: number;
  /** Keys of CheckRegistry.applies, checked in order. */
  applies: string[];
  words: string;
  help: string;
  method: string;
  cli: string;
  params: { name: string; kind: string; default: number | string | null }[];
}

export interface CheckRegistry {
  questions: string[];
  /** When a check applies (ols, poisson, ols_or_clustered, clustered), and the card's reason when it does not. */
  applies: Record<string, string>;
  checks: RegisteredCheck[];
}

let loaded: CheckRegistry | null = null;
let loading: Promise<CheckRegistry> | null = null;

/** The registry, asked of the server once (asked again after a failure). */
export function loadChecks(): Promise<CheckRegistry> {
  loading ??= api.checkRegistry().then((r) => (loaded = r), (err) => {
    loading = null;
    throw err;
  });
  return loading;
}

/** The registry once it has come (null before, or when it could not be read); asked for once `want` is true. */
export function useChecks(want = true): CheckRegistry | null {
  const [reg, setReg] = useState(loaded);
  useEffect(() => {
    if (reg || !want) return;
    let live = true;
    loadChecks().then((r) => live && setReg(r), () => {});
    return () => {
      live = false;
    };
  }, [reg, want]);
  return reg;
}

/** Why check c cannot apply to a test, or null: the reason of the first of its rules the test does not meet. */
export function checkWhy(reg: CheckRegistry, c: RegisteredCheck, t: { ols: boolean; pois: boolean; cl: string | null }): string | null {
  const met: Record<string, boolean> = { ols: t.ols, poisson: t.pois, ols_or_clustered: t.ols || !!t.cl, clustered: !!t.cl };
  const failed = c.applies.find((r) => !met[r]);
  return failed === undefined ? null : reg.applies[failed] ?? failed;
}

/** The palette's commands, one per check, listed once something is typed: `run` asks it of the test shown. */
export function checkItems(reg: CheckRegistry | null, run: (key: string) => void): PaletteItem[] {
  return (reg?.checks ?? []).map((c) => ({
    id: `check:${c.key}`, group: "Checks", label: c.name, hint: c.words, searchOnly: true,
    icon: <ListChecks size={15} />, run: () => run(c.key),
  }));
}
