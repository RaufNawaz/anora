// node web/scripts/sheet.check.ts — the Sheet identity (decision 12, docs/VISION_1_0.md Move 8) as tokens.css and the
// components carry it: every text pair at WCAG AA (4.5:1; 3:1 for a control's edge, the focus ring and the map's
// selection), each ratio written in tokens.css's contrast comment as measured here; flat edges (one shadow layer at
// most, small radii); the ochre seal on what is recorded and never on the map; the seven-cell mark in the header and
// the favicon; the two bundled faces pinned and latin only.
import { existsSync, readFileSync } from "node:fs";

const read = (p: string) => readFileSync(new URL(`../${p}`, import.meta.url), "utf8");
let bad = 0;
const fail = (msg: string) => { bad++; console.error(`FAIL ${msg}`); };

// --- the tokens of each theme ----------------------------------------------------------------------------------
const css = read("src/tokens.css");
const header = css.slice(0, css.indexOf(":root {"));
function block(sel: string): Record<string, string> {
  const i = css.indexOf(`${sel} {`);
  if (i < 0) { fail(`tokens.css has no ${sel} block`); return {}; }
  const body = css.slice(i, css.indexOf("\n}", i)).replace(/\/\*[\s\S]*?\*\//g, "");
  return Object.fromEntries([...body.matchAll(/(--[\w-]+):\s*([^;]+);/g)].map((m) => [m[1]!, m[2]!.trim()]));
}
const light = block(":root");
const themes = { light, dark: { ...light, ...block(':root[data-theme="dark"]') } };

type RGB = [number, number, number];
function resolve(t: Record<string, string>, v: string, depth = 0): string {
  const m = /^var\((--[\w-]+)\)$/.exec(v.trim());
  if (!m || depth > 8) return v;
  const next = t[m[1]!];
  if (next === undefined) { fail(`${m[1]} is not defined`); return "#000000"; }
  return resolve(t, next, depth + 1);
}
function rgba(v: string): [RGB, number] {
  let m = /^#([0-9a-f]{6})$/i.exec(v);
  if (m) return [[0, 2, 4].map((i) => parseInt(m![1]!.slice(i, i + 2), 16)) as RGB, 1];
  m = /^rgb\((\d+) (\d+) (\d+)(?: \/ ([\d.]+))?\)$/.exec(v);
  if (m) return [[+m[1]!, +m[2]!, +m[3]!], m[4] === undefined ? 1 : +m[4]];
  fail(`not a colour: "${v}"`);
  return [[0, 0, 0], 1];
}
const over = ([f, a]: [RGB, number], b: RGB): RGB => f.map((x, i) => Math.round(a * x + (1 - a) * b[i]!)) as RGB;
const lum = (c: RGB) => {
  const [r, g, b] = c.map((x) => { const s = x / 255; return s <= 0.03928 ? s / 12.92 : ((s + 0.055) / 1.055) ** 2.4; });
  return 0.2126 * r! + 0.7152 * g! + 0.0722 * b!;
};
const ratio = (a: RGB, b: RGB) => { const [x, y] = [lum(a), lum(b)].sort((p, q) => q - p); return (x! + 0.05) / (y! + 0.05); };

// [words, ground, need]; a ground of the form "a over b" is a translucent token laid over an opaque one.
const PAIRS: [string, string, number][] = [
  ["--text", "--surface", 4.5], ["--text", "--surface-sunk", 4.5], ["--text", "--surface-hover", 4.5], ["--text", "--bg", 4.5],
  ["--text-muted", "--surface", 4.5], ["--text-muted", "--surface-sunk", 4.5], ["--text-muted", "--surface-hover", 4.5],
  ["--accent", "--surface", 4.5], ["--accent", "--surface-sunk", 4.5], ["--accent-text", "--accent", 4.5],
  ["--text", "--accent-soft over --surface", 4.5], ["--accent", "--accent-soft over --surface", 4.5],
  ["--pill-text", "--pill", 4.5], ["--rail-mark-text", "--rail-mark", 4.5],
  ["--pass", "--pass-bg", 4.5], ["--warn", "--warn-bg", 4.5], ["--fail-text", "--fail-bg", 4.5],
  ["--seal-ink", "--seal", 4.5], ["--seal-text", "--surface", 4.5], ["--seal-text", "--surface-sunk", 4.5],
  ["--seal-text", "--seal-bg over --surface", 4.5],
  ["--map-label", "--map-plain", 4.5], ["--map-label", "--map-water", 4.5],
  // over the map, before the blur averages it, on the data's far end (light: the darkest class; dark: the brightest)
  ["--text", "--glass over --data-5", 4.5], ["--text-muted", "--glass over --data-5", 4.5],
  ["--text-muted", "--glass-sheet over --data-5", 4.5], ["--accent", "--glass-sheet over --data-5", 4.5],
  ["--border-control", "--surface", 3], ["--focus", "--surface", 3], ["--map-select", "--map-plain", 3],
];
const comment = { light: header.split(/\n \*\s+dark\s/)[0] ?? "", dark: header.split(/\n \*\s+dark\s/)[1] ?? "" };
for (const [name, t] of Object.entries(themes) as ["light" | "dark", Record<string, string>][]) {
  const colour = (k: string): RGB => {
    const [top, base] = k.split(" over ");
    return base ? over(rgba(resolve(t, t[top!] ?? "")), colour(base)) : rgba(resolve(t, t[k] ?? `var(${k})`))[0];
  };
  for (const [fg, bg, need] of PAIRS) {
    const r = ratio(colour(fg), colour(bg));
    const shown = r.toFixed(2);
    if (process.env.SHEET_PRINT) console.log(`${name}  ${fg} on ${bg}: ${shown}`);
    if (r < need) fail(`${name}: ${fg} on ${bg} is ${shown}:1, under ${need}`);
    else if (!comment[name].includes(shown)) fail(`${name}: ${fg} on ${bg} measures ${shown}:1, not written in tokens.css's contrast comment`);
  }
}

// --- flat edges ------------------------------------------------------------------------------------------------
for (const [name, t] of Object.entries(themes)) {
  for (const k of ["--shadow", "--shadow-sheet"]) {
    const v = resolve(t, t[k] ?? "");
    if (v.replace(/\([^)]*\)/g, "").includes(",")) fail(`${name}: ${k} has more than one layer: ${v}`);
  }
  if (!/transparent|^none$/.test(resolve(t, t["--shadow-1"] ?? ""))) fail(`${name}: --shadow-1 casts a shadow: ${t["--shadow-1"]}`);
}
for (const [k, most] of [["--radius-sm", 3], ["--radius", 4], ["--radius-lg", 6]] as const) {
  if (parseFloat(light[k] ?? "99") > most) fail(`${k} is ${light[k]}, the survey sheet's is at most ${most}px`);
}
for (const f of ["app.css", "conjecture.css", "data.css", "rail.css", "outputs.css", "settings.css", "code.css", "ai.css"]) {
  for (const m of read(`src/${f}`).matchAll(/box-shadow:([^;]*);/g)) {
    if (/rgb\(/.test(m[1]!)) fail(`${f}: a shadow of its own, not a token: box-shadow:${m[1]}`);
  }
}

// --- the seal: on what is recorded, never on the map -----------------------------------------------------------
for (const [name, t] of Object.entries(themes)) {
  for (const k of ["--seal", "--seal-ink", "--seal-text", "--seal-bg", "--pill", "--pill-text", "--font-serif"]) {
    if (!(k in t)) fail(`${name}: ${k} is missing`);
  }
  const ochre = new Set(["--seal", "--seal-text"].map((k) => resolve(t, t[k] ?? "").toLowerCase()));
  for (const [k, v] of Object.entries(t)) {
    if (/^--(map|data|div|biv|cat)/.test(k) && ochre.has(resolve(t, v).toLowerCase())) fail(`${name}: ${k} is the seal's ochre (${v}): ochre never goes on the map`);
  }
}
const app = read("src/app.css");
const listed = app.slice(0, app.indexOf("*/"));
for (const c of [".seal", ".seal-soft", ".mark"]) if (!listed.includes(c)) fail(`app.css's header does not list ${c} among the stable class names`);
const SEALED: [string, RegExp, string][] = [
  ["src/ResultCard.tsx", /className="tag seal"[^>]*>Test #\{e\.id\}/, "the test's id"],
  ["src/ResultCard.tsx", /className="tag seal-soft"[^>]*>recorded \{when\}/, "the time it was recorded"],
  ["src/Log.tsx", /className="cj-hash seal-soft"/, "the log's last hash"],
  ["src/Plan.tsx", /className="plan-seal seal"/, "the sealed plan's mark"],
  ["src/Plan.tsx", /className="num seal-soft"\>\{st\.sealed_sha256\}/, "the sealed plan's SHA-256"],
  ["src/ParentMap.tsx", /className="match-by seal-soft"/, "who confirmed a parent mapping"],
];
for (const [f, re, what] of SEALED) if (!re.test(read(f))) fail(`${f}: ${what} carries no seal class`);
for (const f of ["src/MapView.tsx", "src/basemap.ts", "src/figure.ts", "src/Maps.tsx", "src/Data.tsx"]) {
  if (/--seal/.test(read(f))) fail(`${f} reads a seal token: ochre never goes on the map or into a figure`);
}

// --- the mark and the faces ------------------------------------------------------------------------------------
if (!existsSync(new URL("../src/Mark.tsx", import.meta.url))) fail("src/Mark.tsx (the seven-cell mark) is missing");
else {
  const mark = read("src/Mark.tsx");
  if ((mark.match(/\bM[\d.]+ [\d.]+(?: L[\d.]+ [\d.]+){5}Z/g) ?? []).length < 7) fail("Mark.tsx does not draw seven hexagonal cells");
  if (!/var\(--seal\)/.test(read("src/app.css"))) fail("app.css does not fill the mark's centre with --seal");
}
if (!/<Mark\b/.test(read("src/App.tsx"))) fail("the header does not draw <Mark />");
if (/\.title-row::before/.test(app)) fail("app.css still draws the old hexagon (.title-row::before)");
const icon = decodeURIComponent(/<link rel="icon" href="([^"]+)"/.exec(read("index.html"))?.[1] ?? "");
const outer = /const OUTER = "([^"]+)"/.exec(existsSync(new URL("../src/Mark.tsx", import.meta.url)) ? read("src/Mark.tsx") : "")?.[1];
const centre = /const CENTRE = "([^"]+)"/.exec(existsSync(new URL("../src/Mark.tsx", import.meta.url)) ? read("src/Mark.tsx") : "")?.[1];
// At 16 px the inner lines drop: the favicon is Mark.tsx's outline and its ochre centre.
if (!icon.startsWith("data:image/svg+xml") || !/#C8862A/i.test(icon) || !outer || !centre || !icon.includes(outer) || !icon.includes(centre)) {
  fail("index.html's favicon is not the mark at 16 px (Mark.tsx's outline with the ochre centre)");
}
const pkg = JSON.parse(read("package.json")) as { dependencies: Record<string, string> };
for (const p of ["@fontsource-variable/source-serif-4", "@fontsource-variable/geist-mono"]) {
  if (!/^\d+\.\d+\.\d+$/.test(pkg.dependencies[p] ?? "")) fail(`package.json: ${p} is not pinned to an exact version (${pkg.dependencies[p]})`);
}
const fonts = existsSync(new URL("../src/fonts.css", import.meta.url)) ? read("src/fonts.css") : "";
const files = [...fonts.matchAll(/url\("([^"]+)"\)/g)].map((m) => m[1]!);
if (files.length !== 3 || files.some((f) => !/-latin-[\w-]+\.woff2$/.test(f))) fail(`fonts.css: want the three latin files (serif roman and italic, mono), have ${files.join(", ") || "none"}`);
if (!/import "\.\/fonts\.css";/.test(read("src/main.tsx"))) fail("main.tsx does not import fonts.css");

if (bad) { console.error(`${bad} Sheet check(s) failed`); process.exit(1); }
console.log(`sheet: ${PAIRS.length} pairs at AA in both themes and written down; flat edges; the seal on ${SEALED.length} recorded things, none on the map; the mark; the faces pinned, latin`);
