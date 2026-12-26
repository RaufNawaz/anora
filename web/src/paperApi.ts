// The table composer's calls (GET and PUT /api/paper/labels, src/anora/server/paper_routes.py, which reads and writes
// paper/labels.toml through src/anora/paper/labels.py). Kept out of api.ts, as browseApi.ts is, so parallel lanes do
// not edit the same lines.
import { get, send } from "./api";

/** One row of the composer: a term of the ticked tests, in the table's order. role "x": an explanatory variable,
 * never left out. label null: the codebook's name is used. */
export interface LabelTerm { term: string; role: "x" | "c" | "const"; name: string; label: string | null; shown: boolean }

/** paper/labels.toml as the server read it, with the ticked tests' rows. */
export interface Labels { path: string; labels: Record<string, string>; order: string[]; omit: string[]; terms: LabelTerm[] }

export type LabelsBody = Pick<Labels, "labels" | "order" | "omit">;

const q = (ids: string) => (ids ? `?ids=${encodeURIComponent(ids)}` : "");

export const paperApi = {
  labels: (ids: string) => get<Labels>(`/api/paper/labels${q(ids)}`),
  saveLabels: (ids: string, body: LabelsBody) => send<Labels>("PUT", `/api/paper/labels${q(ids)}`, body),
};
