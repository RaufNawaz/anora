// The p rule for on-demand checks (decision 2; src/anora/analysis/more.py withhold_p): when the fit a check
// rests on has fewer than 10 residual degrees of freedom (n - k, or G - 1 when clustered), the server sends
// the check with its p-values null and p_rule beside them. PRuleNote says so above the check's figures,
// with "Show anyway", which puts the values back from p_rule.values on this page only: nothing is logged
// and the check is not run again. A p that is a rank among permutations is shown with the reason.
import { useId } from "react";

/** p_rule as the server sends it beside a check's answer. */
export interface PRule {
  df: number;
  min_df: number;
  why: string;
  withheld: boolean;
  text: string;
  /** Each withheld value with its path in the answer (keys and list positions). */
  values: [(string | number)[], number][];
  /** Set here, once the reader chose to see them. */
  shown?: boolean;
}

export function pRuleOf(d: unknown): PRule | null {
  return typeof d === "object" && d !== null ? (d as { p_rule?: PRule }).p_rule ?? null : null;
}

/** Whether the value at `path` in `d` was withheld by the p rule (not shown anyway): a Part says so in place of the
 * reason it gives a null p of its own (too few df, a singular covariance). */
export function heldAt(d: unknown, ...path: (string | number)[]): boolean {
  const rule = pRuleOf(d);
  return !!rule?.withheld && rule.values.some(([at]) => at.length === path.length && at.every((k, i) => k === path[i]));
}

/** `d` with its withheld p-values put back (a copy; `d` is not changed). */
export function shownAnyway<T>(d: T): T {
  const rule = pRuleOf(d);
  if (!rule?.withheld) return d;
  const out = structuredClone(d) as Record<string | number, unknown>;
  for (const [path, v] of rule.values) {
    let at: Record<string | number, unknown> = out;
    for (const k of path.slice(0, -1)) at = at[k] as Record<string | number, unknown>;
    at[path[path.length - 1]!] = v;
  }
  out.p_rule = { ...rule, withheld: false, shown: true };
  return out as T;
}

export function PRuleNote<T>(props: { d: T | null | undefined; onShow?: (d: T) => void }) {
  const id = useId();
  const rule = pRuleOf(props.d);
  if (!rule) return null;
  if (!rule.withheld) {
    return <p className="note p-rule">{rule.shown ? `p shown anyway: ${rule.why}. Read it with that in mind.` : rule.text}</p>;
  }
  return (
    <p className="note p-rule is-withheld" id={id}>{rule.text}{props.onShow && <>{" "}
        <button type="button" className="link" aria-describedby={id} onClick={() => props.onShow!(shownAnyway(props.d as T))}>Show anyway</button></>}</p>
  );
}
