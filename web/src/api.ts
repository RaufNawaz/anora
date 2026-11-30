// The shapes returned by src/anora/server/app.py, and the calls that fetch them.

export interface LevelInfo {
  level: number;
  name: string | null;
  name_plural: string | null;
  n_units: number;
}

export interface Project {
  country: string;
  country_name: string | null;
  /** How many level-0 rows the frame keeps (several when the source splits the country). */
  level0_rows?: number;
  provider: string;
  version: string;
  levels: LevelInfo[];
  grid: { h3_res: number; h3_parent_res: number; n_cells: number; n_assigned_by_nearest: number };
  bounds: [number, number, number, number] | null;
  meta: Record<string, unknown>;
  /** build/frame/study_area.json as anora.project writes it; null when the frame has none. */
  study_area: StudyArea | null;
}

export interface StudyArea {
  level0_included?: { id: string; name: string }[];
  level0_excluded?: { id: string; name: string }[];
  all_level0_included?: boolean;
  note?: string;
  /** The user's own wording for the study area (`anora new --study-area-label`); may be absent or
   * empty. Shown as given: the app never words this itself. */
  label?: string;
}

export interface UnitRow {
  unit_id: string;
  name: string | null;
  name_alt: string | null;
  parent_id: string | null;
  area_km2: number | null;
}

export interface UnitBrief {
  unit_id: string;
  name: string | null;
  level: number;
  level_name: string | null;
}

export interface UnitCard {
  unit: UnitRow & { level: number; level_name: string | null; bbox: [number, number, number, number] | null };
  ancestors: UnitBrief[];
  children: {
    level: number | null;
    level_name: string | null;
    level_name_plural: string | null;
    units: { unit_id: string; name: string | null }[];
  };
  neighbours: { unit_id: string; name: string | null }[];
  n_cells: number;
  levels_with_this_id: number[];
}

export interface Grid {
  h3_res: number;
  cells: string[];
  units: Record<string, (string | null)[]>;
  assigned_by_nearest: number[];
}

export type CheckResult = "pass" | "warn" | "FAIL";

export interface CheckRow {
  check: string;
  measured: string;
  reference: string;
  result: CheckResult;
  /** Secondary detail (e.g. the projection as a PROJ string); empty when there is none. */
  detail?: string;
}

export type UnitFeatureCollection = GeoJSON.FeatureCollection<
  GeoJSON.Polygon | GeoJSON.MultiPolygon,
  { unit_id: string; name: string | null; parent_id: string | null }
> & { anora?: { tolerance_m: number; method: string } };

async function get<T>(path: string): Promise<T> {
  const r = await fetch(path, { headers: { Accept: "application/json" } });
  if (!r.ok) {
    let detail = `${r.status} ${r.statusText}`;
    try {
      const body = (await r.json()) as { detail?: string };
      if (body.detail) detail = body.detail;
    } catch {
      /* not JSON */
    }
    throw new Error(`${path}: ${detail}`);
  }
  return (await r.json()) as T;
}

export const api = {
  project: () => get<Project>("/api/project"),
  units: (level: number) => get<UnitRow[]>(`/api/levels/${level}/units`),
  geometry: (level: number) => get<UnitFeatureCollection>(`/api/levels/${level}/geometry`),
  grid: () => get<Grid>("/api/grid"),
  unit: (id: string, level: number) =>
    get<UnitCard>(`/api/units/${encodeURIComponent(id)}?level=${level}`),
  // The server answers {source, rows, note} (rows read from the build's checks file, or computed);
  // an older server answered the bare list. Either way the caller gets the rows.
  checks: () =>
    get<CheckRow[] | { source: string; rows: CheckRow[]; note: string | null }>("/api/checks").then((r) =>
      Array.isArray(r) ? r : r.rows,
    ),
};
