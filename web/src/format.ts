// Number and label formatting. Numbers use thousands separators and tabular figures (in CSS).

const nf0 = new Intl.NumberFormat("en-US", { maximumFractionDigits: 0 });
const nf1 = new Intl.NumberFormat("en-US", { maximumFractionDigits: 1, minimumFractionDigits: 1 });
const nf2 = new Intl.NumberFormat("en-US", { maximumFractionDigits: 2, minimumFractionDigits: 2 });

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

export function capitalise(s: string | null | undefined): string {
  if (!s) return "";
  return s.charAt(0).toUpperCase() + s.slice(1);
}

/** "ids_and_geometry" -> "Ids and geometry". */
export function checkName(s: string): string {
  return capitalise(s.replace(/_/g, " "));
}

/** The label of a level for a count: the singular for one, else the plural. */
export function levelLabel(name: string | null, plural: string | null, n: number): string {
  const one = name ?? "unit";
  return capitalise(n === 1 ? one : plural ?? `${one}s`);
}
