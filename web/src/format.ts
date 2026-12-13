// Number and label formatting. Numbers the app counts use thousands separators and tabular
// figures (in CSS); text the server writes is shown as given.
import type { CheckRow, Codebook, Num, Project } from "./api";
import { placeName, type Classes } from "./classes";

const nf0 = new Intl.NumberFormat("en-US", { maximumFractionDigits: 0 });
const nf1 = new Intl.NumberFormat("en-US", { maximumFractionDigits: 1, minimumFractionDigits: 1 });
const nf2 = new Intl.NumberFormat("en-US", { maximumFractionDigits: 2, minimumFractionDigits: 2 });
const nf3 = new Intl.NumberFormat("en-US", { maximumFractionDigits: 3 });

/** An error's message, for a sentence (a thrown non-Error as text). */
export function message(e: unknown): string {
  return e instanceof Error ? e.message : String(e);
}

/** A data value as the legend, the card, the table browser and an axis show it: up to 3 decimals, with thousands separators. */
export function formatValue(v: number): string {
  return nf3.format(v);
}

/** A finite number from the log, else null (the log writes NaN and the infinities as text). */
export function num(v: Num | undefined): number | null {
  return typeof v === "number" && Number.isFinite(v) ? v : null;
}

/** The typographic minus for a leading "-" and an exponent's ("e-5"). */
export const minus = (s: string) => s.replace(/^-/, "−").replace(/e-/, "e−");

/** An estimate: d decimals, or 2 in exponent form for very large or small values; "—" when missing. */
export function fn(v: Num | undefined, d = 3): string {
  const x = num(v);
  if (x === null) return "—";
  return minus(Math.abs(x) >= 1e5 || (Math.abs(x) < 1e-3 && x !== 0) ? x.toExponential(2) : x.toFixed(d));
}

/** A p-value to 4 decimals, "< 0.0001" below that; "—" when missing. */
export function fp(p: Num | undefined): string {
  const x = num(p);
  return x === null ? "—" : x < 0.0001 ? "< 0.0001" : x.toFixed(4);
}

/** A variable's name with its transform: "log(1 + x)", "z(x)", "z(log(1 + x))". */
export function termName(label: string, tf: string): string {
  return tf === "log1p" ? `log(1 + ${label})` : tf === "z" ? `z(${label})` : tf === "log1p_z" ? `z(log(1 + ${label}))` : label;
}

/** The bounds of class k as words: "10 to under 20", the last "40 to 52" (after its place, for sd, box and
 * percentile classes). */
export function classText(c: Classes, k: number): string {
  const lo = c.breaks[k]!, place = placeName(c, k), at = place && `${place}: `;
  if (k < c.breaks.length - 1) return `${at}${formatValue(lo)} to under ${formatValue(c.breaks[k + 1]!)}`;
  return at + (lo === c.max ? formatValue(lo) : `${formatValue(lo)} to ${formatValue(c.max)}`);
}

/** A column's name as the codebook labels it, with its unit when one is recorded. */
export function columnTitle(c: Codebook | undefined, name: string): string {
  const label = c?.label?.trim() || name;
  return c?.unit?.trim() ? `${label} (${c.unit.trim()})` : label;
}

/** A dataset as a menu shows it: its title, else its key and file; and "by <level>" when a level is given
 * and the title does not already name it ("Air quality, by province" is left as it is for the level
 * "province or territory": its first word is enough). */
export function datasetTitle(d: { key: string; file: string; title?: string }, level?: string): string {
  const t = d.title?.trim() || `${d.key} (${d.file})`;
  const word = level?.trim().split(/\s+/)[0]?.toLowerCase();
  return level && word && !t.toLowerCase().includes(word) ? `${t}, by ${level.toLowerCase()}` : t;
}

/** A whole number with thousands separators (1,234). */
export function count(n: number): string {
  return nf0.format(n);
}

/** An area in km2: whole numbers from 1,000 up, one decimal from 10, two below. */
export function area(km2: number | null): string {
  if (km2 === null || !Number.isFinite(km2)) return "not recorded";
  if (km2 >= 1000) return nf0.format(km2);
  if (km2 >= 10) return nf1.format(km2);
  return nf2.format(km2);
}

/** One CSV cell: quoted where it holds a comma, quote or line break; text (not a number) that starts with = + - or @
 * gets a leading ' so a spreadsheet shows it rather than running it as a formula. */
export function csvCell(s: string): string {
  const t = /^[=+\-@]/.test(s) && !Number.isFinite(Number(s)) ? `'${s}` : s;
  return /[",\r\n]/.test(t) ? `"${t.replace(/"/g, '""')}"` : t;
}

/** The first letter in upper case, to start a sentence with server text; empty for null. */
export function capitalise(s: string | null | undefined): string {
  if (!s) return "";
  return s.charAt(0).toUpperCase() + s.slice(1);
}

/** A variable's readable label with its key after it when the label hides it ("PM2.5 · pm25_dist"): the key is
 * what code, the formula box and the recipe use, so a person can still find it after a rename. */
export function withKey(label: string, key: string): string {
  return !label || label === key ? key : `${label} · ${key}`;
}

/** "ids_and_geometry" -> "IDs and geometry". */
export function checkName(s: string): string {
  return capitalise(s.replace(/_/g, " ").replace(/\bids\b/gi, "IDs").replace(/\bid\b/gi, "ID"));
}

/** A noun with "a" or "an" before it, by how the word is said: "an admin 1", "a district", "a
 * union council", "an hour". A guess from the spelling, for level names; never for place names. */
export function withArticle(noun: string): string {
  const w = noun.trim().toLowerCase();
  const an = /^(hour|honest|honou?r|heir)/.test(w) ? true
    : /^(uni|use|usu|uti|eu|ewe|one\b|once)/.test(w) ? false
      : /^[aeiou]/.test(w);
  return `${an ? "an" : "a"} ${noun}`;
}

/** The label of a level for a count: the singular for one, else the plural. */
export function levelLabel(name: string | null, plural: string | null, n: number): string {
  const one = name ?? "unit";
  return capitalise(n === 1 ? one : plural ?? `${one}s`);
}

/** "1 part", "6 parts". */
export function plural(n: number, one: string, many = `${one}s`): string {
  return `${count(n)} ${n === 1 ? one : many}`;
}

/** The study area's name as the reader sees it in the header and on the level-0 tab: the user's
 * own label when the project has one, else the country's name (else its code). Never worded by
 * the app: the label is shown exactly as stored. */
export function areaName(p: Project): string {
  const label = p.study_area?.label?.trim();
  return label || p.country_name || p.country;
}

/** How many level-0 rows the frame keeps: the server's count, else the level-0 unit count. */
export function level0Rows(p: Project): number {
  return p.level0_rows ?? p.levels.find((l) => l.level === 0)?.n_units ?? 1;
}

/** A measured text split at its semicolons, one clause per line (one level, one quantity). The
 * text is otherwise shown exactly as the server wrote it: the server writes its own separators
 * and km², and a source's names (GADM's taluk "n.a. ( 2304)") must not be altered. */
export function measureClauses(s: string): string[] {
  return s.split(/;\s+/).map((x) => x.trim()).filter(Boolean);
}

const ORDER: Record<CheckRow["result"], number> = { FAIL: 0, warn: 1, pass: 2 };

/** FAIL first, then warn, then pass; the server's order within each. */
export function sortChecks(rows: CheckRow[]): CheckRow[] {
  return rows.map((r, i) => [r, i] as const)
    .sort((a, b) => (ORDER[a[0].result] ?? 1) - (ORDER[b[0].result] ?? 1) || a[1] - b[1])
    .map(([r]) => r);
}

/** Text for matching a typed name: lower case, accents and other marks removed, spaces folded. */
export function folded(s: string): string {
  return s.normalize("NFD").replace(/\p{M}/gu, "").toLowerCase().replace(/\s+/g, " ").trim();
}

/** An alternative-names field split into names: the sources separate them with "|". */
export function altNames(raw: string | null | undefined): string[] {
  if (!raw) return [];
  const seen = new Set<string>();
  const out: string[] = [];
  for (const part of raw.split("|")) {
    const t = part.trim();
    if (t && !seen.has(t)) {
      seen.add(t);
      out.push(t);
    }
  }
  return out;
}
