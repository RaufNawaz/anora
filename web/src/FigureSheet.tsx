// The figure sheet: the map as it is now, as a PNG (300 dpi or screen), an SVG or a PDF, at a
// journal's column width or a slide's size, with its key, scale bar, projection and the source
// and licence line composed in (figure.ts lays it out and writes it). Each file names the analysis log in its
// metadata (a PNG's tEXt Comment, an SVG's <metadata>, a PDF's Subject): the log's last line hash when drawn, and the
// test the map follows when the source names one; "Preview at true size" draws the same file at its printed width.
// Every colour is the app's own: the person's CSS and accent are set aside while they are read (withoutUserCss), and
// the PNG's map is drawn from a copy of the map's style with the colours their CSS gave put back (MapView's render).
import { useEffect, useMemo, useState, type Ref, type RefObject } from "react";
import { Eye, ImageDown } from "lucide-react";
import { api } from "./api";
import { cssVar } from "./basemap";
import { drawCanvas, frame, layout, PRESETS, PROJECTION, save, scaleBar, toPdf, toSvg, vectorMap, withDpi, withText, type Colours, type Format, type Preset, type VectorLevel } from "./figure";
import { capitalise } from "./format";
import type { MapHandle } from "./MapView";
import type { FigureKey } from "./Maps";
import { Failure, Sheet, SheetHead, type SheetSize } from "./Panels";
import { withoutUserCss } from "./settingsStore";
import { toast } from "./Toasts";

const PRINT_DPI = 300;
const SCREEN_DPI = 96;
/** A slide is 1920 x 1080 device pixels: its 960 x 540 CSS layout at twice the pixels. */
const SLIDE_RATIO = 2;

function colours(): Colours {
  return {
    page: cssVar("--surface") || "#ffffff", text: cssVar("--text") || "#000000", muted: cssVar("--text-muted") || "#555555",
    land: cssVar("--map-plain") || "#f3f4f6", frame: cssVar("--border-strong") || "#cccccc", none: cssVar("--data-none") || "#5b6372",
  };
}

const mercY = (lat: number) => (Math.log(Math.tan(Math.PI / 4 + (Math.max(-85, Math.min(85, lat)) * Math.PI) / 360)) * 180) / Math.PI;

export interface FigureSource {
  map: RefObject<MapHandle | null>;
  /** The key drawn with the map (null: the plain frame). */
  figureKey: () => FigureKey | null;
  /** The shown level as vectors (null: the hexagons, drawn in PNG only). */
  vector: () => VectorLevel[] | null;
  /** The boundaries' credit, for a vector figure (which has no basemap to credit). */
  boundaries: string;
  /** The file's name, without its extension. */
  name: string;
  /** The logged test the map shows, if any (its id goes into the file's metadata). */
  logId?: () => string | null;
}

/** The metadata line: the test the map shows, if any, and the log's last line hash when the figure was drawn. */
export function figureMeta(src: FigureSource, last: string | null | undefined): string {
  const id = src.logId?.();
  return `Anora analysis log (analyses/log.jsonl): ${id ? `test ${id}; ` : ""}${last ? `last line SHA-256 ${last}` : "no logged test yet"}`;
}

export interface Drawn { file: string; blob: Blob; w: number; h: number; /** Its printed width in CSS pixels (96 an inch). */ cssW: number }

/** Render and save a figure; returns the file's name and its size in pixels. */
export async function exportFigure(src: FigureSource, format: Format, preset: Preset, dpi: number, meta?: string): Promise<{ file: string; w: number; h: number }> {
  const d = await drawFigure(src, format, preset, dpi, meta);
  save(d.file, d.blob);
  return { file: d.file, w: d.w, h: d.h };
}

/** Render a figure as a file's bytes, with meta in its metadata. */
export async function drawFigure(src: FigureSource, format: Format, preset: Preset, dpi: number, meta?: string): Promise<Drawn> {
  const v = src.map.current?.view();
  if (!v) throw new Error("the map is not ready");
  // The app's own colours: exports ignore the person's CSS and accent.
  // shortcut: SVG and PDF draw a level's units only, not the hexagons (tens of thousands of cells)
  // nor the basemap; draw the cells as merged class areas if a vector hexagon figure is asked for.
  const { c, key, vector } = withoutUserCss(() => ({ c: colours(), key: src.figureKey(), vector: format === "png" ? null : src.vector() }));
  const [w, s, e, n] = v.bounds;
  const aspect = (mercY(n) - mercY(s)) / (e - w);
  if (format !== "png" && !vector) throw new Error("the hexagons are drawn in PNG only");
  const credit = format === "png" ? v.credit || src.boundaries : `${src.boundaries}. Vector figure: units only, no basemap`;
  const L = layout(preset, aspect, key, [`${PROJECTION}.`, credit], c);
  const file = `${src.name}-${preset.id}.${format}`;
  const title = `${src.name}: map`;
  if (format === "png") {
    const ratio = preset.px ? SLIDE_RATIO : dpi / SCREEN_DPI;
    const shot = await src.map.current!.render(L.map.w, L.map.h, ratio);
    const out = document.createElement("canvas");
    out.width = Math.round(L.W * ratio);
    out.height = Math.round(L.H * ratio);
    const ctx = out.getContext("2d")!;
    ctx.scale(ratio, ratio);
    drawCanvas(ctx, L.prims);
    ctx.drawImage(shot.canvas, L.map.x, L.map.y, L.map.w, L.map.h);
    drawCanvas(ctx, [...scaleBar(L.map, shot.metresPerPx, c), frame(L.map, c)]);
    const blob = await new Promise<Blob | null>((r) => out.toBlob(r, "image/png"));
    if (!blob) throw new Error("the browser could not write the PNG");
    const dpiBytes = withDpi(new Uint8Array(await blob.arrayBuffer()), preset.px ? SCREEN_DPI * SLIDE_RATIO : dpi);
    const bytes = meta ? withText(dpiBytes, "Comment", meta) : dpiBytes;
    return { file, blob: new Blob([bytes as BlobPart], { type: "image/png" }), w: out.width, h: out.height, cssW: out.width / ratio };
  }
  const vm = vectorMap(vector!, v.bounds, L.map, c);
  const prims = [...L.prims, ...vm.prims, ...scaleBar(L.map, vm.metresPerPx, c), frame(L.map, c)];
  const wIn = preset.widthIn ?? L.W / SCREEN_DPI;
  const blob = format === "svg" ? new Blob([toSvg(prims, L.W, L.H, wIn, title, meta)], { type: "image/svg+xml" })
    : new Blob([toPdf(prims, L.W, L.H, title, meta) as BlobPart], { type: "application/pdf" });
  return { file, blob, w: L.W, h: L.H, cssW: wIn * SCREEN_DPI };
}

/** The figure sheet: size, format and title; the file is drawn and saved in the browser (no request). */
export function FigureSheet(props: {
  titleRef: Ref<HTMLHeadingElement>;
  size?: SheetSize;
  onClose: () => void;
  announce: (t: string) => void;
  source: FigureSource;
  hexagons: boolean;
}) {
  const [format, setFormat] = useState<Format>("png");
  const [presetId, setPresetId] = useState<Preset["id"]>("double");
  const [dpi, setDpi] = useState(PRINT_DPI);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [last, setLast] = useState<string | null>(null);
  const [preview, setPreview] = useState<{ url: string; cssW: number; file: string; pdf: boolean } | null>(null);
  const preset = PRESETS.find((p) => p.id === presetId)!;
  // The log's last line hash, for the files' metadata (a frame folder or a failed read: none named).
  useEffect(() => {
    api.analyses().then((a) => setLast(a.chain?.last ?? null)).catch(() => setLast(null));
  }, []);
  // A preview is of the choices it was drawn with: a new choice drops it, and its object URL is freed.
  useEffect(() => () => { if (preview) URL.revokeObjectURL(preview.url); }, [preview]);
  useEffect(() => setPreview(null), [format, presetId, dpi]);
  const vectorOff = props.hexagons;
  const size = useMemo(() => {
    if (preset.px) return `${preset.px[0]} × ${preset.px[1]} px`;
    const w = preset.widthIn!;
    return format === "png" ? `${w} in wide, ${Math.round(w * dpi)} px at ${dpi} dpi` : `${w} in wide`;
  }, [preset, format, dpi]);

  async function run() {
    setBusy(true);
    setError(null);
    props.announce("Drawing the figure.");
    try {
      const r = await exportFigure(props.source, format, preset, dpi, figureMeta(props.source, last));
      props.announce(`Figure saved as ${r.file}.`);
      toast(`Figure saved: ${r.file}`);
    } catch (e) {
      const m = e instanceof Error ? e.message : String(e);
      setError(capitalise(m));
      toast("The figure was not saved", false);
    } finally {
      setBusy(false);
    }
  }

  async function showPreview() {
    setBusy(true);
    setError(null);
    try {
      // A PDF is previewed as the same vectors in SVG: the page's policy embeds no object (object-src 'none').
      const d = await drawFigure(props.source, format === "pdf" ? "svg" : format, preset, dpi, figureMeta(props.source, last));
      setPreview({ url: URL.createObjectURL(d.blob), cssW: d.cssW, file: d.file.replace(/\.svg$/, `.${format}`), pdf: format === "pdf" });
      props.announce(`The figure is shown at its true size, ${Math.round(d.cssW)} CSS pixels wide.`);
    } catch (e) {
      setError(capitalise(e instanceof Error ? e.message : String(e)));
    } finally {
      setBusy(false);
    }
  }

  const radio = <T extends string | number>(name: string, value: T, cur: T, set: (v: T) => void, label: string, disabled = false, note?: string) => (
    <label className="choice">
      <input type="radio" name={name} value={String(value)} checked={cur === value} disabled={disabled} onChange={() => set(value)} />
      {" "}{label}{note ? <span className="muted"> ({note})</span> : null}
    </label>
  );

  return (
    <Sheet className="figure-sheet" labelledBy="figure-title" busy={busy} size={props.size}
      head={<SheetHead kicker="The map as a figure" title="Figure" titleId="figure-title" titleRef={props.titleRef}
        closeLabel="Close the figure sheet" onClose={props.onClose} size={props.size} what="figure sheet" />}>
      <form className="data-form figure-form" onSubmit={(e) => { e.preventDefault(); void run(); }}>
        <fieldset className="field">
          <legend>Format</legend>
          {radio("fig-format", "png", format, setFormat, "PNG", false, "the map as drawn, basemap included")}
          {radio("fig-format", "svg", format, setFormat, "SVG", vectorOff, vectorOff ? "not for the hexagons: a level's units only" : "vectors: the units, no basemap")}
          {radio("fig-format", "pdf", format, setFormat, "PDF", vectorOff, vectorOff ? "not for the hexagons: a level's units only" : "vectors: the units, no basemap")}
        </fieldset>
        <fieldset className="field">
          <legend>Size</legend>
          {PRESETS.map((p) => <div key={p.id}>{radio("fig-size", p.id, presetId, setPresetId, p.label)}</div>)}
        </fieldset>
        <fieldset className="field">
          <legend>Resolution</legend>
          {radio("fig-dpi", PRINT_DPI, dpi, setDpi, "300 dpi, for print", format !== "png" || !!preset.px)}
          {radio("fig-dpi", SCREEN_DPI, dpi, setDpi, "Screen, 96 dpi", format !== "png" || !!preset.px)}
          <p className="note">{format !== "png" ? "Vectors have no resolution." : preset.px ? "A slide is set in pixels." : ""}</p>
        </fieldset>
        <p className="note figure-size">{size}. The view on the map now, its key, a scale bar, the projection and the
          source and licence line are composed in.</p>
        {error && <Failure text={error} />}
        <div className="data-actions">
          <button type="submit" className="btn btn-primary figure-go" disabled={busy}>
            <ImageDown size={16} aria-hidden="true" /> {busy ? "Drawing the figure…" : `Save the ${format.toUpperCase()}`}</button>
          <button type="button" className="btn figure-preview" disabled={busy} onClick={() => void showPreview()}>
            <Eye size={16} aria-hidden="true" /> Preview at true size</button>
        </div>
        {preview && (
          <div className="figure-true" role="region" aria-label={`${preview.file} at its true size`} tabIndex={0}>
            <img src={preview.url} alt={`${preview.file}, as it will print${preview.pdf ? " (the PDF's vectors, drawn here as SVG)" : ""}`}
              style={{ width: `${preview.cssW}px`, maxWidth: "none" }} />
          </div>
        )}
      </form>
    </Sheet>
  );
}
