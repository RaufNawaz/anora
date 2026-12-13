"""Stata replication code for a recorded test: port of the viewer's stataCode (viewer_index.html
lines 6434-6511). The text is the viewer's, character for character."""
from __future__ import annotations

from anora.codegen.data import js_len, one_line, signl, stata_name, test_data, viewer_result
from anora.codegen.jsnum import js_str
from anora.stats.context import Context
from anora.stats.design import cluster_of


def _tf_expr(tf: str, k: str, log1p: str) -> str:
    """The Stata expression for column k under tf (z-scoring is done later); log1p is passed in whole."""
    if tf.startswith("log1p"):
        return log1p
    if tf.startswith("asinh"):
        return f"asinh({k})"
    return k


def stata_code(ctx: Context, e: dict) -> str:
    """The viewer's stataCode(e)."""
    s = e["spec"]
    vars_ = [
        ("y", s["y"]),
        *((f"x{i + 1}", v) for i, v in enumerate(s["x"])),
        *((f"c{i + 1}", v) for i, v in enumerate(s["c"])),
    ]
    L = [f"* Test #{e['id']} from {ctx.code_header}, recorded {e['ts']}"]
    if s.get("statement"):
        L.append(f'* "{one_line(s["statement"])}"')
    L.extend(f"* expected sign of x{i + 1} ({v['key']}): {signl(v.get('sign'))}" for i, v in enumerate(s["x"]))
    if s.get("places"):
        raise NotImplementedError("the places filter is not supported")
    T = test_data(ctx, e)
    rows, groups, keys = T["rows"], T["groups"], T["keys"]
    short = {k: stata_name(k, i) for i, k in enumerate(keys)}
    # Widths for `input`'s str# types: the longest id and group value (str0 is invalid, hence 1).
    idw = max([1, *(js_len(r[0]) for r in rows)])
    ng = len(groups)
    gw = [max([1, *(js_len(r[1 + j] or "") for r in rows)]) for j in range(ng)]
    clv = cluster_of(s.get("se"))
    unit1 = ctx.unit1[s["unit"]]
    its = f", its {' and '.join(groups)}" if ng else ""
    L.append(
        f"* Data: every {unit1} ({len(rows)}), its id{its} and the {len(keys)} columns this test reads. "
        'Missing is "."'
    )
    L.append("clear")
    gdecl = "".join(f" str{gw[j]} {g}" for j, g in enumerate(groups))
    L.append(f"input str{idw} id{gdecl} double({' '.join(short[k] for k in keys)})")
    for r in rows:
        gpart = "".join(f'"{"" if v is None else v}" ' for v in r[1:1 + ng])
        vpart = " ".join("." if v is None else v for v in r[1 + ng:])
        L.append(f'"{r[0]}" {gpart}{vpart}')
    L.append("end")
    # String groups become numeric g_<group>, which i.g_ and vce(cluster g_) need.
    L.extend(f"encode {g}, generate(g_{g})" for g in groups)
    names = []
    for nm, v in vars_:
        k = short[v["key"]]
        L.append(f"generate double {nm} = {_tf_expr(v['tf'], k, f'ln(1 + {k})')}")
        names.append(nm)
    ex = short[s["exposure"]] if s["model"] == "poisson" and s.get("exposure") else None
    L.append("mark touse")
    L.append(
        f"markout touse {' '.join(names)}{' ' + ex if ex else ''}{''.join(' g_' + g for g in T['used'])}"
    )
    if ex:
        L.append(f"replace touse = 0 if {ex} <= 0")
    # As the viewer: under fixed effects a group with a zero count everywhere is dropped.
    if s["model"] == "poisson" and s.get("fe"):
        L.append(f"bysort g_{s['fe']}: egen double __any = max(y * touse)")
        L.append("replace touse = 0 if __any == 0")
    # z-scores on the final sample only (after markout), as the viewer standardises.
    for nm, v in vars_:
        if v["tf"].endswith("z"):
            L.append(f"quietly summarize {nm} if touse")
            L.append(f"replace {nm} = ({nm} - r(mean)) / r(sd) if touse")
    rhs = " ".join(names[1:]) + (f" i.g_{s['fe']}" if s.get("fe") else "")
    vce = f"vce(cluster g_{clv})" if clv else "vce(robust)"
    if s["model"] == "poisson":
        L.append(f"poisson y {rhs} if touse, {vce}{f' exposure({ex})' if ex else ''}")
    else:
        L.append(f"regress y {rhs} if touse{'' if s['se'] == 'classical' else ', ' + vce}")
    cuts = ", ".join(js_str(c) for c in (e.get("cuts") or []))
    moran = e.get("moran")
    L.append(
        f"* The viewer's Conley SEs: Bartlett kernel, cutoffs {cuts} km, between the centroids in "
        "cent_lat and cent_lon,"
    )
    L.append(
        "* with the robust SEs' small-sample factor. A user-written command (e.g. acreg) may use another "
        "kernel or factor: compare, do not expect equality."
    )
    L.append(
        f"* Moran's I in the viewer used {moran['w'] if moran is not None else 'no weights'} "
        "(Cliff-Ord test for OLS residuals, two-sided)."
    )
    L.extend(viewer_result(e, "*"))
    return "\n".join(L)
