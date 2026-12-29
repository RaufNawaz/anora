// The shapes returned by src/anora/server/app.py, and the calls that fetch them.

/** A logged test's id: an integer in logs from before 2 December 2026, "<author>-<n>" since (log v2). */
export type TestId = number | string;

export interface LevelInfo {
  level: number;
  name: string | null;
  name_plural: string | null;
  n_units: number;
}

/** GET /api/user: new test ids take the initials ("rn-4"); "asked" once the person has answered; langs: the code
 *  views' order, R first when this person's own reruns are mostly in R (review.code_langs; absent from an older server). */
export interface User { initials: string | null; asked: boolean; author: string; langs?: Lang[] }
/** GET /api/backup: the Study home's backup line (anora.analysis.anchor.backup): when git last committed the folder. */
export interface Backup { git: boolean | null; committed: string | null; commit: string | null; changed: boolean | null; text: string }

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
  /** The licence and the pinned downloads (sources.tsv); null for a bare frame folder. */
  boundaries?: Boundaries | null;
}

export interface Boundaries {
  licence: string;
  redistributable: boolean;
  /** The analysis CRS (areas and distances), as a PROJ string. */
  crs: string;
  sources: { key: string; url: string; sha256: string; fetched: string; publisher: string; licence: string; licence_url: string }[];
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

// --- datasets (src/anora/ingest; the shapes of src/anora/server/app.py's /api/datasets) ---------

/** A column's codebook: text fields are "" when not stated; the others null. */
export interface Codebook {
  name: string;
  label: string;
  unit: string;
  direction: string;
  year: string;
  caveat: string;
  count: boolean | null;
  population: boolean | null;
  native_level: number | null;
  /** A rate or share (its total means nothing); absent until stated. */
  rate?: boolean | null;
}

/** GET /api/datasets: one recipe, its match counts and its checks (null before the first import). */
export interface Dataset {
  key: string;
  file: string;
  sha256: string;
  format: string;
  rows: number;
  level: number;
  key_column: string;
  by: "code" | "name";
  parent_column: string;
  columns: Codebook[];
  matches: Record<string, number>;
  unresolved: number;
  checks: CheckRow[] | null;
  failed: boolean | null;
  layer: boolean;
  /** "table" (absent from older servers), "lines", "bridged", "points", "raster" or "polygons". */
  kind?: string;
  /** The recipe's options, for every kind but a table (a bridged one's level is options.level). */
  options?: Record<string, unknown>;
  /** Its row of recipes/retired.tsv (Remove.tsx): hidden from the pickers, kept; null when not retired. */
  retired?: { key: string; retired: string; by: string } | null;
}

/** GET /api/datasets as sent: level is null for every kind but a table (useDataLayer fills it in). */
export type ListedDataset = Omit<Dataset, "level"> & { level: number | null };

/** The largest body the server takes (src/anora/server/app.py, MAX_BODY_BYTES; tests/unit/test_server_data.py pins
 * the two together): a larger file is refused in the page before it is sent (DropZone.tsx, tooLarge). */
export const MAX_UPLOAD_BYTES = 200 * 1024 * 1024;

/** POST /api/datasets: the upload, stored by its hash, and a preview of it. */
export interface Preview {
  filename: string;
  sha256: string;
  format: string;
  size: number;
  key: string;
  columns: string[];
  rows: (string | number | null)[][];
  n_rows: number;
  /** What the server read the file as: a line file's features are all lines. */
  kind?: "table" | "raster" | "polygons" | "lines";
  /** A GeoPackage's layers (lines and polygons). */
  layers?: string[] | null;
}

/** POST /api/datasets/{key}/add: a match table for a table or a bridged one (rows), else [] and
 * the import's checks. */
export type AddResult = MatchTable & { kind: string; columns: Codebook[] };

export type CrosswalkKind = "unchanged" | "renamed" | "split" | "merged" | "redrawn" | "no-match" | "new" | "sliver";

/** GET /api/crosswalks/{key} (src/anora/server/crosswalk_routes.py). */
export interface Crosswalk {
  key: string;
  file: string;
  id_column: string;
  name_column: string;
  level: number;
  level_name: string;
  sliver_tolerance: number;
  counts: Partial<Record<CrosswalkKind, number>>;
  checks: CheckRow[];
  failed: boolean | null;
  built: boolean;
  rows?: { old_id: string; old_name: string; unit_id: string; unit_name: string; level: number;
    share_of_old: number | null; share_of_new: number | null; kind: CrosswalkKind }[];
}

export type PaperPart = "table" | "coefplot" | "sumstats" | "quantiles" | "spatial" | "checks" | "appendix" | "methods" | "numbers";

/** A paper output's address (src/anora/server/paper_routes.py); empty params are left out. */
export function paperUrl(what: PaperPart, params: Record<string, string | boolean | undefined>): string {
  const q = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) if (v) q.set(k, v === true ? "1" : v);
  return apiUrl(`/api/paper/${what}?${q}`);
}

export interface MatchRequest {
  sha256?: string;
  filename?: string;
  level: number;
  key_column: string;
  by: "code" | "name";
  parent_column?: string;
  /** Names, or a name with codebook fields (here: rate). */
  columns?: (string | { name: string; rate?: boolean })[];
}

export type How = "exact_code" | "exact_name" | "confirmed" | "rejected" | "unmatched" | "ambiguous";

export interface Suggestion {
  unit_id: string;
  name: string;
  parent_name: string;
  ratio: number;
}

/** One distinct source key (and parent) and how it matched (src/anora/ingest/match.py). */
export interface MatchRow {
  source_key: string;
  source_parent: string;
  how: How;
  unit_id: string;
  unit_name: string;
  parent_name: string;
  suggestions: Suggestion[];
  note: string;
  decided: string;
}

/** The match endpoint's and the import endpoint's answer. */
export interface MatchTable {
  key: string;
  rows: MatchRow[];
  unresolved: number;
  checks: CheckRow[];
  failed: boolean;
  layer: boolean;
  left_out: string[];
  dropped: unknown[];
}

/** The message when the server cannot be reached at all (fetch rejects with a TypeError: the
 * server stopped, or the network is down). It already says what to do. */
export const SERVER_DID_NOT_ANSWER =
  "the Anora server did not answer; check that `anora open` is still running, then try again";

/** An address of Anora's own API, written "/api/...", resolved against the page's base: "/" under `anora open` and on
 * the start screen, "/p/<id>/" where the launcher mounts the project (docs/SPEC_LAUNCHER.md), so one build serves
 * both. Every such address goes through here: `npm run check:api` (web/scripts/api.check.ts) fails on one that does
 * not. The page's own address keeps its directory (hash.ts changes only the query and the hash). */
export function apiUrl(path: string): string {
  return new URL("./", document.baseURI).pathname + path.replace(/^\//, "");
}

/** A request to the server. A failure is thrown as an Error whose message is for the reader: the
 * server's own detail, or its status, or SERVER_DID_NOT_ANSWER; never the request path, which is
 * written to the console instead. */
/** True once the page is being left (a reload, another project, the start screen): the browser then cancels the
 * requests still in flight, and their "Failed to fetch" is the page closing, not a server that did not answer, so it
 * is not written to the console. */
let leaving = false;
if (typeof window !== "undefined") {
  window.addEventListener("pagehide", () => { leaving = true; });
  window.addEventListener("beforeunload", () => { leaving = true; });
  window.addEventListener("pageshow", () => { leaving = false; });
}

export async function request<T>(method: string, path: string, init: RequestInit = {}, timeoutMs: number | null = REQUEST_LIMIT_MS, asText = false): Promise<T> {
  let r: Response;
  try {
    // A time limit, so a stalled answer ends in a message and "Try again" makes a new request.
    r = await fetch(path, { ...init, method, headers: { Accept: "application/json", ...init.headers }, signal: timeoutMs ? AbortSignal.timeout(timeoutMs) : undefined });
  } catch (e) {
    if (!leaving) console.error(`${method} ${path} failed:`, e);
    if ((e as Error).name === "TimeoutError") throw new Error(`the server took more than ${timeoutMs! / 1000} s to answer; try again`);
    throw new Error(SERVER_DID_NOT_ANSWER);
  }
  if (!r.ok) {
    let detail = `the server answered ${r.status}${r.statusText ? ` ${r.statusText}` : ""}`;
    try {
      const body = (await r.json()) as { detail?: unknown };
      if (typeof body.detail === "string" && body.detail) detail = body.detail;
    } catch {
      /* not JSON */
    }
    console.error(`${method} ${path}: ${r.status}: ${detail}`);
    throw new Error(detail);
  }
  return (asText ? await r.text() : await r.json()) as T;
}

function get<T>(path: string, timeoutMs: number | null = REQUEST_LIMIT_MS): Promise<T> {
  return request<T>("GET", path, {}, timeoutMs);
}

/** The header X-Anora: 1, which the write guard wants beside the cookie the one-time link gave this browser
 * (src/anora/server/token.py; the cookie goes by itself): a page on another site cannot add that header without a
 * preflight, which the server never grants. Every change sends it: send below, and the few that call request. */
export const WRITE_TOKEN = "1";

/** A change, with X-Anora. No time limit: a large upload or a match against many units takes as long as it
 * takes. */
function send<T>(method: "POST" | "PUT", path: string, body?: unknown, raw?: Blob): Promise<T> {
  const headers: Record<string, string> = { "X-Anora": WRITE_TOKEN };
  if (!raw && body !== undefined) headers["Content-Type"] = "application/json";
  return request<T>(method, path, { headers, body: raw ?? (body === undefined ? undefined : JSON.stringify(body)) }, null);
}

const REQUEST_LIMIT_MS = 60_000;

/** Every server call by name: each method is one /api route; a change goes through send (the launch's token). */
export const api = {
  project: () => get<Project>(apiUrl("/api/project")),
  units: (level: number) => get<UnitRow[]>(apiUrl(`/api/levels/${level}/units`)),
  geometry: (level: number) => get<UnitFeatureCollection>(apiUrl(`/api/levels/${level}/geometry`)),
  grid: () => get<Grid>(apiUrl("/api/grid")),
  unit: (id: string, level: number) =>
    get<UnitCard>(apiUrl(`/api/units/${encodeURIComponent(id)}?level=${level}`)),
  // The server answers {source, rows, note} (rows read from the build's checks file, or computed);
  // an older server answered the bare list. Either way the caller gets the rows.
  checks: () =>
    // No time limit: when the build's checks file is stale the server runs the checks (minutes for India).
    get<CheckRow[] | { source: string; rows: CheckRow[]; note: string | null }>(apiUrl("/api/checks"), null).then((r) =>
      Array.isArray(r) ? r : r.rows,
    ),
  datasets: () => get<ListedDataset[]>(apiUrl("/api/datasets")),
  // The column this project draws on the map, in its build/view.json (server/view_routes.py).
  view: () => get<{ layer: { key: string; column: string } | null; stored: boolean }>(apiUrl("/api/view")),
  setView: (layer: { key: string; column: string } | null) => send<{ layer: { key: string; column: string } | null; stored: boolean }>("PUT", apiUrl("/api/view"), { layer }),
  // ingest_routes' layer: any kind at any level it has (a table only at its own), unlike /api/layers.
  layer: (key: string, column: string, level: number) =>
    get<Record<string, number | null>>(apiUrl(`/api/datasets/${encodeURIComponent(key)}/layer/${encodeURIComponent(column)}?level=${level}`)),
  upload: (file: File, query: Record<string, string> = {}) => send<Preview>("POST", apiUrl(`/api/datasets?${new URLSearchParams({ filename: file.name, ...query })}`), undefined, file),
  match: (key: string, body: MatchRequest) => send<MatchTable>("POST", apiUrl(`/api/datasets/${encodeURIComponent(key)}/match`), body),
  verdict: (key: string, v: { source_key: string; source_parent: string; unit_id: string | null }) =>
    send<{ unresolved: number }>("PUT", apiUrl(`/api/datasets/${encodeURIComponent(key)}/verdicts`), { verdicts: [v] }),
  import: (key: string) => send<MatchTable>("POST", apiUrl(`/api/datasets/${encodeURIComponent(key)}/import`)),
  add: (key: string, body: Record<string, unknown>) => send<AddResult>("POST", apiUrl(`/api/datasets/${encodeURIComponent(key)}/add`), body),
  crosswalks: () => get<Crosswalk[]>(apiUrl("/api/crosswalks")),
  crosswalk: (key: string) => get<Crosswalk>(apiUrl(`/api/crosswalks/${encodeURIComponent(key)}`)),
  buildCrosswalk: (body: { sha256: string; filename: string; id_column: string; name_column?: string; level?: number; key?: string }) =>
    send<Crosswalk>("POST", apiUrl("/api/crosswalks"), body),
  paper: (what: PaperPart, params: Record<string, string | boolean | undefined>) =>
    request<string>("GET", paperUrl(what, params), {}, REQUEST_LIMIT_MS, true),
  // Conjectures (src/anora/analysis; Conjecture.tsx, ResultCard.tsx, Log.tsx).
  variables: () => get<Variables>(apiUrl("/api/variables")),
  checkSpec: (spec: Spec) => send<{ refused: string | null }>("POST", apiUrl("/api/conjectures/check"), spec),
  conjecture: (spec: Spec) => send<{ job: string }>("POST", apiUrl("/api/conjectures"), spec),
  job: (id: string) => get<Job>(apiUrl(`/api/jobs/${encodeURIComponent(id)}`)),
  analyses: () => get<Analyses>(apiUrl("/api/analyses")),
  adjust: (method: AdjustMethod) => get<Adjusted>(apiUrl(`/api/analyses/adjust?method=${method}`)),
  hide: (id: TestId, hidden: boolean) => send<{ id: TestId; hidden: boolean }>("POST", apiUrl(`/api/analyses/${id}/hide`), { hidden }),
  code: (id: TestId, lang: Lang) => request<string>("GET", codeUrl(id, lang), {}, REQUEST_LIMIT_MS, true),
  tools: () => get<Tools>(apiUrl("/api/tools")),
  // The person's initials for new test ids (src/anora/server/user_routes.py): asked once, set in Settings.
  user: () => get<User>(apiUrl("/api/user")),
  setUser: (initials: string) => send<User>("PUT", apiUrl("/api/user"), { initials }),
  removeSettings: () => send<{ removed: string[]; key: boolean; folder: string }>("POST", apiUrl("/api/settings/remove")),
  report: (page: Record<string, string | boolean>) => send<{ text: string }>("POST", apiUrl("/api/report"), page),
  backup: () => get<Backup>(apiUrl("/api/backup")),
  runCode: (id: TestId, lang: Lang) => send<{ job: string }>("POST", apiUrl(`/api/analyses/${id}/run/${lang}`)),
  // The rest of the conjectures (src/anora/server/analysis_more.py; ResultExtras.tsx, Curve.tsx, Log.tsx).
  residuals: (id: TestId) => get<Residuals>(apiUrl(`/api/analyses/${id}/units`)),
  plate: (id: TestId) => get<import("./Plate").PlateFacts>(apiUrl(`/api/analyses/${id}/plate`)),
  checkRegistry: () => get<import("./checks").CheckRegistry>(apiUrl("/api/analyses/checks")),
  lmTests: (id: TestId) => get<LmTests>(apiUrl(`/api/analyses/${id}/lm`)),
  predictive: (id: TestId, group: string) => get<Predictive>(apiUrl(`/api/analyses/${id}/predictive${group ? `?group=${encodeURIComponent(group)}` : ""}`)),
  dfbeta: (id: TestId, x: number) => get<Dfbeta>(apiUrl(`/api/analyses/${id}/dfbeta?x=${x}`)),
  avplot: (id: TestId, x: number) => get<AvPlot>(apiUrl(`/api/analyses/${id}/avplot?x=${x}`)),
  wildboot: (id: TestId, x: number) => get<WildBoot>(apiUrl(`/api/analyses/${id}/wildboot?x=${x}`)),
  permutation: (id: TestId, x: number, within: string | null) =>
    get<Permutation>(apiUrl(`/api/analyses/${id}/permutation?x=${x}${within ? `&within=${encodeURIComponent(within)}` : ""}`)),
  sensitivity: (id: TestId) => get<Sensitivity>(apiUrl(`/api/analyses/${id}/sensitivity`)),
  boxcox: (id: TestId) => get<BoxCox>(apiUrl(`/api/analyses/${id}/boxcox`)),
  quantile: (id: TestId, q: number) => get<Quantile>(apiUrl(`/api/analyses/${id}/quantile?q=${q}`)),
  compare: (id: TestId, other: TestId, x: number, std: number) => get<Compare>(apiUrl(`/api/analyses/${id}/compare?with=${encodeURIComponent(String(other))}&x=${x}&std=${std}`)),
  spline: (id: TestId, x: number, knots: number) => get<Spline>(apiUrl(`/api/analyses/${id}/spline?x=${x}&knots=${knots}`)),
  equivalence: (id: TestId, x: number, std: number) => get<Equivalence>(apiUrl(`/api/analyses/${id}/equivalence?x=${x}&std=${std}`)),
  lincom: (id: TestId, w: number[]) => get<Lincom>(apiUrl(`/api/analyses/${id}/lincom?w=${w.join(",")}`)),
  negbin: (id: TestId) => get<NegBin>(apiUrl(`/api/analyses/${id}/negbin`)),
  hurdle: (id: TestId, dist: "poisson" | "negbin" = "poisson") => get<Hurdle>(apiUrl(`/api/analyses/${id}/hurdle?dist=${dist}`)),
  zip: (id: TestId, inflate: "cons" | "vars" = "cons", dist: "poisson" | "negbin" = "poisson") =>
    get<ZeroInflated>(apiUrl(`/api/analyses/${id}/zip?inflate=${inflate}&dist=${dist}`)),
  logit: (id: TestId, link: Logit["link"] = "logit") => get<Logit>(apiUrl(`/api/analyses/${id}/logit?link=${link}`)),
  huber: (id: TestId) => get<Huber>(apiUrl(`/api/analyses/${id}/huber`)),
  gamma: (id: TestId) => get<Gamma>(apiUrl(`/api/analyses/${id}/gamma`)),
  ppml: (id: TestId) => get<Ppml>(apiUrl(`/api/analyses/${id}/ppml`)),
  weighted: (id: TestId, by: string) => get<Weighted>(apiUrl(`/api/analyses/${id}/weighted?by=${encodeURIComponent(by)}`)),
  jackknife: (id: TestId) => get<Jackknife>(apiUrl(`/api/analyses/${id}/jackknife`)),
  tobit: (id: TestId, limits: "lower" | "upper" | "both" = "lower") => get<Tobit>(apiUrl(`/api/analyses/${id}/tobit?limits=${limits}`)),
  lag: (id: TestId, method: "gm" | "ml" = "gm") => get<SpatialLag>(apiUrl(`/api/analyses/${id}/lag?method=${method}`)),
  iv: (id: TestId, x: number, z: string[]) => get<Iv>(apiUrl(`/api/analyses/${id}/iv?x=${x}&z=${z.map(encodeURIComponent).join(",")}`)),
  interaction: (id: TestId, x: number, m: number) => get<Interaction>(apiUrl(`/api/analyses/${id}/interaction?x=${x}&m=${m}`)),
  joint: (id: TestId, pick: number[]) => get<Joint>(apiUrl(`/api/analyses/${id}/joint?pick=${pick.join(",")}`)),
  predictions: (id: TestId, x: number) => get<Predictions>(apiUrl(`/api/analyses/${id}/predictions?x=${x}`)),
  diagnostics: (id: TestId) => get<Diagnostics>(apiUrl(`/api/analyses/${id}/diagnostics`)),
  dispersion: (id: TestId) => get<Dispersion>(apiUrl(`/api/analyses/${id}/dispersion`)),
  dominance: (id: TestId) => get<Dominance>(apiUrl(`/api/analyses/${id}/dominance`)),
  mixed: (id: TestId, group: string, method: MixedMethod, vc: "model" | "robust", x: number | null) =>
    get<Mixed>(apiUrl(`/api/analyses/${id}/mixed?group=${encodeURIComponent(group)}&method=${method}&vc=${vc}${x === null ? "" : `&x=${x}`}`)),
  regimes: (id: TestId, group: string, vc: "classical" | "white") =>
    get<Regimes>(apiUrl(`/api/analyses/${id}/regimes?group=${encodeURIComponent(group)}&vc=${vc}`)),
  gwr: (id: TestId) => get<Gwr>(apiUrl(`/api/analyses/${id}/gwr`)),
  residualLisa: (id: TestId) => get<Lisa & { id: TestId; model: "ols" | "poisson" }>(apiUrl(`/api/analyses/${id}/residual-lisa`)),
  residualCorrelogram: (id: TestId) => get<ResidualCorrelogram>(apiUrl(`/api/analyses/${id}/correlogram`)),
  everyUnit: (id: TestId) => send<{ job: string }>("POST", apiUrl(`/api/analyses/${id}/every-unit`)),
  curve: (id: TestId, choices: CurveChoices) => send<{ job: string; n_specs: number }>("POST", apiUrl(`/api/analyses/${id}/curve`), choices),
  rerun: (file: Blob) => send<{ job: string }>("POST", apiUrl("/api/analyses/rerun"), undefined, file),
  // Pre-registration (src/anora/server/plan_routes.py; Plan.tsx).
  plan: () => get<PlanView>(apiUrl("/api/plan")),
  // base: the file_sha256 GET /api/plan gave (null: no plan then); 409 when plan.toml has changed since.
  putPlan: (body: PlanBody, base: string | null) => send<{ plan: Plan; state: PlanState; file_sha256: string | null }>("PUT", apiUrl("/api/plan"), { ...body, base_sha256: base }),
  sealPlan: (base: string | null) => send<{ event: PlanEvent; state: PlanState }>("POST", apiUrl("/api/plan/seal"), { base_sha256: base }),
  amendPlan: (reason: string, base: string | null, plan?: PlanBody) => send<{ event: PlanEvent; state: PlanState }>("POST", apiUrl("/api/plan/amend"), { reason, plan, base_sha256: base }),
  runPlan: () => send<{ jobs: { plan_id: string; job: string }[]; done: string[] }>("POST", apiUrl("/api/plan/run")),
  planText: (what: "report" | "export", format: string) => request<string>("GET", planUrl(what, format), {}, REQUEST_LIMIT_MS, true),
  // Exploration (src/anora/server/explore_routes.py; Explore.tsx).
  explore: (q: { unit: string; x: string; tfx: string; y?: string; tfy?: string; c?: string }) =>
    get<Exploration>(apiUrl(`/api/explore?${new URLSearchParams(Object.entries(q).filter(([, v]) => v) as [string, string][])}`)),
  power: (s: Pick<Spec, "unit" | "x"> & Partial<Pick<Spec, "c" | "fe">>) => get<Power>(apiUrl(`/api/power?${new URLSearchParams({
    unit: s.unit, x: s.x.map((v) => `${v.key}:${v.tf}`).join(","), c: (s.c ?? []).map((v) => `${v.key}:${v.tf}`).join(","), fe: s.fe ?? "",
  })}`)),
  describe: (unit: string, keys: string[]) => get<Described>(apiUrl(`/api/explore/describe?${new URLSearchParams({ unit, keys: keys.join(",") })}`)),
  segregation: (q: { unit: string; a: string; b: string; group?: string }) => get<Segregation>(apiUrl(`/api/explore/segregation?${new URLSearchParams(q)}`)),
  neighbours: (unit: string, weights: "contig" | "knn" | "dist", k = 6) =>
    get<Neighbours>(apiUrl(`/api/explore/weights?${new URLSearchParams({ unit, weights, k: String(k) })}`)),
  oaxaca: (q: { unit: string; y: string; by: string; x: string[] }) =>
    get<Oaxaca>(apiUrl(`/api/explore/oaxaca?${new URLSearchParams({ unit: q.unit, y: q.y, by: q.by, x: q.x.join(",") })}`)),
  clusters: (unit: string, keys: string[], k?: number, method: ClusterMethod = "ward", minSize = 1) =>
    get<WardClusters>(apiUrl(`/api/explore/clusters?${new URLSearchParams({ unit, keys: keys.join(","), method, min_size: String(minSize), ...(k ? { k: String(k) } : {}) })}`)),
  scale: (unit: string, keys: string[]) => get<Scale>(apiUrl(`/api/explore/scale?${new URLSearchParams({ unit, keys: keys.join(",") })}`)),
  correlations: (unit: string, keys: string[], method: "pearson" | "spearman" = "pearson") => get<CorrMatrix>(apiUrl(`/api/explore/correlations?${new URLSearchParams({ unit, keys: keys.join(","), method })}`)),
  byGroup: (q: { unit: string; x: string; tf: string; group: string }) => get<ByGroup>(apiUrl(`/api/explore/bygroup?${new URLSearchParams(q)}`)),
  inequality: (q: { unit: string; x: string; tf: string; w?: string; group?: string }) => get<Inequality>(apiUrl(`/api/explore/inequality?${new URLSearchParams(q)}`)),
  rates: (q: { unit: string; x: string; per: string }) => get<Rates>(apiUrl(`/api/explore/rates?${new URLSearchParams(q)}`)),
  correlogram: (q: { unit: string; x: string; tf: string }) => get<Correlogram>(apiUrl(`/api/explore/correlogram?${new URLSearchParams(q)}`)),
  lisa: (q: { unit: string; x: string; tf: string; stat: LisaStat; weights: "contig" | "knn" | "dist"; k: string; y?: string; ty?: string; per?: string }) => get<Lisa>(apiUrl(`/api/lisa?${new URLSearchParams(q)}`)),
  // The co-author review sheet (src/anora/server/review_routes.py; Log.tsx).
  review: (ref: string) => get<{ md: string; diverged: number | null; chain_ok: boolean; added: number; verdicts: number }>(
    apiUrl(`/api/review?git=${encodeURIComponent(ref)}`)),
  // Referee rounds (src/anora/server/rounds_routes.py; Rounds.tsx).
  rounds: () => get<Rounds>(apiUrl("/api/rounds")),
  openRound: (title: string) => send<RoundEvent>("POST", apiUrl("/api/rounds"), { title }),
  closeRound: () => send<RoundEvent>("POST", apiUrl("/api/rounds/close")),
  addRequest: (text: string) => send<RoundEvent>("POST", apiUrl("/api/rounds/requests"), { text }),
  answerRequest: (rid: string, tests: TestId[], note: string) =>
    send<RoundEvent>("POST", apiUrl(`/api/rounds/requests/${encodeURIComponent(rid)}/answer`), { tests, note }),
  roundsReport: (format: "md" | "tex") => request<string>("GET", apiUrl(`/api/rounds/report?format=${format}`), {}, REQUEST_LIMIT_MS, true),
  // The replication package (src/anora/server/export_routes.py; Export.tsx).
  manifest: () => get<Manifest>(apiUrl("/api/export/manifest")),
  exportPackage: () => send<Exported>("POST", apiUrl("/api/export")),
};

export type LogFormat = "csv" | "md" | "json";
export type AdjustMethod = "holm" | "bonferroni" | "by";
/** GET /api/analyses/adjust: Holm, Bonferroni or Benjamini-Yekutieli over the log's BH family, per test and term. */
export interface Adjusted { method: AdjustMethod; name: string; m: number; adjusted: Record<string, (number | null)[]> }
/** The whole log as a download (GET /api/analyses/export.{f}): a link, not a fetch. */
export const logExportUrl = (f: LogFormat) => apiUrl(`/api/analyses/export.${f}`);

/** A test's generated Stata, R or Python (GET /api/analyses/{id}/code/{lang}); download=1 saves it as a file. */
export function codeUrl(id: TestId, lang: Lang, download = false): string {
  return apiUrl(`/api/analyses/${id}/code/${lang}${download ? "?download=1" : ""}`);
}

/** The pre-analysis plan as a report or export file (GET /api/plan/{what}?format=), for a link. */
export function planUrl(what: "report" | "export", format: string): string {
  return apiUrl(`/api/plan/${what}?format=${format}`);
}

/** Ask after a job until it is done or failed (or `stop()` says the page no longer waits). */
export async function pollJob(id: string, onTick: (j: Job) => void, stop: () => boolean = () => false): Promise<Job | null> {
  for (;;) {
    if (stop()) return null;
    const j = await api.job(id);
    if (stop()) return null;
    onTick(j);
    if (j.state !== "queued" && j.state !== "running" && j.state !== "waiting") return j;
    await new Promise((r) => setTimeout(r, 600));
  }
}

// --- conjectures (the shapes of src/anora/server/app.py's /api/variables, /api/analyses) ---------

export type Lang = "stata" | "r" | "python";
/** A number from the log: JSON has no NaN or Infinity, so the server writes those as text. */
export type Num = number | "NaN" | "Infinity" | "-Infinity" | null;

export interface CjUnit { key: string; name: string; plural: string; n: number; level: number | null; cuts: number[] }
export interface CjVariable {
  key: string; label: string; group: string; count: boolean; rate: boolean; good: boolean | null;
  layer: string | null; units: string[]; caveat: string;
  /** Its dataset is retired (decision 5): left out of the pickers, still in logged tests. */
  retired?: boolean;
}
export interface Variables {
  units: CjUnit[]; variables: CjVariable[]; groups: Record<string, string[]>; fe_at: Record<string, string[]>;
  expo: string[]; transforms: string[]; min_df: number;
}
export type Sign = "+" | "-" | "0";
export interface SpecVar { key: string; tf: string; sign?: Sign | "" }
export interface Spec {
  statement: string; unit: string; y: SpecVar | null; x: SpecVar[]; c: SpecVar[]; model: "ols" | "poisson";
  se: string; fe: string | null; exposure: string | null; weights: "contig" | "knn" | "h3"; k: number;
  perms: number; mperms: number; seed: number; places: null; composite: null;
}
export interface Placebo { p: Num; pN: Num; pK: Num; R: number; Ix: Num; bw: Num; capped?: boolean }
export interface Term {
  key: string | null; tf: string; role: "const" | "x" | "c"; sign?: string; b: Num; seR: Num; seC: Num; pR: Num; pC: Num;
  seK: Num[]; pK: Num[]; placebo: Placebo | null; pH: Num; loR: Num; hiR: Num; loC: Num; hiC: Num;
}
export interface Refit { n: number; b: Num[]; p: Num[] }
export interface Frag {
  lev: { h: Num; name: string; mean: Num };
  top: { name: string; D: Num; fit: Refit | null };
  drop?: { skipped?: string; id?: string; name?: string; level?: string; share?: Num; rule?: string; nDrop?: number; fit?: Refit | null };
  lopo: { id: string; name: string; nDrop: number; fit: Refit | null }[];
}
export interface Moran { I: Num; EI: Num; z: Num; p: Num; method: string; w: string; iso?: number }
export interface RunResult {
  id: TestId; lang: Lang; program: string | { name: string; version: string | null; edition: string | null } | null; ran: string; tolerance: number; ok: boolean; error?: string;
  log_tail?: string; worst?: Num; problems?: string[]; n?: number; want_n?: number; seconds?: number;
  terms?: { name: string; label: string; b: Num; se: Num; got_b: Num; got_se: Num; rel_b: Num; rel_se: Num }[];
}
export interface Entry {
  id: TestId; ts: string; dataId: string | null; by?: string; dataIdFull?: string; maupOf?: TestId | null; statement: string | null; spec: Spec; unit: string;
  error?: string; cleared?: boolean; n: number; k: number; nMiss: number; nBad: number; model: string;
  terms: Term[]; wald: { stat: Num; df1: number; df2?: Num; p: Num; kind: "F" | "chi2" } | null; few: boolean;
  cuts: number[]; kappa: Num; nFe: number; nFeG: number; nZeroFe: number; G: number | null;
  r2?: Num; adj?: Num; df?: number; dfP?: Num; pseudo?: Num; disp?: Num; iter?: number;
  moran: Moran | null; frag: Frag | null;
  names?: string[]; bh?: Num[]; y_name: string; caveats: { key: string; label: string; caveat: string }[];
  stale: boolean; runs: Partial<Record<Lang, RunResult>>;
  /** The verdict's warnings (anora.analysis.flags), worded by the server. */
  flags?: Flag[];
  /** The outcome with each regressor: Pearson r with its permutation p, Spearman rho with its p. */
  corr?: { key: string; tf: string; name: string; r: Num; pr: Num; rho: Num; ps: Num }[];
  corr_note?: string;
  /** Against the plan in force when it was logged (anora.analysis.prereg). */
  plan_status?: PlanStatus;
  /** The referee round it was run in (anora.analysis.rounds), or null. */
  round?: string | null;
  plan?: { plan_id: string | null; differs: { field: string; planned: unknown; run: unknown }[] };
}
export interface RoundRequest { id: string; text: string; ts: string; by: string; answers: { tests: TestId[]; note: string; ts: string; by: string }[] }
export interface Round { id: string; title: string; opened: string; by: string; closed: string | null; tests: TestId[]; requests: RoundRequest[] }
export interface Rounds { rounds: Round[]; open: string | null }
export interface RoundEvent { event: string; round?: string; request?: string; hash: string }
export type PlanStatus = "planned" | "deviation" | "exploratory" | "pre-seal";
export interface PlannedTest { id: string; statement: string; cuts: number[] | null; spec: Partial<Spec> }
export interface Plan { title: string; authors: string; known: string; blind: boolean; bh_families: string[]; tests: PlannedTest[] }
export interface PlanBody { title: string; authors: string; known: string; blind: boolean; tests: { id?: string | null; statement: string; spec: Partial<Spec> }[] }
export interface PlanState {
  exists: boolean; sealed: boolean; sha256: string | null; sealed_sha256: string | null; modified: boolean;
  sealed_at: string | null; sealed_by: string | null; seal_hash: string | null; amendments: number; blinded: string[];
}
export interface ExploreVar {
  key: string; tf: string; label: string; n: number; missing: number; mean?: number; sd?: number | null; min?: number;
  q25?: number; median?: number; q75?: number; max?: number; bins: { lo: number; hi: number; n: number }[];
  /** Stata's kdensity with its defaults (Epanechnikov, h its default bandwidth), on x alone: null for 10 or fewer
   * distinct values or where 50 points cannot resolve the kernel (a long tail). */
  density?: { h: number; at: number[]; density: number[] } | null;
}
export interface ExplorePair { id: string; name: string; x: number; y: number }
export interface Exploration {
  unit: string; units: string; n_units: number; note: string; x: ExploreVar; y?: ExploreVar; pairs?: ExplorePair[];
  n_pairs?: number; r?: number | null; rho?: number | null;
  /** Stata's lowess y x at its defaults (bandwidth 0.8), unadjusted, at up to 100 of the units in x's order. */
  lowess?: { x: number; y: number }[];
  binned?: ExploreBin[]; binned_controls?: { key: string; tf: string; label: string }[]; binned_n?: number;
  /** r of x and y each residualised on the binned scatter's controls (Stata's pcorr); null without controls. */
  partial_r?: number | null;
  /** Lee's L under contiguity (spdep's lee): r of the two once each is averaged over a unit's neighbours, scaled by how smooth each is. */
  lee?: number | null;
  between?: { group: string; name: string; plural: string; G: number; n: number; share: number }[];
}
export interface Power {
  unit: string; units: string; n: number; k: number; df: number; alpha: number; power: number; note: string;
  rows: { key: string; tf: string; r2: number; mde: number | null }[];
}
/** GET /api/explore/bygroup: one variable summarised within each province or district. */
export interface ByGroup {
  unit: string; units: string; key: string; tf: string; label: string; group: string; name: string; plural: string;
  n: number; missing: number; no_group: number;
  rows: { id: string; name: string; n: number; mean: number; sd: number | null; min: number; q25: number; median: number; q75: number; max: number }[];
}
/** GET /api/explore/rates: a count's rate per population, raw and smoothed (src/anora/analysis/rates.py; spdep's
 * EBest, EBlocal with geoda = TRUE, probmap). b: the overall rate; a: the Empirical Bayes prior's variance. */
export interface Rates {
  unit: string; units: string; key: string; label: string; per: { key: string; label: string }; w: string;
  n: number; missing: number; b: number; a: number;
  rows: { id: string; name: string; events: number; population: number; raw: number; expected: number; excess: number;
    eb: number; spatial: number; local: number }[];
}

/** One set of inequality measures (src/anora/analysis/inequality.py): theil_l is null with a 0. */
export interface InequalityMeasures { n: number; mean: number; gini: number; theil_t: number; theil_l: number | null; cv: number }
/** GET /api/explore/inequality: how unequal one variable is across the units, weighted, split within and between groups. */
export interface Inequality extends InequalityMeasures {
  unit: string; units: string; key: string; tf: string; label: string; weight: string | null; weight_label: string | null;
  missing: number; zeros: number;
  /** The Lorenz curve from (0, 0) to (1, 1): p the share of units (or weight) smallest first, l their share of the total. */
  lorenz: { p: number; l: number }[];
  groups: null | {
    group: string; name: string; plural: string; no_group: number; total: InequalityMeasures;
    rows: (InequalityMeasures & { id: string; name: string; pop_share: number; value_share: number })[];
    within_t: number; between_t: number; within_l: number | null; between_l: number | null;
  };
}
/** GET /api/explore/correlogram: Moran's I among pairs of units in each distance band up to each Conley cutoff. */
export interface Correlogram {
  unit: string; units: string; key: string; tf: string; label: string; n: number; perms: number; seed: number; note: string;
  rows: { lo: number; hi: number; pairs: number; I: number | null; p: number | null; expected?: number; gamma?: number | null }[];
  /** The variable's variance (n - 1), which the semivariance rises towards. */
  variance?: number;
}

export interface Described {
  unit: string; units: string; note: string;
  rows: { key: string; label: string; n: number; missing: number; mean?: number; sd?: number | null; min?: number; q25?: number; median?: number; q75?: number; max?: number;
    /** summarize, detail's: m3 / m2^1.5 and m4 / m2^2 (3 for a normal); null for a constant. */
    skewness: number | null; kurtosis: number | null }[];
  /** Units with every variable; the commonest sets of variables missing together (misstable patterns); units in the rest. */
  complete: number; patterns: { missing: string[]; n: number }[]; rest: number;
}
/** One set of segregation indices of two counts (src/anora/analysis/segregation.py). */
export interface SegIndices { total_a: number; total_b: number; d: number; isolation_a: number; exposure_ab: number; isolation_b: number; exposure_ba: number; h: number }
/** GET /api/explore/segregation: how unevenly two counts are spread over the units, overall and within each group. */
export interface Segregation extends SegIndices {
  unit: string; units: string; a: string; b: string; a_label: string; b_label: string; n: number; missing: number; empty: number;
  groups: null | { group: string; name: string; plural: string; no_group: number; without: number; rows: (SegIndices & { id: string; name: string; units: number })[] };
}
/** GET /api/explore/weights: a unit level's neighbours (src/anora/analysis/weights.py; spdep's summary.nb, n.comp.nb). */
export interface Neighbours {
  unit: string; units: string; w: string; n: number; links: number; mean: number; median: number; min: number; max: number;
  nonzero: number; asymmetric: number; islands: { id: string; name: string }[]; components: number; largest: number;
  histogram: { neighbours: number; units: number }[]; most: { id: string; name: string; neighbours: number }[];
}

/** GET /api/explore/oaxaca: the gap in y between the units where by is 1 (A) and 0 (B), split by Oaxaca-Blinder
 * (src/anora/analysis/decompose.py). "by" in the parts: one number per variable in x, in x's order. */
export interface Oaxaca {
  unit: string; units: string; missing: number; y: { key: string; tf: string; label: string }; by: { key: string; label: string };
  x: { key: string; tf: string; label: string }[]; gap: number; mean_a: number; mean_b: number; n_a: number; n_b: number;
  twofold: { levels: number; coefficients: number; by: number[] };
  threefold: { levels: number; coefficients: number; interaction: number; by: number[] };
}

/** GET /api/explore/clusters: Ward's clusters of the units on 2 to 10 variables standardized, SKATER's regions
 * (contiguous on the map), k-medoids around typical units or k-means from Ward's (src/anora/analysis/cluster.py). */
/** Ward's hierarchical clusters, SKATER's contiguous regions, k-medoids (PAM) around typical units, or k-means
 * started from Ward's clusters. */
export type ClusterMethod = "ward" | "skater" | "medoids" | "kmeans";

export interface WardClusters {
  unit: string; units: string; method: ClusterMethod; min_size: number; n: number; missing: number; k: number; keys: { key: string; label: string }[];
  /** Some units equally far apart: another program may break the ties otherwise and cut other clusters. */
  ties: boolean;
  /** The Calinski-Harabasz pseudo-F (null where each cluster's units are alike) and R² for each k from 2 to 8 that
   * the tree can be cut at (a k where joins tie is left out). */
  calinski: { k: number; f: number | null; r2: number; silhouette: number }[];
  /** Cluster 1 the largest; means in each variable's own units, in keys' order. */
  /** medoid: k-medoids only, the cluster's typical unit (a real one). */
  groups: { cluster: number; n: number; means: number[]; silhouette: number; medoid?: { id: string; name: string } }[]; means: number[];
  /** Each variable's standard deviation over the n units (n - 1), the scale the clusters were formed on. */
  sd: number[];
  members: { id: string; name: string; cluster: number }[];
}

/** GET /api/explore/scale: Cronbach's alpha and the principal components of 2 to 30 variables (src/anora/analysis/scale.py). */
export interface Scale {
  /** alpha and alpha_std null below 0 (the variables covary negatively on average), as Stata's alpha shows '.'. */
  unit: string; units: string; n: number; missing: number; alpha: number | null; alpha_std: number | null; mean_r: number;
  items: { key: string; label: string; reversed: boolean; rest_r: number | null; alpha_without: number | null }[];
  pca: { eigenvalues: number[]; share: number[]; cumulative: number[]; loadings: number[][] };
}
export interface CorrMatrix { unit: string; units: string; method: "pearson" | "spearman"; keys: string[]; labels: string[]; r: (number | null)[][]; n: number[][]; note: string }
export interface ExploreBin { lo: number; hi: number; x: number; y: number; n: number }
export type LisaStat = "moran" | "gi" | "g" | "geary" | "join" | "match" | "losh";
export type LisaCluster = "HH" | "LL" | "HL" | "LH" | "OP" | "NEG" | "POS" | "hot" | "cold" | "join" | "match" | "none" | "volatile" | "zero" | "ns" | "isolate";
export interface LisaRow { id: string; name: string; value: number; p: number | null; p_adj: number | null; cluster: LisaCluster; lag?: number | null; I?: number | null; quadrant?: string | null; z?: number | null; c?: number | null; joins?: number | null; matches?: number; prob?: number | null; H?: number | null; y?: number }
export interface Lisa {
  unit: string; units: string; key: string; tf: string; label: string; stat: LisaStat; n: number; missing: number; w: string;
  /** Bivariate local Moran: the neighbours' variable. */
  y?: { key: string; tf: string; label: string };
  /** The population a count's Empirical Bayes standardised rate is per; the rows' values are those rates. */
  per?: { key: string; label: string } | null;
  /** Gi* only: Getis and Ord's global General G (binary weights); null for a variable with a negative value. */
  global_G?: { G: number | null; EG: number | null; VG: number | null; z: number | null; p: number | null } | null;
  /** Neighbour match: the nearest neighbours compared. */
  k?: number;
  perms?: number; seed?: number; global_I?: number | null; global_C?: number | null; alpha: number; adjust: "fdr" | "bonferroni" | "none"; counts: Partial<Record<LisaCluster, number>>; rows: LisaRow[]; note: string;
}
export interface PlanView { plan: Plan | null; state: PlanState; pending: string[]; done: string[]; file_sha256: string | null }
export interface PlanEvent { event: string; ts: string; by: string; hash: string; plan_sha256: string; n_planned: number }
export interface Flag { key: string; severity: "warning" | "note"; term: string; text: string }
export interface LmTest { stat: Num; df: number; p: Num }
export interface LmTests {
  id: TestId; unit: string; n: number; k: number; w: string; isolates: number; tests: LmSet; others: { w: string; isolates: number; tests: LmSet }[];
  /** Moran's I of the residuals with its exact p (spdep's lm.morantest.exact); null over 3,000 units. */
  moran_exact: { I: number; sd: number; p: number } | { error: string } | null;
  /** Koley and Bera's LM tests for the neighbours' averages of the test's variables (spreg's LMtests). */
  durbin: Record<"lm_wx" | "rlm_wx" | "lm_sdm" | "rlm_lag_sdm" | "lm_slx_error", LmTest> | { error: string };
}
/** GET /api/analyses/{id}/predictive: an OLS test's fit out of sample, with and without its explanatory variables. */
export interface PredictiveFit { r2: number | null; rmse: number; r2_loo: number | null; rmse_loo: number | null; n_loo: number }
export interface Predictive {
  id: TestId; unit: string; n: number; fe: boolean; full: PredictiveFit; without: PredictiveFit;
  block: { group: string; plural: string; G: number; held: number; r2: number | null; rmse: number; r2_without: number | null; rmse_without: number;
    worst: { id: string; name: string; n: number; rmse: number } } | null;
  block_reason: string | null;
}
/** GET /api/analyses/{id}/dfbeta: DFBETAS of an OLS test's x, the units that move its coefficient most. */
export interface Dfbeta {
  id: TestId; unit: string; n: number; key: string; tf: string; b: number; cut: number; over: number; none: number;
  rows: { id: string; name: string; dfbeta: number; b_without: number }[];
  /** Every unit's, for the map. */
  all: { id: string; dfbeta: number }[];
}
export interface AvPlot { id: TestId; unit: string; n: number; key: string; tf: string; b: number; points: { id: string; name: string; x: number; y: number }[] }
export interface Permutation { id: TestId; unit: string; n: number; key: string; tf: string; vc: "classical" | "hc1" | "cluster"; within: string | null; plural: string | null; t: number; p: number; B: number; seed: number }
export interface WildBoot { id: TestId; unit: string; n: number; key: string; tf: string; t: number; p: number; B: number; G: number; enumerated: boolean; seed: number;
  lo: number | null; hi: number | null }
export interface SensBound { k: number; r2dz_x: number | null; r2yz_dx: number | null; b: number | null; se: number | null; t: number | null; lo: number | null; hi: number | null }
export interface Sensitivity {
  id: TestId; unit: string; n: number; df: number; fe: boolean;
  rows: { key: string; tf: string; b: number; se: number; t: number; r2yd_x: number; rv_q: number; rv_qa: number;
    benchmarks: { key: string; tf: string; r2dxj_x: number; r2yxj_dx: number; bounds: SensBound[] }[];
    oster: { b_short: number; b_long: number; r2_short: number; r2_long: number; rmax: number; delta: number | null; beta_star: number | null } | null }[];
}
export interface Predictions {
  id: TestId; unit: string; n: number; model: "ols" | "poisson"; few: boolean;
  x: { key: string; tf: string }; y: { key: string; tf: string };
  rows: { x: number; y: number; lo: number | null; hi: number | null }[];
  /** Poisson only: the average derivative of the predicted count in x (Stata's margins, dydx()). */
  slope: { b: number; se: number; lo: number | null; hi: number | null } | null;
}
/** GET /api/analyses/{id}/dominance: each variable's Shapley share of an OLS test's R² (relaimpo's lmg). */
export interface Dominance {
  id: TestId; unit: string; n: number; fe: boolean; r2_base: number; r2_full: number;
  terms: { key: string; tf: string; role: "x" | "c"; share: number; standardized: number | null; beta: number | null }[];
}
/** GET /api/analyses/{id}/gwr: an OLS test as a geographically weighted regression (mgwr's). */
export interface Gwr {
  id: TestId; unit: string; n: number; fe: boolean; bw: number; aicc: number; aicc_ols: number; tr_s: number; r2: number;
  terms: { key: string; tf: string; role: "const" | "x" | "c"; q: number[] }[];
  rows: { id: string; name: string; b: number[]; se: number[] }[];
}
/** GET /api/analyses/{id}/quantile: an OLS test as a quantile regression at q (R's rq, se "ker"). */
export interface Quantile {
  id: TestId; unit: string; n: number; q: number; df: number; fe: boolean; clustered: boolean;
  terms: { key: string; tf: string; role: "x" | "c"; ols: number; b: number; se: number; p: number; lo: number; hi: number }[];
}
/** GET /api/analyses/{id}/hurdle: a Poisson test refitted as a hurdle model (pscl's hurdle). */
export interface Hurdle {
  /** the count part: zero-truncated Poisson or (negbin, as tnbreg) negative binomial with alpha and its SE. */
  dist: "poisson" | "negbin"; alpha: number | null; se_alpha: number | null;
  id: TestId; unit: string; n: number; fe: boolean; clustered: boolean; zeros: number; positive: number; dropped: number; dropped_count: number;
  terms: { key: string; tf: string; role: "x" | "c"; b_poisson: number; se_poisson: number; b: number; se: number; p: number | null;
    g: number; se_g: number; p_g: number | null }[];
  aic_poisson: number; aic: number | null;
}
/** GET /api/analyses/{id}/zip: a Poisson test refitted as zero-inflated Poisson (Stata's zip) or negative binomial
 * (dist negbin: zinb, with alpha, aic_nb and zeros.predicted_nb). */
export interface ZeroInflated {
  id: TestId; unit: string; n: number; fe: boolean; clustered: boolean; inflate: "cons" | "vars"; dist: "poisson" | "negbin";
  alpha: number | null; se_alpha: number | null; aic_nb: number | null;
  terms: { key: string; tf: string; role: "x" | "c"; b_poisson: number; se_poisson: number; b: number; se: number; p: number | null;
    g?: number; se_g?: number; p_g?: number | null }[];
  pi: number; pi_lo: number | null; pi_hi: number | null; zeros: { observed: number; predicted: number; predicted_poisson: number; predicted_nb?: number };
  aic_poisson: number; aic: number;
}
/** GET /api/analyses/{id}/negbin: a Poisson test refitted as negative binomial (NB2, Stata's nbreg). */
export interface NegBin {
  id: TestId; unit: string; n: number; fe: boolean; clustered: boolean;
  terms: { key: string; tf: string; role: "x" | "c"; b_poisson: number; se_poisson: number; b: number; se: number; p: number | null }[];
  alpha: number; se_alpha: number; lr: { stat: number; p: number }; aic_poisson: number; aic: number;
}
/** GET /api/analyses/{id}/logit: an OLS test of a 0/1 outcome (or a share: fracreg logit) refitted as a logit (Stata's logit and margins, dydx(*));
 *  link ologit / oprobit: an outcome with 3 to 10 ordered values as an ordered logit or probit (cuts, levels, counts set; share and ame null). */
export interface Logit {
  id: TestId; unit: string; n: number; dropped: number; fe: boolean; se: string; clustered: boolean; share: number | null; frac: boolean;
  link: "logit" | "probit" | "cloglog" | "ologit" | "oprobit" | "firth" | "mlogit" | "clogit" | "beta"; pseudo_r2: number | null;
  /** beta only: the precision phi (the share's variance mu (1 - mu) / (1 + phi)) and the SE of ln phi. */
  phi?: number; se_ln_phi?: number;
  /** clogit only: the groups kept (those with both a 0 and a 1). */
  groups?: number;
  /** mlogit only: the base value (the most frequent), whose coefficients are 0. */
  base?: number;
  /** logit, probit, cloglog of a 0/1 outcome: the ROC area (lroc), the shares classified right at p >= 0.5 (estat
   *  classification) and the Hosmer-Lemeshow test over deciles of p (estat gof, group(10); null under 3 groups). */
  fit?: { auc: number | null; sensitivity: number | null; specificity: number | null; correct: number;
    hl: { chi2: number; df: number; p: number; groups: number } | null } | null;
  /** firth only: whether a plain logit would have no finite fit (a variable separates the outcome). */
  separated?: boolean;
  terms: { key: string; tf: string; role: "x" | "c"; b_lpm: number; se_lpm: number; b: number | null; se: number | null; p: number | null;
    odds: number | null; ame: number | null; ame_se: number | null; brant?: { stat: number; df: number; p: number } | null;
    /** firth only: the 95% interval from the profile penalized likelihood (null where it does not close). */
    lo?: number | null; hi?: number | null;
    /** ordered and mlogit: per value (as levels), the average slope of its chance and the SE. */
    ame_by?: { ame: number; se: number }[];
    /** mlogit only: per value but the base, the coefficient, its SE and p, and the relative-risk ratio exp(b); joint: the Wald test that the term is 0 in every equation. */
    by?: { value: number; b: number; se: number; p: number | null; rrr: number }[]; joint?: { stat: number; df: number; p: number } | null }[];
  cuts?: { below: number; above: number; cut: number; se: number }[]; levels?: number[]; counts?: number[];
  /** ologit only: Brant's parallel-lines test, joint over every column (fe: the fixed-effect dummies among them), or why it failed. */
  brant?: { joint: { stat: number; df: number; p: number }; fe: boolean } | { error: string } | null;
}
/** GET /api/analyses/{id}/lag: an OLS test refitted as spatial lag (S2SLS, spreg's GM_Lag) and error (GM_Error) models. */
export interface SpatialLag {
  id: TestId; unit: string; n: number; fe: boolean; w: string; isolates: number; robust: boolean; clustered: boolean;
  method: "gm" | "ml"; ll?: number; aic?: number; ak?: number; p_ak?: number;
  hac?: { cut: number; se: number[] | null; se_rho: number | null }[]; ll_ols?: number; aic_ols?: number;
  rho: number | null; se_rho: number | null; p_rho: number | null; lag_error?: string | null;
  /** total, direct and indirect: with delta-method standard errors (se_*), Stata's formula after spregress on this fit; null over 3,000 units (direct, indirect) or |ρ| ≥ 1. */
  terms: { key: string; tf: string; role: "x" | "c"; b_ols: number; se_ols: number; b: number | null; se: number | null; p: number | null; total: number | null;
    direct: number | null; indirect: number | null; se_total: number | null; se_direct: number | null; se_indirect: number | null;
    b_err?: number; se_err?: number; p_err?: number;
    b_slx?: number; se_slx?: number; theta?: number; se_theta?: number; p_theta?: number | null }[];
  spatial_error: { lam: number; at_bound: boolean; se_lam?: number; p_lam?: number; ll?: number; aic?: number;
    /** ML only: Pace and LeSage's spatial Hausman test (spatialreg's Hausman.test). */
    hausman?: { stat: number; df: number; p: number } | { error: string } } | { error: string };
  /** Moran's I of each model's residuals (the error model's filtered by λ), p from permutations (null when too many units). */
  /** The Spatial Durbin model: the lag model with W x added (spreg's slx_lags=1). */
  sdm: { rho: number; se_rho: number; p_rho: number | null; ll?: number; aic?: number; comfac: number | null; p_comfac: number | null;
    terms: { b: number; se: number; p: number | null; theta: number; se_theta: number; p_theta: number | null; total: number | null;
      direct: number | null; indirect: number | null; se_total: number | null; se_direct: number | null; se_indirect: number | null }[] } | { error: string };
  /** The Spatial Durbin error model: the error model with W x added (errorsarlm, Durbin = TRUE). */
  sdem?: { lam: number; at_bound: boolean; se_lam: number | null; p_lam: number | null; ll?: number; aic?: number;
    terms: { b: number; se: number; p: number | null; theta: number; se_theta: number; p_theta: number | null }[] } | { error: string };
  /** The SAC model, lag and error together. GM: spreg's GM_Combo (se_lam, p_lam, ll, aic null) or, for a robust
   *  test, GM_Combo_Het (se_lam and p_lam set); ML: spatialreg's sacsarlm, all set. */
  sac?: { method: "gm" | "ml"; rho: number; se_rho: number; p_rho: number | null; lam: number; se_lam: number | null; p_lam: number | null;
    ll: number | null; aic: number | null; at_bound: boolean;
    terms: { b: number; se: number; p: number | null; total: number | null; direct: number | null; indirect: number | null;
      se_total: number | null; se_direct: number | null; se_indirect: number | null }[] } | { error: string } | null;
  moran: Partial<Record<"ols" | "lag" | "error" | "slx" | "sdm" | "sdem" | "sac", { I: number | null; p: number | null; perms: number }>>;
  slx: { df: number } | { error: string };
}
/** GET /api/analyses/{id}/tobit: an OLS test refitted as Tobit (Stata's tobit, R's survreg). */
export interface Tobit {
  id: TestId; unit: string; n: number; dropped: number; df: number; fe: boolean; se: string; clustered: boolean;
  lower: number | null; upper: number | null; n_lower: number; n_upper: number; sigma: number; se_sigma: number; p_between: number;
  terms: { key: string; tf: string; role: "x" | "c"; b_ols: number; se_ols: number; b: number; se: number; p: number | null; ame: number; ame_se: number }[];
}
/** GET /api/analyses/{id}/jackknife: an OLS test's jackknife SEs, CV3 over its clusters (summclust) or HC3. */
export interface Jackknife {
  id: TestId; unit: string; n: number; fe: boolean; se: string; model: "ols" | "poisson"; kind: "CV3" | "HC3"; G: number | null; df: number;
  /** se_cr2, df_cr2, p_cr2: CR2 with Bell-McCaffrey degrees of freedom (clubSandwich), a clustered OLS test only. */
  terms: { key: string; tf: string; role: "x" | "c"; b: number; se_test: number; se: number; p: number | null; lo_g?: number; hi_g?: number;
    se_cr2?: number; df_cr2?: number; p_cr2?: number | null }[];
}
/** GET /api/analyses/{id}/weighted?by=: an OLS test by weighted least squares (regress [aweight=], lm(weights=)). */
export interface Weighted {
  id: TestId; unit: string; by: string; n: number; n_test: number; fe: boolean; se: string | null; clustered: boolean; df: number;
  /** Kish's effective number of units, (sum w)^2 / sum w^2. */
  n_eff: number; w_ratio: number;
  terms: { key: string; tf: string; role: "x" | "c"; b_ols: number; se_ols: number; b: number; se: number; p: number | null }[];
}

/** GET /api/analyses/{id}/gamma: an OLS test of an outcome above 0 refitted as a gamma GLM with a log link (Stata's glm, family(gamma) link(log)). */
export interface Gamma {
  id: TestId; unit: string; n: number; fe: boolean; se: string; clustered: boolean; phi: number; mean: number;
  terms: { key: string; tf: string; role: "x" | "c"; b_ols: number; se_ols: number; b: number; se: number; p: number | null; ratio: number; ame: number; ame_se: number }[];
}
/** GET /api/analyses/{id}/ppml: an OLS test refitted by Poisson pseudo-maximum likelihood on its outcome untransformed. */
export interface Ppml {
  id: TestId; unit: string; n: number; dropped: number; zeros: number; fe: boolean; clustered: boolean; y_tf: string; mean: number;
  terms: { key: string; tf: string; role: "x" | "c"; b_ols: number; se_ols: number; b: number; se: number; p: number | null; ratio: number; ame: number; ame_se: number }[];
}
/** GET /api/analyses/{id}/huber: an OLS test refitted by Huber's M-estimator (statsmodels' RLM, MASS::rlm). */
export interface Huber {
  id: TestId; unit: string; n: number; singletons: number; fe: boolean; se: string; scale: number; down: number;
  terms: { key: string; tf: string; role: "x" | "c"; b_ols: number; se_ols: number; b: number; se: number; p: number | null }[];
  low: { id: string; name: string; w: number }[];
}
/** GET /api/analyses/{id}/iv: an OLS test by two-stage least squares (Stata's ivregress 2sls, fixest). */
export interface Iv {
  id: TestId; unit: string; n: number; n_test: number; fe: boolean; se: string; clustered: boolean; x: number; df: number;
  terms: { key: string; tf: string; role: "x" | "c"; endogenous: boolean; b_ols: number; se_ols: number; b: number; se: number; p: number | null }[];
  first: { F: number; df1: number; df2: number; p: number; z: { key: string; b: number; se: number }[] };
  endog: { F: number; p: number }; sargan: { stat: number; df: number; p: number } | null;
  ar: { F: number; df1: number; df2: number; p: number; kind: "interval" | "outside" | "all" | "empty" | null; lo: number | null; hi: number | null } | null;
}
/** GET /api/analyses/{id}/interaction: the test refitted with x times m (Stata's c.x##c.m and margins). */
export interface InteractionTest { est: number; se: number; stat: number | null; p: number | null; lo: number | null; hi: number | null }
export interface Interaction {
  id: TestId; unit: string; n: number; model: "ols" | "poisson"; df: number | null; few: boolean;
  x: { key: string; tf: string; role: "x" | "c"; i: number }; m: { key: string; tf: string; role: "x" | "c"; i: number };
  product: InteractionTest; at: ({ q: number; m: number } & InteractionTest)[];
}
/** GET /api/analyses/{id}/joint: a joint Wald test that some of a test's coefficients are all 0 (Stata's test). */
export interface Joint {
  id: TestId; unit: string; n: number; model: "ols" | "poisson"; terms: { key: string; tf: string; role: "x" | "c" }[];
  pick: number[]; stat: number | null; df: number[]; p: number | null; few: boolean;
}
/** GET /api/analyses/{id}/compare: one coefficient in two tests, their difference under the joint covariance (suest). */
export interface Compare {
  id: TestId; with: TestId; unit: string; model: "ols" | "poisson"; key: string; tf: string; x: number; n_a: number; n_b: number; n_both: number;
  G: number; cluster: string | null; a: { b: number; se: number }; b: { b: number; se: number }; diff: number; se: number; z: number | null;
  p: number | null; lo: number | null; hi: number | null; std: number; bound: number | null; p_tost: number | null; lo90: number | null; hi90: number | null;
}
/** GET /api/analyses/{id}/spline: x as a restricted cubic spline, tests of linearity and of any association, the curve. */
export interface Spline {
  id: TestId; unit: string; n: number; model: "ols" | "poisson"; key: string; tf: string; x: number; knots: number[]; median: number; few: boolean;
  nonlinear: { stat: number | null; df: number[]; p: number | null }; overall: { stat: number | null; df: number[]; p: number | null };
  rows: { x: number; y: number; lo: number | null; hi: number | null; linear: number }[];
}
/** GET /api/analyses/{id}/equivalence: two one-sided tests (TOST) that a coefficient lies inside (-bound, bound). */
export interface Equivalence {
  id: TestId; unit: string; n: number; model: "ols" | "poisson"; key: string; tf: string; x: number; est: number; se: number;
  df: number | null; few: boolean; bound: number; std: number | null; std_est: number | null;
  p_lower: number | null; p_upper: number | null; p: number | null; lo: number | null; hi: number | null;
}
/** GET /api/analyses/{id}/lincom: a weighted sum of a test's coefficients under its own covariance (Stata's lincom). */
export interface Lincom {
  id: TestId; unit: string; n: number; model: "ols" | "poisson"; terms: { key: string; tf: string; role: "x" | "c" }[];
  w: number[]; est: number; se: number; stat: number | null; df: number | null; p: number | null; few: boolean;
  lo: number | null; hi: number | null;
}
/** OLS: REML or ML (Stata's mixed); Poisson: 30 adapted quadrature points or Laplace (Stata's mepoisson), or
 * negative binomial counts (nb, Stata's menbreg). */
export type MixedMethod = "reml" | "ml" | "logit" | "aghq" | "laplace" | "nb";
/** GET /api/analyses/{id}/boxcox: the Box-Cox power of an OLS test's outcome as recorded (Stata's boxcox,
 * model(lhsonly)), b at that power, LR tests of -1, 0 (log) and 1. */
export interface BoxCox {
  id: TestId; unit: string; n: number; tf: string; fe: boolean; theta: number; se: number | null; lo: number | null;
  hi: number | null; ll: number; at_bound: boolean; sigma: number; tests: { theta: number; ll: number; chi2: number; p: number }[];
  terms: { key: string; tf: string; role: "const" | "x" | "c"; b: number }[];
}
/** GET /api/analyses/{id}/mixed: the test with a random intercept by group, its fixed effects left out. b_ols and
 * ll_ols: the model without it (OLS, Poisson, nbreg or logit) on the same units. */
export interface Mixed {
  id: TestId; unit: string; model: "ols" | "poisson"; n: number; no_group: number; fe: boolean; group: string; plural: string;
  method: MixedMethod; vc: "model" | "robust"; alpha: number | null;
  /** nb and logit: how far the log likelihood moves with 60 quadrature points instead of 30 (null otherwise). */
  quad_gap?: number | null;
  terms: { key: string; tf: string; role: "const" | "x" | "c"; b: number; se: number; p: number; b_ols: number;
    b_fe: number | null; se_fe: number | null }[];
  sd_u: number; sd_e: number | null; icc: number | null; ll: number; ll_ols: number; lr: number; p_lr: number; n_groups: number;
  sizes: [number, number, number];
  /** Is a random intercept enough? Hausman (Stata's hausman fe re, b_fe the within-group fit) and Mundlak's test
   * (the group means' coefficients all 0, clustered by group); sd_u and sd_e as xtreg, re (Swamy-Arora). */
  tests: { h: number; h_df: number; h_p: number | null; mundlak: number | null; mundlak_df: number; mundlak_p: number | null;
    sd_u: number; sd_e: number } | { error: string } | null;
  /** With x: that variable's slope random too (cov(unstructured)), each group's slope, the LR test against the
   * random intercept alone (conservative, as Stata's lrtest). */
  slope: { x: number; terms: { b: number; se: number; p: number }[]; sd_u0: number; sd_u1: number; corr: number | null;
    sd_e: number; ll: number; lr: number; p_lr: number; groups: { id: string; name: string; slope: number }[] } | { error: string } | null;
}
/** GET /api/analyses/{id}/regimes: the OLS test with every coefficient free across groups, and Chow's tests. */
export interface Regimes {
  id: TestId; unit: string; n: number; no_group: number; fe: boolean; group: string; plural: string;
  vc: "classical" | "white"; terms: { key: string; tf: string; role: "const" | "x" | "c" }[];
  joint: { stat: number; df: number; p: number }; cols: { stat: number; df: number; p: number }[];
  regimes: { id: string; name: string; n: number; b: number[] }[];
  /** The same regimes in the spatial lag model with one rho (spreg's GM_Lag_Regimes): b by regime in regimes' order. */
  lag: { rho: number; se_rho: number; p_rho: number | null; joint: { stat: number; df: number; p: number };
    cols: { stat: number; df: number; p: number }[]; b: number[][] } | { error: string };
  /** The same in the spatial error model with one lambda (spreg's GM_Error_Regimes; GM_Error_Het_Regimes when vc is
   * "white", the only case with lambda's standard error). */
  error: { lam: number; se_lam?: number; p_lam?: number | null; at_bound: boolean; joint: { stat: number; df: number; p: number };
    cols: { stat: number; df: number; p: number }[]; b: number[][] } | { error: string };
}
/** GET /api/analyses/{id}/correlogram: Moran's I of the test's residuals by distance band. */
export interface ResidualCorrelogram {
  id: TestId; unit: string; n: number; model: "ols" | "poisson"; perms: number; seed: number;
  rows: { lo: number; hi: number; pairs: number; I: number | null; p: number | null; expected?: number }[];
}
/** GET /api/analyses/{id}/dispersion: overdispersion checks of a Poisson test. */
export interface Dispersion {
  id: TestId; unit: string; n: number; k: number; df: number; fe: boolean; se: string;
  pearson: { stat: number; df: number; ratio: number | null; p: number | null };
  deviance: { stat: number; df: number; ratio: number | null; p: number | null };
  zeros: { observed: number; predicted: number };
  nb1: { dispersion: number; z: number | null; p: number | null };
  nb2: { alpha: number; z: number | null; p: number | null };
  ic: InfoCriteria;
}
/** Stata's estat ic: the log likelihood, AIC and BIC (k the coefficients). */
export interface InfoCriteria { ll: number; k: number; n: number; aic: number; bic: number }

export interface Diagnostics {
  id: TestId; unit: string; n: number; k: number; fe: boolean;
  terms: { key: string; tf: string; role: "x" | "c"; vif: number | null }[];
  bp: LmTest; white: LmTest | null; jb: LmTest; reset: { stat: number; df: [number, number]; p: number } | null;
  /** Sorted standardised residuals against normal quantiles (at most 1,000, evenly spaced in rank). */
  qq: { theory: number[]; resid: number[]; n: number } | null;
  ic: InfoCriteria;
  /** Belsley's condition number of the intercept and the variables (Stata's collin); null when collinear. */
  cond: number | null;
}
export type LmSet = Record<"lm_error" | "lm_lag" | "rlm_error" | "rlm_lag" | "sarma", LmTest>
export interface Residuals { unit: string; level: number | null; n: number; ids: string[]; y: Num[]; fitted: Num[]; resid: Num[]; std: Num[]; what: string }
export interface EveryRow {
  unit: string; name: string; level: number | null; id: TestId | null; as_tested: boolean; skipped: string | null;
  error?: string; n?: number; dropped?: number; few?: boolean; terms?: { key: string; tf: string; b: Num; p: Num }[];
  fit?: Num; moran?: { I: Num; p: Num } | null;
}
export interface EveryUnit { of: TestId; ids: TestId[]; rows: EveryRow[]; note: string }
export interface CurveChoices { c?: boolean; u?: boolean; tf?: boolean; fe?: boolean; x?: number }
export interface CurveItem { rank: number; spec: Spec; b: Num; se: Num; p: Num; n: number; std: Num; lo: Num; hi: Num; as_tested: boolean }
export interface Curve {
  id: TestId; x: number; term: { key: string; tf: string; sign?: string }; dims: Required<Omit<CurveChoices, "x">>;
  n_specs: number; items: CurveItem[]; failed: { i: number; spec: Spec; error: string }[];
  summary: { text: string; n: number; failed: number }; note: string; p_note: string; exploratory: true;
}
export interface Manifest {
  project: { country: string; country_name: string | null; provider: string; redistributable: boolean };
  included: { path: string; what: string }[];
  excluded: { what: string; why: string }[];
}
export interface Exported { name: string; download: string; included: Manifest["included"]; excluded: Manifest["excluded"] }
export interface Analyses {
  entries: Entry[]; m: number; runs: number; hidden: number; n: number;
  /** The log's hash chain (anora.analysis.verify_log); null before the first test. */
  chain?: { ok: boolean | null; report: string[]; last: string | null } | null;
}
export interface Job {
  id: string; kind: string; state: "queued" | "running" | "done" | "failed" | "waiting" | "stopped" | "cancelled";
  result: unknown; error: string | null; seconds: number | null; ahead: number;
  /** Checkpoints and Resume (resumeApi.ts): a test or a run starts again from its beginning when resumed. */
  restarts?: boolean;
}
export interface Tools {
  stata: { found: boolean; path: string | null; looked: string[] };
  r: { found: boolean; path: string | null; looked: string[]; packages: string[]; missing: string[] | null; note: string | null };
  python: { found: boolean; path: string | null; missing: string[] };
  timeout: number;
}
export { get, send };
