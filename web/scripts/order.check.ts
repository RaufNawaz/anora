// node web/scripts/order.check.ts — the composer's merge of a table's new row order into paper/labels.toml's
// project-wide order (src/order.ts): moving a row under one set of ticked tests keeps what was saved for the others.
import { mergeOrder } from "../src/order.ts";

let bad = 0;
function same(got: string[], want: string[], what: string) {
  if (JSON.stringify(got) !== JSON.stringify(want)) { bad++; console.error(`FAIL ${what}: ${JSON.stringify(got)}, want ${JSON.stringify(want)}`); }
}
// Nothing saved: the table's sequence.
same(mergeOrder([], ["lights", "x", "constant"]), ["lights", "x", "constant"], "nothing saved");
// Test A's order saved ([lights, x]); test B alone (y, z) has z moved up: A's order is kept.
same(mergeOrder(["lights", "x"], ["z", "y"]), ["lights", "x", "z", "y"], "another table's terms");
// A shared term (the constant) takes its saved place; a term new to the order goes at its end.
same(mergeOrder(["x", "lights", "constant", "q"], ["constant", "y"]), ["x", "lights", "constant", "q", "y"], "a shared term");
same(mergeOrder(["x", "constant"], ["y", "constant"]), ["x", "y", "constant"], "a new term above a saved one");
// The shown terms in their new sequence, the others where they were.
same(mergeOrder(["a", "x", "b", "c"], ["c", "x", "a"]), ["c", "x", "b", "a"], "a reorder");
if (bad) process.exit(1);
console.log("order: every merge as it should be");
