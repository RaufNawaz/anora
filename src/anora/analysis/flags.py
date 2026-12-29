"""The verdict's plain-language warnings on a logged test, as the viewer words them (viewer_index.html
4971-5064), for any project:

    flags(entry, ctx, codebook) -> [{"key", "severity", "term", "text"}, ...]

One list per explanatory variable, in the viewer's order; "term" is that variable's key. A pure
function: ctx (the project's Context) and codebook only name things and say what a variable is; without
them the keys stand in for labels. Severity: "warning" (do not rest a conclusion on the p as it is)
or "note" (read beside it).

    care_order(flags) -> the same warnings in the order "Read with care" shows them (decision 20)

Generic where the viewer was Pakistan's:
- coarse native support: the codebook's native_level (the level a value was really measured at)
  coarser than the test's unit, in place of the viewer's per-indicator support table;
- modelled data: the codebook's `modelled = true`;
- the Lahore row: the fragility check's "drop" row (the unit one level up holding most of x1, or the
  one anora.toml names); an entry logged with a "lahore" row is read as the viewer read it;
- the "Archive" group, which the viewer exempted from the few-distinct-values flag, has no
  counterpart.
"""
from __future__ import annotations

import math

from anora.codegen.jsnum import to_exponential, to_fixed
from anora.stats.design import cluster_of

WARN, NOTE = "warning", "note"

# The order "Read with care" shows the warnings in (PLAN_1_0 decision 20, Rauf, 26 December 2026), most severe
# first: few degrees of freedom or few clusters (so a clustered test with G - 1 under 10 says so first, decision
# 2); one unit, or one group, decides the sign (the fragility check's warnings); residual spatial autocorrelation;
# units left out for a missing value; modelled data (native support coarser than the unit, a modelled estimate);
# then the rest as the page showed them before, warnings before notes. The page shows the first three.
CARE_ORDER = (("few_clusters", "no_p"), ("drop", "lopo_sign", "lopo_p", "one_unit"), ("moran",), ("dropped",),
              ("coarse_support", "modelled"))
_CARE_RANK = {k: i for i, keys in enumerate(CARE_ORDER) for k in keys}
# Of the whole fit, so flags() words them the same on each variable: care_order keeps the first of each.
WHOLE_FIT = ("few_clusters", "no_p", "moran")


def care_order(fl: list[dict]) -> list[dict]:
    """The warnings in CARE_ORDER's order, each group (and the rest) warnings before notes, else as given, with a
    whole-fit warning repeated word for word on later variables kept once (on the first), so the three the page
    shows are three different caveats: a new list, for display (the page, the package's log.json); flags() and
    the log keep their own order."""
    seen: set = set()
    once = []
    for f in fl:
        if f["key"] in WHOLE_FIT and (f["key"], f["text"]) in seen:
            continue
        seen.add((f["key"], f["text"]))
        once.append(f)
    return sorted(once, key=lambda f: (_CARE_RANK.get(f["key"], len(CARE_ORDER)), f["severity"] != WARN))


def _ok(v) -> bool:
    """A finite real number (a bool is not one)."""
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def fn(v, d: int = 3) -> str:
    """The viewer's fn(v, d)."""
    if not _ok(v):
        return "—"
    return to_exponential(v, 2) if abs(v) >= 1e5 or (abs(v) < 1e-3 and v != 0) else to_fixed(v, d)


def fp(p) -> str:
    """The viewer's p-value text: four decimals, "< 0.0001" below that, a dash for None."""
    return "—" if p is None else "< 0.0001" if p < 0.0001 else to_fixed(p, 4)


def peq(p) -> str:
    """"p = ..." or "p < 0.0001", for running text."""
    return "p < 0.0001" if p is not None and p < 0.0001 else "p = " + fp(p)


def _sign(x) -> float:
    """Math.sign: NaN stays NaN (and differs from every sign)."""
    return math.nan if x is None or math.isnan(x) else (x > 0) - (x < 0)


def _round(x: float) -> int:
    """Math.round: halves towards +infinity."""
    return math.floor(x + 0.5)


def se_label(entry: dict, ctx=None) -> str:
    """The viewer's lab: which standard errors the test's own p uses."""
    s = entry["spec"]
    clv = cluster_of(s.get("se"))
    if clv:
        name = ctx.unit1.get(clv, clv) if ctx is not None else clv
        return f"clustered by {name} ({entry.get('G')} clusters)"
    if s["model"] == "poisson":
        return "robust (sandwich)"
    return "classical" if s.get("se") == "classical" else "robust (HC1)"


def flags(entry: dict, ctx=None, codebook: dict | None = None) -> list[dict]:
    """Every warning on each explanatory variable of a logged test; [] for a test that did not run."""
    if entry.get("error"):
        return []
    s = entry["spec"]
    u, n = entry["unit"], entry["n"]
    codebook = codebook or {}
    pois = s["model"] == "poisson"
    cls = not pois and s.get("se") == "classical"
    clv = cluster_of(s.get("se"))
    lab = se_label(entry, ctx)
    plural = ctx.unitn.get(u, u) if ctx is not None else u
    one = ctx.unit1.get(u, u) if ctx is not None else u
    min_df = ctx.min_df if ctx is not None else 10
    M = entry.get("moran")
    # Positive residual autocorrelation at 5%; negative (I below its expectation) is not flagged.
    clustered = bool(M) and M.get("p") is not None and M["p"] < 0.05 and M["I"] > M["EI"]
    F = entry.get("frag")
    level_of = (ctx.level_of if ctx is not None else None) or {}
    names_of_level = {lv: (ctx.unit1.get(k, k) if ctx is not None else k) for k, lv in level_of.items()}

    def label(k):
        """The variable's label, or its key without a Context."""
        return ctx.label(k) if ctx is not None else k

    def is_count(k):
        """The variable is a count (False without a Context)."""
        v = ctx.variables.get(k) if ctx is not None else None
        return bool(v is not None and v.is_count())

    out: list[dict] = []
    terms = entry["terms"]
    for xi, t in enumerate(x for x in terms if x["role"] == "x"):
        j = terms.index(t)
        pS = t.get("pC") if cls else t.get("pR")  # the p under the test's own SEs (classical or robust)

        def add(key, severity, text, t=t):
            """Append one warning on this term (t bound now, not at the loop's end)."""
            out.append({"key": key, "severity": severity, "term": t["key"], "text": text})

        if clv and entry.get("G") is not None and entry["G"] < 30:
            add("few_clusters", WARN,
                f"Only {entry['G']} clusters: clustered SEs with fewer than about 30 clusters are unreliable and "
                "usually too small (Cameron, Gelbach and Miller 2008). Do not rest a conclusion on this p; a wild "
                "cluster bootstrap (Stata's boottest) is the standard remedy.")
        if entry.get("few"):
            add("no_p", WARN, f"No p-value: {n} {plural} leave {n - entry['k']} residual degrees of freedom, "
                              f"fewer than {min_df}.")
        else:
            pK = t.get("pK") or []
            pH = t.get("pH")
            if pS is not None and pS < 0.05 and pH is not None and pH >= 0.05:
                add("independent_only", WARN,
                    "Distinguishable from zero only if the units are independent; not once spatial correlation is "
                    "allowed for (Conley SEs or the spatial-noise placebo).")
            if clustered:
                add("moran", WARN,
                    f"The residuals are spatially clustered (Moran's I {fn(M['I'], 2)}, {peq(M['p'])}): the {lab} p "
                    "understates the uncertainty; read the Conley ones.")
            pl = t.get("placebo")
            if pl and pl.get("capped"):
                add("placebo_capped", NOTE,
                    "This variable is smoother than the smoothest placebo noise the page draws for hexagons, so the "
                    "placebo p may be too small; test it at a polygon level as well." if u == "hex" else
                    "This variable is smoother than the smoothest neighbour-smoothed noise; the kernel placebo covers "
                    "wider correlation.")
            if any(p is None for p in pK):
                add("conley_not_pd", NOTE,
                    "At some cutoffs the Conley covariance was not positive definite (shown as —).")
        # Every unit the fit left out, as the paper's N note counts them (missing or undefined), and a Poisson FE
        # fit's separated groups; of the whole fit, so told on the first variable only.
        m, z = (entry.get("nMiss") or 0) + (entry.get("nBad") or 0), entry.get("nZeroFe") or 0
        if xi == 0 and m + z:
            sep = "in a fixed-effect group whose count is zero in every unit"
            why = (f", {m} for a missing or undefined value and {z} {sep}" if m and z else
                   " for a missing or undefined value" if m else f" {sep}")
            add("dropped", NOTE, f"{m + z} {one if m + z == 1 else plural} {'is' if m + z == 1 else 'are'} left "
                                 f"out{why}; the estimate rests on the {n} used.")
        cb = codebook.get(t["key"]) or {}
        native = cb.get("native_level")
        # Level numbers grow from the coarsest; a hexagon is finer than every level.
        sup = isinstance(native, int) and not isinstance(native, bool) and (
            u == "hex" or (u in level_of and native < level_of[u]))
        if sup:
            add("coarse_support", WARN,
                f"{label(t['key'])} is measured per {names_of_level.get(native, f'level {native}')}, so the {n} "
                f"{plural} here are not {n} independent observations of it, and the Conley p at the widest cutoff "
                "is the better guide.")
        if cb.get("modelled") is True:
            add("modelled", NOTE,
                f"{label(t['key'])} is a modelled estimate; its own prediction error is not in these standard errors.")
        dist = (entry.get("distinct") or {}).get(t["key"])
        # k + 1 distinct values against m units off the commonest one: few values shared by many units.
        if not sup and isinstance(dist, dict) and not is_count(t["key"]) and not dist.get("whole") \
                and dist["k"] + 1 < dist["m"] / 2:
            add("few_values", WARN,
                f"{label(t['key'])} takes only {dist['k'] + 1} distinct values across these {n} {plural}. If it was "
                f"measured for larger areas, the {n} units are not {n} independent observations of it, and the "
                "Conley p at the widest cutoff is the better guide; check its definition.")
        if F:
            def flip(f, j=j, t=t):
                """The refit f gives this term the other sign."""
                return bool(f) and _sign(f["b"][j]) != _sign(t["b"])

            def lost(f, j=j, pS=pS):
                """The term was below 0.05 and the refit f takes it to 0.05 or above."""
                return bool(f) and pS is not None and pS < 0.05 and f["p"][j] is not None and f["p"][j] >= 0.05

            def how(f, flip=flip):
                """What the refit f does to the estimate, in words."""
                return "changes sign" if flip(f) else "is no longer distinguishable from zero"

            # A project's "drop" row (absent when skipped), or the viewer's Lahore row: (name, nDrop, fit).
            d = F.get("drop") or {}
            row = ((d["name"], d["nDrop"], d["fit"]) if "fit" in d else
                   ("Lahore district", F["lahore"]["nDrop"], F["lahore"]["fit"]) if F.get("lahore") else None)
            if row and (flip(row[2]) or lost(row[2])):
                add("drop", WARN, f"Without {row[0]} ({row[1]} {plural}), the estimate {how(row[2])}.")
            fl = [o["name"] for o in F["lopo"] if flip(o["fit"])]
            ls = [o["name"] for o in F["lopo"] if not flip(o["fit"]) and lost(o["fit"])]  # a flip is told once
            if fl:
                add("lopo_sign", WARN, f"Dropping {' or '.join(fl)} changes the sign.")
            if ls:
                add("lopo_p", WARN, f"Dropping {' or '.join(ls)} leaves it indistinguishable from zero.")
            top = F["top"]
            if flip(top["fit"]) or lost(top["fit"]):
                add("one_unit", WARN, f"One {one}, {top['name']}, decides it: without it the estimate {how(top['fit'])}.")
            # A large move counts too, whichever way: an estimate that halves or doubles when one place is
            # left out describes that place as much as the pattern.
            cands = ([row[0::2]] if row else []) + [(top["name"], top["fit"])] + \
                [(o["name"], o["fit"]) for o in F["lopo"]]
            # An estimate of exactly 0 has no relative move (the viewer's NaN or Infinity).
            moves = [(nm, f["b"][j], (f["b"][j] - t["b"]) / abs(t["b"])) for nm, f in cands
                     if f and not flip(f) and t["b"]]
            moves = sorted((m for m in moves if abs(m[2]) > 0.5), key=lambda m: -abs(m[2]))
            if moves:
                nm, b, r = moves[0]
                more = len(moves) - 1
                tail = f"; {more} other check{'s move' if more > 1 else ' moves'} it by more than half as well" if more else ""
                add("big_move", NOTE, f"Without {nm} the estimate moves from {fn(t['b'], 3)} to {fn(b, 3)} "
                                      f"({'+' if r > 0 else ''}{_round(100 * r)}%){tail}.")
            lev = F["lev"]
            # Leverage is of the whole fit, so it is told on the first variable only; 3 x the mean is the usual rule.
            if xi == 0 and (lev["h"] > 0.5 or lev["h"] > 3 * lev["mean"]):
                add("leverage", NOTE, f"{lev['name']} has leverage {fn(lev['h'], 2)}, against an average of "
                                      f"{fn(lev['mean'], 3)}: the fit leans on it.")
    return out
