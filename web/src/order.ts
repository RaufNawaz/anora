// The composer's row order merged into paper/labels.toml's project-wide [rows] order (PLAN_1_0 0.4). One file serves
// every table, so moving a row while composing some tests changes only those tests' terms: a term saved for a table
// not shown keeps its place, the shown terms take the places they held in the order, in their new sequence, and a
// shown term the order did not name yet goes at its end. anora.paper.labels.ordered reads it the same way: the terms
// a table has, in the order's sequence, among the places they take by default.

/** saved with the shown terms (now in the sequence shown) put in the places they held; the rest appended. */
export function mergeOrder(saved: readonly string[], shown: readonly string[]): string[] {
  const set = new Set(shown);
  const rest = [...shown];
  const out = saved.map((t) => (set.has(t) ? rest.shift()! : t));
  return [...out, ...rest];
}
