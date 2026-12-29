// The one drop zone (docs/PLAN_1_0.md 0.2): a file dropped on the map, or dropped or chosen in Data's Add data tab,
// goes to the same upload (POST /api/datasets), whose preview says what kind of file it is; the data sheet then
// sends it to its importer in src/anora/ingest/: a table (.csv, .xlsx, .dta) matched by its keys or read as points
// (latitude and longitude, with the DHS displacement as a choice), a raster (.tif), values on polygons or old
// boundaries (.geojson, .gpkg, a zipped shapefile), or lines. A file of another kind is refused here, before it is
// sent, with the kinds Anora reads; the server refuses it the same way. Nothing is read in the browser.
import { useEffect, useRef, useState, type DragEvent as ReactDragEvent } from "react";
import { Upload } from "lucide-react";
import { MAX_UPLOAD_BYTES, type Preview } from "./api";
import { megabytes } from "./format";

/** The extensions the server reads (src/anora/ingest/table.py: FORMATS, RASTER_FORMATS, POLYGON_FORMATS). */
export const EXTENSIONS = [".csv", ".xlsx", ".dta", ".tif", ".tiff", ".geojson", ".gpkg", ".zip"];

/** What the kinds are, in words, for the drop zones and a refusal. */
export const KINDS_TEXT = "a table (.csv, .xlsx, .dta; points are a table with latitude and longitude), a raster "
  + "(.tif, .tiff), or polygons or lines (.geojson, .gpkg, or a shapefile zipped with its .shx, .dbf and .prj as .zip)";

/** Why a file cannot be added (its extension is not one Anora reads), or null when it can be sent. */
export function refusal(name: string): string | null {
  const dot = name.lastIndexOf(".");
  const ext = dot > 0 ? name.slice(dot).toLowerCase() : "";
  if (EXTENSIONS.includes(ext)) return null;
  if (ext === ".shp") return `A shapefile is several files, so ${name} was not added: zip the .shp with its .shx, .dbf and .prj and drop the .zip.`;
  return `Anora does not read ${ext ? `${ext} files` : "a file without an extension"}, so ${name} was not added. It reads ${KINDS_TEXT}.`;
}

/** The command that adds a file from disk without the upload, for tooLarge: what it also needs, what it reads into
 * memory, and how the file can be made smaller where there is no command. */
export interface AddFromDisk { command: string; needs: string; reads: string; smaller: string }
export const DATA_ADD: AddFromDisk = { command: "anora data add", needs: "a table also needs --level and --key",
  reads: "a table", smaller: " (only the rows and columns the study needs; a raster cropped to the study area)" };

/** Why a file is not sent because it is over the server's limit (MAX_UPLOAD_BYTES), with the way forward, in the
 * words of the server's 413 (src/anora/server/ingest_routes.py, too_large, which says DATA_ADD's); null when it is
 * not too large. Checked before the upload, which the server would refuse before reading it, where the browser can
 * show only that the connection failed. `how`: the command for the step (Boundary years has its own). */
export function tooLarge(file: { name: string; size: number }, how: AddFromDisk = DATA_ADD): string | null {
  if (file.size <= MAX_UPLOAD_BYTES) return null;
  const limit = megabytes(MAX_UPLOAD_BYTES);
  return `${file.name || "The file"} is ${megabytes(file.size)}, over the ${limit} limit for a file added in the page. Add it from `
    + `where it is on disk with the command ${how.command} <path to ${file.name || "the file"}> --project <the `
    + `project folder> (${how.needs}; ${how.command} --help lists every option): the `
    + `command has no size limit, though it copies the file into the project and reads ${how.reads} whole into `
    + `memory. The desktop app has no anora command: there, make the file smaller than ${limit}${how.smaller}.`;
}

/** The raster facts of an upload's preview (src/anora/ingest/raster.py, describe_raster). */
export interface RasterFacts {
  width: number;
  height: number;
  bands: number;
  dtype: string;
  crs: string | null;
  cell: [number, number];
  bounds: [number, number, number, number];
  nodata: number | null;
  resolution: string;
}

/** A CSV's reading (src/anora/ingest/table.py, Dialect): what the preview found or was asked, and its sentence. */
export interface Reading {
  encoding: string;
  delimiter: string;
  decimal: string;
}

/** The readings offered, as the server names them (table.py: ENCODINGS, DELIMITERS, DECIMALS). */
export const READINGS: { key: keyof Reading; label: string; choices: [string, string][] }[] = [
  { key: "encoding", label: "Encoding", choices: [["utf-8", "UTF-8"], ["utf-16", "UTF-16"], ["windows-1252", "Windows-1252"], ["latin-1", "Latin-1"]] },
  { key: "delimiter", label: "Separated by", choices: [[",", "commas"], [";", "semicolons"], ["\t", "tabs"]] },
  { key: "decimal", label: "Decimal mark", choices: [[".", "a point (3.5)"], [",", "a comma (3,5)"]] },
];

/** POST /api/datasets's preview, with what ingest_routes.py adds for an Excel workbook, a CSV, a raster and polygons. */
export type FilePreview = Preview & {
  sheets?: string[] | null;
  sheet?: string | null;
  dialect?: (Reading & { found: string }) | null;
  /** A polygon file's layer whose columns are listed (the one asked for, else the first). */
  layer?: string | null;
  raster?: RasterFacts | null;
  crs?: string | null;
};

/** A table format as a person names it. */
export function formatName(format: string): string {
  return ({ csv: "CSV", dta: "Stata .dta", xlsx: "Excel .xlsx", geotiff: "GeoTIFF", gpkg: "GeoPackage", geojson: "GeoJSON",
    shapefile_zip: "Zipped shapefile" } as Record<string, string>)[format] ?? format;
}

/** True when a drag carries files (not text or a link dragged from the page). */
function carriesFiles(e: DragEvent | ReactDragEvent): boolean {
  return !!e.dataTransfer && [...e.dataTransfer.types].includes("Files");
}

/** Data's drop zone: a button that opens the file chooser, and the box a file is dropped on. */
export function FileDrop(props: { busy: boolean; onFile: (f: File) => void }) {
  const [over, setOver] = useState(false);
  const input = useRef<HTMLInputElement>(null);
  return (
    <div className={`drop${over ? " drop-over" : ""}`}
      onDragOver={(e) => {
        if (!carriesFiles(e)) return;
        e.preventDefault();
        setOver(true);
      }}
      onDragLeave={() => setOver(false)}
      onDrop={(e) => {
        if (!carriesFiles(e)) return;
        e.preventDefault();
        setOver(false);
        const f = e.dataTransfer.files[0];
        if (f) props.onFile(f);
      }}>
      <button type="button" className="btn" disabled={props.busy} onClick={() => input.current?.click()}>
        <Upload size={16} aria-hidden="true" /> Choose a file
      </button>
      <span className="drop-text">or drop it here, or on the map: {KINDS_TEXT}</span>
      <input ref={input} type="file" accept={EXTENSIONS.join(",")} hidden aria-label="A file to add: a table, points, a raster, polygons or lines"
        onChange={(e) => {
          const f = e.target.files?.[0];
          e.target.value = "";
          if (f) props.onFile(f);
        }} />
    </div>
  );
}

/** The map's drop zone: mounted inside the map's stage, it listens there and shows over the map only while files
 * are dragged over it, so the map's own pointer events are never taken. A file dropped goes to onFile (App opens
 * Data's Add data with it). A file dropped elsewhere on the page is not opened by the browser in place of Anora. */
export function MapDrop(props: { onFile: (f: File) => void }) {
  const ref = useRef<HTMLDivElement>(null);
  const [over, setOver] = useState(false);
  const onFile = useRef(props.onFile);
  onFile.current = props.onFile;
  useEffect(() => {
    const host = ref.current?.parentElement;
    if (!host) return;
    let depth = 0;   // dragenter and dragleave fire for every element crossed inside the stage
    const enter = (e: DragEvent) => {
      if (!carriesFiles(e)) return;
      e.preventDefault();
      depth += 1;
      setOver(true);
    };
    const overIt = (e: DragEvent) => {
      if (!carriesFiles(e)) return;
      e.preventDefault();
      if (e.dataTransfer) e.dataTransfer.dropEffect = "copy";
    };
    const leave = (e: DragEvent) => {
      if (!carriesFiles(e)) return;
      depth = Math.max(0, depth - 1);
      if (!depth) setOver(false);
    };
    const drop = (e: DragEvent) => {
      if (!carriesFiles(e)) return;
      e.preventDefault();
      depth = 0;
      setOver(false);
      const f = e.dataTransfer?.files[0];
      if (f) onFile.current(f);
    };
    // Elsewhere on the page a dropped file would replace Anora with the file: refused there.
    const stray = (e: DragEvent) => {
      if (carriesFiles(e)) e.preventDefault();
    };
    host.addEventListener("dragenter", enter);
    host.addEventListener("dragover", overIt);
    host.addEventListener("dragleave", leave);
    host.addEventListener("drop", drop);
    window.addEventListener("dragover", stray);
    window.addEventListener("drop", stray);
    return () => {
      host.removeEventListener("dragenter", enter);
      host.removeEventListener("dragover", overIt);
      host.removeEventListener("dragleave", leave);
      host.removeEventListener("drop", drop);
      window.removeEventListener("dragover", stray);
      window.removeEventListener("drop", stray);
    };
  }, []);
  return (
    <div ref={ref} className={`map-drop${over ? " is-over" : ""}`} aria-hidden="true">
      <p><b>Drop to add it to this project's data</b><br />{KINDS_TEXT}</p>
    </div>
  );
}

/** A CSV the reading Anora proposed does not fit (the reason is shown above it): the three choices, to read it again. */
export function ReadAgain(props: { file: File; busy: boolean; onRead: (r: Reading) => void }) {
  const [r, setR] = useState<Reading>({ encoding: "utf-8", delimiter: ",", decimal: "." });
  return (
    <form className="data-form" onSubmit={(e) => { e.preventDefault(); props.onRead(r); }}>
      <fieldset className="field reading">
        <legend>Read {props.file.name} as</legend>
        <div className="reading-choices">
          {READINGS.map((x) => (
            <label key={x.key}>{x.label}{" "}
              <select id={`again-${x.key}`} value={r[x.key]} disabled={props.busy} onChange={(e) => setR({ ...r, [x.key]: e.target.value })}>
                {x.choices.map(([v, t]) => <option key={v} value={v}>{t}</option>)}
              </select>
            </label>
          ))}
        </div>
        <p className="note">Choose how the file is read, then read it again: the preview shows its names and values in that reading.</p>
      </fieldset>
      <div className="data-actions">
        <button type="submit" className="btn btn-primary" disabled={props.busy}>Read again</button>
      </div>
    </form>
  );
}
