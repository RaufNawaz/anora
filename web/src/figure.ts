// A map as a figure for a paper or a slide: the map at a journal's column width (or a slide's
// size) with its key, a scale bar, the projection named, and the source and licence line composed
// onto it. PNG is the map as drawn (MapView renders it off-screen at the figure's size, deck.gl's
// hexagons included) at 300 dpi or at screen resolution; SVG and PDF draw the frame's units as
// vectors (no basemap: its tiles are not ours to redraw), with the same key and lines.
//
// Everything outside the map is one list of shapes (rectangles, lines, paths, text) in CSS pixels,
// drawn by three small writers: a 2D canvas, SVG, and PDF (written here: one page, the standard
// Helvetica fonts, no dependency). Text is set in Helvetica/Arial in all three, so a PDF and an
// SVG opened on another machine look as the PNG does. No north arrow: the map is never rotated.
import type { FigureKey } from "./Maps";
import type { UnitFeatureCollection } from "./api";
import type { BBox } from "./types";

export type Format = "png" | "svg" | "pdf";
export interface Preset { id: "single" | "double" | "slide"; label: string; widthIn?: number; px?: [number, number] }
/** The figure sizes offered: print widths in inches, or a slide in pixels. */
export const PRESETS: Preset[] = [
  { id: "single", label: "Journal, single column (3.5 in)", widthIn: 3.5 },
  { id: "double", label: "Journal, double column (7 in)", widthIn: 7 },
  { id: "slide", label: "Slide (1920 × 1080 px)", px: [1920, 1080] },
];
/** CSS pixels per inch: the figure is laid out in CSS pixels, then scaled to the resolution. */
const CSS_DPI = 96;
/** The projection line printed on every figure (the map is Web Mercator, as on screen). */
export const PROJECTION = "Projection: Web Mercator (EPSG:3857)";
const FONT = "Helvetica, Arial, sans-serif";

export interface Colours { page: string; text: string; muted: string; land: string; frame: string; none: string }

export type Prim =
  | { k: "rect"; x: number; y: number; w: number; h: number; fill?: string; stroke?: string; sw?: number; hatch?: string }
  | { k: "path"; rings: [number, number][][]; fill?: string; stroke?: string; sw?: number; hatch?: string }
  | { k: "line"; pts: [number, number][]; stroke: string; sw: number }
  | { k: "text"; x: number; y: number; s: string; size: number; bold?: boolean; color: string; align?: "left" | "center" | "right" }
  | { k: "clip"; x: number; y: number; w: number; h: number }
  | { k: "unclip" };

/** The hatch's spacing (CSS px) in the key's swatch and on the map, as the map draws it. */
const HATCH_GAP = 5;
const MAP_HATCH_GAP = 10;

// --- measuring and wrapping ----------------------------------------------------------------------

let measurer: CanvasRenderingContext2D | null = null;
function textWidth(s: string, size: number, bold = false): number {
  measurer ??= document.createElement("canvas").getContext("2d");
  if (!measurer) return s.length * size * 0.55;
  measurer.font = `${bold ? "bold " : ""}${size}px ${FONT}`;
  return measurer.measureText(s).width;
}

function wrap(s: string, width: number, size: number, bold = false): string[] {
  const lines: string[] = [];
  let line = "";
  for (const word of s.split(/\s+/).filter(Boolean)) {
    const next = line ? `${line} ${word}` : word;
    if (line && textWidth(next, size, bold) > width) {
      lines.push(line);
      line = word;
    } else line = next;
  }
  if (line) lines.push(line);
  return lines;
}

/** Text wrapped to a width at (x, y): its shapes, and the y below it. */
function para(out: Prim[], s: string, x: number, y: number, w: number, size: number, color: string, bold = false): number {
  for (const l of wrap(s, w, size, bold)) {
    y += size * 1.25;
    out.push({ k: "text", x, y: y - size * 0.3, s: l, size, bold, color });
  }
  return y;
}

// --- the key and the lines -----------------------------------------------------------------------

/** The key drawn in a column of width w from (x, y): its shapes and its height. */
function keyBlock(key: FigureKey, x: number, y0: number, w: number, c: Colours): { prims: Prim[]; h: number } {
  const out: Prim[] = [];
  let y = para(out, key.title, x, y0, w, 10, c.text, true);
  y = para(out, key.kind, x, y, w, 8, c.muted);
  y += 4;
  const row = (color: string | null, text: string, n: number) => {
    const sw = 18, sh = 9;
    const lines = wrap(text, w - sw - 6 - 30, 8);
    out.push({ k: "rect", x, y: y + 1, w: sw, h: sh, ...(color ? { fill: color } : { fill: c.land, hatch: c.none }), stroke: c.frame, sw: 0.5 });
    lines.forEach((l, i) => out.push({ k: "text", x: x + sw + 6, y: y + 8.5 + i * 10, s: l, size: 8, color: c.text }));
    out.push({ k: "text", x: x + w, y: y + 8.5, s: n.toLocaleString("en-US"), size: 8, color: c.muted, align: "right" });
    y += Math.max(12, lines.length * 10 + 2);
  };
  for (const r of key.rows ?? []) row(r.color, r.text, r.n);
  if (key.grid) {
    const cell = 20;
    for (let yy = 0; yy < 3; yy++) {
      for (let xx = 0; xx < 3; xx++) {
        const i = yy * 3 + xx;
        const cx = x + xx * cell, cy = y + (2 - yy) * cell;
        const fill = key.grid.colors[i]!;
        out.push({ k: "rect", x: cx, y: cy, w: cell, h: cell, fill, stroke: c.page, sw: 0.5 });
        out.push({ k: "text", x: cx + cell / 2, y: cy + cell / 2 + 2.5, s: String(key.grid.counts[i]), size: 7, color: luminance(fill) > 0.18 ? "#111111" : "#ffffff", align: "center" });
      }
    }
    let ty = y - 2;
    ty = para(out, key.grid.up, x + 3 * cell + 8, ty, w - 3 * cell - 8, 8, c.text);
    ty = para(out, key.grid.across, x + 3 * cell + 8, ty + 2, w - 3 * cell - 8, 8, c.text);
    y = Math.max(y + 3 * cell, ty) + 4;
  }
  row(null, key.noData.text, key.noData.n);
  for (const n of key.notes) y = para(out, n, x, y, w, 8, c.text);
  y = para(out, key.source, x, y + 2, w, 8, c.muted);
  return { prims: out, h: y - y0 };
}

/** The projection and the source and licence line, wrapped to w. */
function infoBlock(lines: string[], x: number, y0: number, w: number, c: Colours): { prims: Prim[]; h: number } {
  const out: Prim[] = [];
  let y = y0;
  for (const l of lines) y = para(out, l, x, y, w, 7.5, c.muted);
  return { prims: out, h: y - y0 };
}

/** A metric scale bar in the map's lower left corner: a round length near a quarter of its width. */
export function scaleBar(map: { x: number; y: number; w: number; h: number }, metresPerPx: number, c: Colours): Prim[] {
  if (!(metresPerPx > 0)) return [];
  const most = (metresPerPx * map.w) / 4;
  const p = 10 ** Math.floor(Math.log10(most));
  const m = [5, 2, 1].map((f) => f * p).find((v) => v <= most) ?? p;
  const len = m / metresPerPx;
  const label = m >= 1000 ? `${(m / 1000).toLocaleString("en-US")} km` : `${m} m`;
  const x = map.x + 8, y = map.y + map.h - 8;
  const lw = textWidth(label, 7.5);
  return [
    { k: "rect", x: x - 4, y: y - 17, w: Math.max(len, lw) + 8, h: 21, fill: c.page },
    { k: "line", pts: [[x, y - 4], [x, y], [x + len, y], [x + len, y - 4]], stroke: c.text, sw: 1 },
    { k: "text", x, y: y - 6, s: label, size: 7.5, color: c.text },
  ];
}

export interface Layout { W: number; H: number; map: { x: number; y: number; w: number; h: number }; prims: Prim[] }

/** Where the map, the key and the lines go: below the map on a journal figure (side by side when
 * the figure is wide enough), beside it on a slide. `aspect` is the map's height over its width. */
export function layout(preset: Preset, aspect: number, key: FigureKey | null, lines: string[], c: Colours): Layout {
  const pad = 12, gap = 12;
  if (preset.px) {
    const W = preset.px[0] / 2, H = preset.px[1] / 2;
    const side = 230;
    const map = { x: pad, y: pad, w: W - 2 * pad - gap - side, h: H - 2 * pad };
    const sx = map.x + map.w + gap;
    const k = key ? keyBlock(key, sx, pad - 4, side, c) : { prims: [], h: 0 };
    const placed = infoBlock(lines, sx, H - pad - infoBlock(lines, sx, 0, side, c).h, side, c);
    return { W, H, map, prims: [{ k: "rect", x: 0, y: 0, w: W, h: H, fill: c.page }, ...k.prims, ...placed.prims] };
  }
  const W = Math.round(preset.widthIn! * CSS_DPI);
  const mw = W - 2 * pad;
  const map = { x: pad, y: pad, w: mw, h: Math.round(mw * Math.min(1.25, Math.max(0.55, aspect))) };
  const top = map.y + map.h + gap - 4;
  let foot: Prim[];
  let fh: number;
  if (W >= 500 && key) {
    const kw = Math.round((mw - gap) * 0.55);
    const k = keyBlock(key, pad, top, kw, c);
    const i = infoBlock(lines, pad + kw + gap, top, mw - kw - gap, c);
    foot = [...k.prims, ...i.prims];
    fh = Math.max(k.h, i.h);
  } else {
    const k = key ? keyBlock(key, pad, top, mw, c) : { prims: [], h: 0 };
    const i = infoBlock(lines, pad, top + k.h + (key ? 6 : 0), mw, c);
    foot = [...k.prims, ...i.prims];
    fh = k.h + (key ? 6 : 0) + i.h;
  }
  const H = Math.ceil(top + fh + pad);
  return { W, H, map, prims: [{ k: "rect", x: 0, y: 0, w: W, h: H, fill: c.page }, ...foot] };
}

/** The frame around the map, drawn last. */
export const frame = (m: Layout["map"], c: Colours): Prim => ({ k: "rect", x: m.x, y: m.y, w: m.w, h: m.h, stroke: c.frame, sw: 0.75 });

// --- the map as vectors --------------------------------------------------------------------------

const mercY = (lat: number) => (Math.log(Math.tan(Math.PI / 4 + (Math.max(-85, Math.min(85, lat)) * Math.PI) / 360)) * 180) / Math.PI;

export interface VectorLevel { fc: UnitFeatureCollection; fill: (id: string) => string | null; hatch: (id: string) => boolean; stroke: string; sw: number }

/** The levels' units as paths in the map's rectangle, the view `b` fitted inside it (as MapLibre
 * fits bounds), and the metres per CSS pixel at its centre. Points closer than a third of a pixel
 * to the last one kept are dropped: invisible, and they would only swell the file. */
export function vectorMap(levels: VectorLevel[], b: BBox, map: Layout["map"], c: Colours): { prims: Prim[]; metresPerPx: number } {
  const [w, s, e, n] = b;
  const y0 = mercY(s), y1 = mercY(n);
  const k = Math.min(map.w / (e - w), map.h / (y1 - y0));
  const cx = (w + e) / 2, cy = (y0 + y1) / 2;
  const px = (lon: number, lat: number): [number, number] => [map.x + map.w / 2 + (lon - cx) * k, map.y + map.h / 2 - (mercY(lat) - cy) * k];
  const out: Prim[] = [{ k: "clip", ...map }, { k: "rect", ...map, fill: c.land }];
  for (const lv of levels) {
    const lines: Prim[] = [];
    for (const f of lv.fc.features) {
      if (!f.geometry) continue;
      const polys = f.geometry.type === "Polygon" ? [f.geometry.coordinates] : f.geometry.coordinates;
      const rings: [number, number][][] = [];
      let inside = false;
      for (const poly of polys) {
        for (const ring of poly) {
          const pts: [number, number][] = [];
          for (const p of ring) {
            const q = px(p[0]!, p[1]!);
            const last = pts[pts.length - 1];
            if (last && Math.abs(q[0] - last[0]) < 0.33 && Math.abs(q[1] - last[1]) < 0.33) continue;
            pts.push(q);
            if (!inside && q[0] >= map.x && q[0] <= map.x + map.w && q[1] >= map.y && q[1] <= map.y + map.h) inside = true;
          }
          if (pts.length >= 3) rings.push(pts);
        }
      }
      if (!rings.length || !inside) continue;
      const id = String(f.properties?.unit_id);
      const fill = lv.fill(id);
      if (fill || lv.hatch(id)) out.push({ k: "path", rings, ...(fill ? { fill } : {}), ...(lv.hatch(id) ? { hatch: c.none } : {}) });
      lines.push({ k: "path", rings, stroke: lv.stroke, sw: lv.sw });
    }
    out.push(...lines);
  }
  out.push({ k: "unclip" });
  const lat = (Math.atan(Math.sinh((cy * Math.PI) / 180)) * 180) / Math.PI;
  return { prims: out, metresPerPx: (111319.49 * Math.cos((lat * Math.PI) / 180)) / k };
}

// --- colour --------------------------------------------------------------------------------------

function rgbOf(hex: string): [number, number, number] {
  const h = hex.trim().replace("#", "");
  const full = h.length === 3 ? h.split("").map((x) => x + x).join("") : h.slice(0, 6);
  const v = parseInt(full, 16);
  return Number.isFinite(v) ? [(v >> 16) & 255, (v >> 8) & 255, v & 255] : [128, 128, 128];
}
const toHex = (c: number[]) => `#${c.map((v) => Math.round(v).toString(16).padStart(2, "0")).join("")}`;

/** `top` at opacity `a` over `under`, as one opaque colour (PDF and SVG then need no transparency). */
export function over(top: string, under: string, a: number): string {
  const t = rgbOf(top), u = rgbOf(under);
  return toHex(t.map((v, i) => v * a + u[i]! * (1 - a)));
}

/** WCAG relative luminance of a #rrggbb colour (0 to 1). */
export function luminance(hex: string): number {
  const [r, g, b] = rgbOf(hex).map((v) => { const x = v / 255; return x <= 0.04045 ? x / 12.92 : ((x + 0.055) / 1.055) ** 2.4; });
  return 0.2126 * r! + 0.7152 * g! + 0.0722 * b!;
}

// --- the writers ---------------------------------------------------------------------------------

/** Diagonal lines over a box, for a hatch (the caller clips them to the shape). */
function hatchLines(x0: number, y0: number, x1: number, y1: number, gap: number): [number, number, number, number][] {
  const out: [number, number, number, number][] = [];
  const h = y1 - y0;
  for (let x = Math.floor((x0 - h) / gap) * gap; x <= x1; x += gap) out.push([x, y1, x + h, y0]);
  return out;
}

function bboxOf(p: Prim): [number, number, number, number] {
  if (p.k === "rect") return [p.x, p.y, p.x + p.w, p.y + p.h];
  if (p.k !== "path") return [0, 0, 0, 0];
  let a = Infinity, b = Infinity, c = -Infinity, d = -Infinity;
  for (const r of p.rings) for (const [x, y] of r) { a = Math.min(a, x); b = Math.min(b, y); c = Math.max(c, x); d = Math.max(d, y); }
  return [a, b, c, d];
}

/** Paint the primitives on a canvas (the PNG writer); toSvg and toPdf draw the same list. */
export function drawCanvas(ctx: CanvasRenderingContext2D, prims: Prim[]) {
  const shape = (p: Prim) => {
    ctx.beginPath();
    if (p.k === "rect") ctx.rect(p.x, p.y, p.w, p.h);
    else if (p.k === "path") for (const r of p.rings) { r.forEach(([x, y], i) => (i ? ctx.lineTo(x, y) : ctx.moveTo(x, y))); ctx.closePath(); }
  };
  for (const p of prims) {
    if (p.k === "clip") { ctx.save(); ctx.beginPath(); ctx.rect(p.x, p.y, p.w, p.h); ctx.clip(); continue; }
    if (p.k === "unclip") { ctx.restore(); continue; }
    if (p.k === "text") {
      ctx.font = `${p.bold ? "bold " : ""}${p.size}px ${FONT}`;
      ctx.fillStyle = p.color;
      ctx.textAlign = p.align ?? "left";
      ctx.textBaseline = "alphabetic";
      ctx.fillText(p.s, p.x, p.y);
      continue;
    }
    if (p.k === "line") {
      ctx.beginPath();
      p.pts.forEach(([x, y], i) => (i ? ctx.lineTo(x, y) : ctx.moveTo(x, y)));
      ctx.strokeStyle = p.stroke; ctx.lineWidth = p.sw; ctx.lineJoin = "round"; ctx.stroke();
      continue;
    }
    shape(p);
    if (p.fill) { ctx.fillStyle = p.fill; ctx.fill("evenodd"); }
    if (p.hatch) {
      ctx.save(); ctx.clip("evenodd");
      const [a, b, c, d] = bboxOf(p);
      ctx.beginPath();
      for (const [x0, y0, x1, y1] of hatchLines(a, b, c, d, p.k === "rect" ? HATCH_GAP : MAP_HATCH_GAP)) { ctx.moveTo(x0, y0); ctx.lineTo(x1, y1); }
      ctx.strokeStyle = p.hatch; ctx.lineWidth = 1; ctx.stroke();
      ctx.restore();
      shape(p);
    }
    if (p.stroke) { ctx.strokeStyle = p.stroke; ctx.lineWidth = p.sw ?? 1; ctx.lineJoin = "round"; ctx.stroke(); }
  }
}

const esc = (s: string) => s.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");
const f2 = (v: number) => String(Math.round(v * 100) / 100);
const ringsD = (rings: [number, number][][]) => rings.map((r) => `M${r.map(([x, y]) => `${f2(x)} ${f2(y)}`).join("L")}Z`).join("");

/** The primitives as an SVG document, `wIn` inches wide at print, laid out in a W x H viewBox; `meta` (the log's
 * place) as its metadata. */
export function toSvg(prims: Prim[], W: number, H: number, wIn: number, title: string, meta?: string): string {
  const out: string[] = [];
  let clips = 0;
  for (const p of prims) {
    if (p.k === "clip") { out.push(`<clipPath id="c${++clips}"><rect x="${f2(p.x)}" y="${f2(p.y)}" width="${f2(p.w)}" height="${f2(p.h)}"/></clipPath><g clip-path="url(#c${clips})">`); continue; }
    if (p.k === "unclip") { out.push("</g>"); continue; }
    if (p.k === "text") {
      const anchor = p.align === "right" ? "end" : p.align === "center" ? "middle" : "start";
      out.push(`<text x="${f2(p.x)}" y="${f2(p.y)}" font-size="${p.size}"${p.bold ? ' font-weight="bold"' : ""} fill="${p.color}" text-anchor="${anchor}">${esc(p.s)}</text>`);
      continue;
    }
    if (p.k === "line") { out.push(`<path d="M${p.pts.map(([x, y]) => `${f2(x)} ${f2(y)}`).join("L")}" fill="none" stroke="${p.stroke}" stroke-width="${p.sw}" stroke-linejoin="round"/>`); continue; }
    const d = p.k === "rect" ? `M${f2(p.x)} ${f2(p.y)}h${f2(p.w)}v${f2(p.h)}h${f2(-p.w)}Z` : ringsD(p.rings);
    if (p.fill) out.push(`<path d="${d}" fill="${p.fill}" fill-rule="evenodd"/>`);
    if (p.hatch) {
      const id = `h${++clips}`;
      const [a, b, c, e] = bboxOf(p);
      const l = hatchLines(a, b, c, e, p.k === "rect" ? HATCH_GAP : MAP_HATCH_GAP).map(([x0, y0, x1, y1]) => `M${f2(x0)} ${f2(y0)}L${f2(x1)} ${f2(y1)}`).join("");
      out.push(`<clipPath id="${id}"><path d="${d}" clip-rule="evenodd"/></clipPath><path d="${l}" stroke="${p.hatch}" stroke-width="1" clip-path="url(#${id})"/>`);
    }
    if (p.stroke) out.push(`<path d="${d}" fill="none" stroke="${p.stroke}" stroke-width="${p.sw ?? 1}" stroke-linejoin="round"/>`);
  }
  return `<?xml version="1.0" encoding="UTF-8"?>\n<svg xmlns="http://www.w3.org/2000/svg" width="${f2(wIn)}in" height="${f2((wIn * H) / W)}in" viewBox="0 0 ${W} ${H}" font-family="${FONT}">\n<title>${esc(title)}</title>\n${meta ? `<metadata id="anora-log">${esc(meta)}</metadata>\n` : ""}${out.join("\n")}\n</svg>\n`;
}

/** Windows-1252 bytes for the standard fonts' WinAnsiEncoding; a character outside it becomes "?". */
const WIN: Record<string, number> = { "€": 0x80, "‚": 0x82, "„": 0x84, "…": 0x85, "‘": 0x91, "’": 0x92, "“": 0x93, "”": 0x94, "•": 0x95, "–": 0x96, "—": 0x97, "−": 0x2d, "×": 0xd7 };
function pdfString(s: string): string {
  let out = "";
  for (const ch of s) {
    const code = WIN[ch] ?? ch.codePointAt(0)!;
    const b = code < 0x20 || code > 0xff || (code >= 0x7f && code < 0xa0 && !(ch in WIN)) ? 0x3f : code;
    out += b === 0x28 || b === 0x29 || b === 0x5c ? `\\${String.fromCharCode(b)}` : String.fromCharCode(b);
  }
  return `(${out})`;
}

const pdfRgb = (hex: string, op: string) => `${rgbOf(hex).map((v) => f2(v / 255)).join(" ")} ${op}`;

/** One page, W x H CSS pixels at 0.75 pt each, flipped so y runs down as in the other writers; `meta` (the log's
 * place) as the document information's Subject. */
export function toPdf(prims: Prim[], W: number, H: number, title: string, meta?: string): Uint8Array {
  const c: string[] = [`0.75 0 0 -0.75 0 ${f2(H * 0.75)} cm`, "1 J 1 j"];
  const path = (p: Prim) => {
    if (p.k === "rect") c.push(`${f2(p.x)} ${f2(p.y)} ${f2(p.w)} ${f2(p.h)} re`);
    else if (p.k === "path") for (const r of p.rings) c.push(`${r.map(([x, y], i) => `${f2(x)} ${f2(y)} ${i ? "l" : "m"}`).join(" ")} h`);
  };
  for (const p of prims) {
    if (p.k === "clip") { c.push(`q ${f2(p.x)} ${f2(p.y)} ${f2(p.w)} ${f2(p.h)} re W n`); continue; }
    if (p.k === "unclip") { c.push("Q"); continue; }
    if (p.k === "text") {
      const dx = p.align === "right" ? -textWidth(p.s, p.size, p.bold) : p.align === "center" ? -textWidth(p.s, p.size, p.bold) / 2 : 0;
      c.push(`BT ${pdfRgb(p.color, "rg")} /${p.bold ? "F2" : "F1"} ${p.size} Tf 1 0 0 -1 ${f2(p.x + dx)} ${f2(p.y)} Tm ${pdfString(p.s)} Tj ET`);
      continue;
    }
    if (p.k === "line") { c.push(`${pdfRgb(p.stroke, "RG")} ${p.sw} w ${p.pts.map(([x, y], i) => `${f2(x)} ${f2(y)} ${i ? "l" : "m"}`).join(" ")} S`); continue; }
    if (p.fill) { c.push(pdfRgb(p.fill, "rg")); path(p); c.push("f*"); }
    if (p.hatch) {
      c.push("q");
      path(p);
      c.push("W* n", `${pdfRgb(p.hatch, "RG")} 1 w`);
      const [a, b, cc, d] = bboxOf(p);
      for (const [x0, y0, x1, y1] of hatchLines(a, b, cc, d, p.k === "rect" ? HATCH_GAP : MAP_HATCH_GAP)) c.push(`${f2(x0)} ${f2(y0)} m ${f2(x1)} ${f2(y1)} l`);
      c.push("S Q");
    }
    if (p.stroke) { c.push(`${pdfRgb(p.stroke, "RG")} ${p.sw ?? 1} w`); path(p); c.push("S"); }
  }
  const stream = c.join("\n");
  const objs = [
    "<< /Type /Catalog /Pages 2 0 R >>",
    "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
    `<< /Type /Page /Parent 2 0 R /MediaBox [0 0 ${f2(W * 0.75)} ${f2(H * 0.75)}] /Resources << /Font << /F1 4 0 R /F2 5 0 R >> >> /Contents 6 0 R >>`,
    "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>",
    "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold /Encoding /WinAnsiEncoding >>",
    `<< /Length ${stream.length} >>\nstream\n${stream}\nendstream`,
    `<< /Title ${pdfString(title)}${meta ? ` /Subject ${pdfString(meta)}` : ""} /Producer (Anora) >>`,
  ];
  let pdf = "%PDF-1.4\n%âãÏÓ\n";
  const at: number[] = [];
  objs.forEach((o, i) => { at.push(pdf.length); pdf += `${i + 1} 0 obj\n${o}\nendobj\n`; });
  const xref = pdf.length;
  pdf += `xref\n0 ${objs.length + 1}\n0000000000 65535 f \n${at.map((o) => `${String(o).padStart(10, "0")} 00000 n \n`).join("")}`;
  pdf += `trailer\n<< /Size ${objs.length + 1} /Root 1 0 R /Info ${objs.length} 0 R >>\nstartxref\n${xref}\n%%EOF\n`;
  // Every character above is one byte (the strings are Windows-1252 already).
  return Uint8Array.from(pdf, (ch) => ch.charCodeAt(0));
}

// --- PNG resolution ------------------------------------------------------------------------------

const CRC = Array.from({ length: 256 }, (_, n) => {
  let c = n;
  for (let k = 0; k < 8; k++) c = c & 1 ? 0xedb88320 ^ (c >>> 1) : c >>> 1;
  return c >>> 0;
});
function crc32(b: Uint8Array): number {
  let c = 0xffffffff;
  for (const x of b) c = CRC[(c ^ x) & 255]! ^ (c >>> 8);
  return (c ^ 0xffffffff) >>> 0;
}

/** The PNG with a pHYs chunk after its header, so a word processor or a journal's system reads
 * its resolution (a canvas writes none, and 72 or 96 dpi is assumed). */
export function withDpi(png: Uint8Array, dpi: number): Uint8Array {
  const ppm = Math.round(dpi / 0.0254);
  const chunk = new Uint8Array(21);
  const v = new DataView(chunk.buffer);
  v.setUint32(0, 9);
  chunk.set([0x70, 0x48, 0x59, 0x73], 4);
  v.setUint32(8, ppm);
  v.setUint32(12, ppm);
  chunk[16] = 1;
  v.setUint32(17, crc32(chunk.subarray(4, 17)));
  const head = 8 + 25;
  const out = new Uint8Array(png.length + chunk.length);
  out.set(png.subarray(0, head));
  out.set(chunk, head);
  out.set(png.subarray(head), head + chunk.length);
  return out;
}

/** The PNG with a tEXt chunk (keyword, Latin-1 text) after its header, as `withDpi` adds pHYs: the log's place in
 * the file's metadata. A character outside Latin-1 becomes "?". */
export function withText(png: Uint8Array, keyword: string, text: string): Uint8Array {
  const body = Uint8Array.from(`${keyword}\0${text}`, (ch) => (ch.charCodeAt(0) > 0xff ? 0x3f : ch.charCodeAt(0)));
  const chunk = new Uint8Array(12 + body.length);
  const v = new DataView(chunk.buffer);
  v.setUint32(0, body.length);
  chunk.set([0x74, 0x45, 0x58, 0x74], 4);
  chunk.set(body, 8);
  v.setUint32(8 + body.length, crc32(chunk.subarray(4, 8 + body.length)));
  const head = 8 + 25;
  const out = new Uint8Array(png.length + chunk.length);
  out.set(png.subarray(0, head));
  out.set(chunk, head);
  out.set(png.subarray(head), head + chunk.length);
  return out;
}

/** Download a blob under `name`; the object URL is freed a second later, once the click has used it. */
export function save(name: string, data: Blob) {
  const url = URL.createObjectURL(data);
  const a = document.createElement("a");
  a.href = url;
  a.download = name;
  document.body.append(a);
  a.click();
  a.remove();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}
