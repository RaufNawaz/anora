// What would make a refused test possible (docs/VISION_1_0.md, "every refusal says what would make it possible"). The
// server's refusal is shown as it is written (valid_spec in src/anora/stats/run.py, whose words the parity tests hold,
// so they are not changed there); the sentence after it is read from the condition that refuses, never guessed.
// web/scripts/voice.check.ts fails when valid_spec gains a message that is in neither list below.

/** Refusals that already say what would make them possible, or that nothing in the form can make possible (the form
 * never sends a malformed specification or a places filter). */
export const SAYS_IT: readonly string[] = [
  "not a conjecture spec",
  "the composite needs 2 to 30 indicators with a direction",
  "a variable is malformed",
  "the places filter is not supported",
  "Poisson needs an untransformed count outcome",
  "k must be a whole number, 1 to 20",
  "perms must be a whole number, 99 to 20,000",
  "mperms must be a whole number, 99 to 9,999",
];

/** Each refusal (or the start of one that names a value) with what would make it possible, from its condition. */
export const REMEDIES: readonly [string, string][] = [
  ["the statement must be text", "Write the conjecture in at most 4,000 characters"],
  ["unknown unit ", "Choose a unit of analysis from the list"],
  ["too many variables", "Use at most 10 explanatory variables and 20 controls"],
  ["the composite has no components", "Give the composite its indicators"],
  ["unknown variable ", "Choose a variable from the lists"],
  ["unknown transform ", "Choose a transform from the list"],
  ["a variable appears twice", "Use each variable once: as the outcome, an explanatory variable or a control"],
  ["no explanatory variable", "Add an explanatory variable"],
  ["an expected sign is missing", "Choose the expected sign of each explanatory variable"],
  ["unknown model ", "Choose OLS or Poisson"],
  ["unknown standard errors", "Choose standard errors from the list: robust or classical for OLS, robust for Poisson, or clustered by a group the project has"],
  ["unknown fixed effects", "Choose fixed effects from the list, or none"],
  ["fixed effects or clusters at a level the unit is not below", "Choose fixed effects and clusters at a level above the unit of analysis, or none"],
  ["unknown exposure", "Choose an exposure from the list, or none"],
  ["unknown neighbour weights", "Choose contiguity or k nearest centroids"],
  ["seed must be a whole number", "Give a seed from 0 to 4,294,967,295"],
];

/** The sentence that says what would make `refused` possible, or null when the refusal says it already. */
export function remedy(refused: string): string | null {
  const hit = REMEDIES.find(([m]) => (m.endsWith(" ") ? refused.startsWith(m) : refused === m));
  return hit ? hit[1] : null;
}
