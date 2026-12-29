// node web/scripts/voice.check.ts — every refusal the Test form can show says what would make it possible
// (docs/VISION_1_0.md, "Voice"; src/refusal.ts): each message valid_spec returns (src/anora/stats/run.py) is either in
// refusal.ts's SAYS_IT or has a sentence in its REMEDIES, and neither list names a message valid_spec no longer returns.
import { readFileSync } from "node:fs";
import { REMEDIES, SAYS_IT, remedy } from "../src/refusal.ts";

const run = readFileSync(new URL("../../src/anora/stats/run.py", import.meta.url), "utf8");
const body = run.slice(run.indexOf("def valid_spec("), run.indexOf("\ndef ", run.indexOf("def valid_spec(") + 1));
// Each message, an f-string's up to its first value (the value itself is the person's, e.g. "unknown unit x").
const said = [...body.matchAll(/return (f?)"([^"]*)"/g)].map(([, f, m]) => (f ? m!.slice(0, m!.indexOf("{")) : m!));
let bad = 0;
const fail = (what: string) => { bad++; console.error(`FAIL ${what}`); };
if (said.length < 20) fail(`only ${said.length} messages read from valid_spec: has run.py moved it?`);
for (const m of new Set(said)) {
  const sample = m.endsWith(" ") ? `${m}x` : m;
  if (!SAYS_IT.includes(m) && !remedy(sample)) fail(`"${m}" says nothing of what would make the test possible: add it to refusal.ts`);
  if (SAYS_IT.includes(m) && remedy(sample)) fail(`"${m}" is in both lists`);
}
for (const m of [...SAYS_IT, ...REMEDIES.map(([r]) => r)]) if (!said.includes(m)) fail(`refusal.ts names "${m}", which valid_spec no longer returns`);
if (remedy("unknown unit tehsil") !== "Choose a unit of analysis from the list" || remedy("unknown unit") !== null) fail("a message naming a value");
if (bad) process.exit(1);
console.log(`voice: every one of valid_spec's ${new Set(said).size} refusals says what would make the test possible`);
