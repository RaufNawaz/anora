// The data browser's one call (GET /api/explore/rows, src/anora/analysis/browse.py). Kept out of api.ts so the
// parallel workbench builds do not edit the same lines (docs/PLAN_WORKBENCH_CONTRACT.md).
import { apiUrl, get } from "./api";

/** One column of a page: a variable at the unit. A blinded one's values are all null. */
export interface BrowseColumn { key: string; label: string; dataset: string | null; measure: string; blinded: boolean }

/** A page of the joined table at a unit: `matched` units pass the filter, of `total`; `values` follow `columns`. */
export interface BrowsePage {
  unit: string; total: number; matched: number; offset: number; limit: number;
  columns: BrowseColumn[];
  rows: { id: string; name: string; values: (number | null)[] }[];
}

/** What to ask for: sort is a column's key, "name" or "id". */
export interface BrowseQuery {
  unit: string; dataset?: string | null; sort?: string | null; desc?: boolean; q?: string; offset?: number; limit?: number;
}

/** A page of rows; the server sorts, filters and pages (a level can hold 125,000 hexagons). */
export function rows(b: BrowseQuery): Promise<BrowsePage> {
  const p = new URLSearchParams({ unit: b.unit, q: b.q ?? "", offset: String(b.offset ?? 0), limit: String(b.limit ?? 100) });
  if (b.dataset) p.set("dataset", b.dataset);
  if (b.sort) p.set("sort", b.sort);
  if (b.desc) p.set("desc", "1");
  return get<BrowsePage>(apiUrl(`/api/explore/rows?${p}`));
}
