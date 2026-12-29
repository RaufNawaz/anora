// The paper's own calls (src/anora/server/paper_routes.py): the table composer's GET and PUT /api/paper/labels
// (paper/labels.toml, src/anora/paper/labels.py) and the chain badge's GET and POST /api/paper/anchor
// (src/anora/analysis/anchor.py). Kept out of api.ts, as browseApi.ts is, so parallel lanes do not edit the same lines.
import { apiUrl, get, send } from "./api";

/** One row of the composer: a term of the ticked tests, in the table's order. role "x": an explanatory variable,
 * never left out. label null: the codebook's name is used. */
export interface LabelTerm { term: string; role: "x" | "c" | "const"; name: string; label: string | null; shown: boolean }

/** paper/labels.toml as the server read it, with the ticked tests' rows. file_sha256: the SHA-256 of the bytes read
 * (null: no file), sent back as base_sha256 so a save never writes over a version it did not read (409). */
export interface Labels { path: string; labels: Record<string, string>; order: string[]; omit: string[]; terms: LabelTerm[]; file_sha256: string | null }

export type LabelsBody = Pick<Labels, "labels" | "order" | "omit">;

const q = (ids: string) => (ids ? `?ids=${encodeURIComponent(ids)}` : "");

export const paperApi = {
  labels: (ids: string) => get<Labels>(apiUrl(`/api/paper/labels${q(ids)}`)),
  saveLabels: (ids: string, body: LabelsBody, base: string | null) =>
    send<Labels>("PUT", apiUrl(`/api/paper/labels${q(ids)}`), { ...body, base_sha256: base }),
};

/** One anchored event in the log (src/anora/analysis/anchor.py): the hash it anchored and how. */
export interface Anchor { line: number; anchor: string; lines: number; how: "git" | "mail"; commit: string | null; ts: string; by?: string | null }

/** GET /api/paper/anchor: what the chain badge reads. */
export interface AnchorState { lines: number; last: string | null; version: string; git: boolean; anchors: Anchor[]; mailto: string | null }

export const anchorApi = {
  state: () => get<AnchorState>(apiUrl("/api/paper/anchor")),
  /** "git": Commit and record; "mail": the mailto: link was opened. Each appends an anchored event. */
  record: (how: "git" | "mail") => send<{ event: Anchor; state: AnchorState }>("POST", apiUrl("/api/paper/anchor"), { how }),
};
