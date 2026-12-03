"""A PySAL spreg script for an OLS test's spatial refit (anora.analysis.more.lag_of): the same outcome, design
matrix (the constant, the test's variables, any fixed-effect dummies) and row-standardised neighbours, written
into the script, fitted by spreg's GM_Lag and GM_Error (GM_Error_Het for a robust test), or ML_Lag and ML_Error,
the Spatial Durbin model by passing [X, W x] to the lag model (so its instruments are Anora's: spreg's slx_vars
leaves the fixed-effect dummies' lags out of them) and the Spatial Durbin error model by passing it to the error
model; by GMM also the SAC model (GM_Combo, GM_Combo_Het for a robust test; spreg has no ML SAC); and Anora's estimates at the end as comments.
"""
from __future__ import annotations

import numpy as np

from anora.codegen.data import one_line
from anora.stats.context import Context


def _arr(v) -> str:
    """The values as a Python list literal of floats, for the generated script."""
    return "[" + ", ".join(repr(float(x)) for x in v) + "]"


def spreg_code(ctx: Context, e: dict, method: str = "gm") -> str:
    """The script, as text. ValueError as lag_of's (a Poisson test, no neighbours, a bad method)."""
    from anora.analysis import more
    from anora.spatial.moran import neighbours
    d = more.lag_of(ctx, e, method)
    s = e["spec"]
    dd, _, _, _, _ = more._refit(ctx, s)
    n = dd["n"]
    X = np.column_stack([np.asarray(c, dtype=np.float64)[:n] for c in dd["X"]])
    y = np.asarray(dd["y"], dtype=np.float64)[:n]
    nb = neighbours(ctx, s, s["unit"], dd["idx"])["nb"]
    terms = [f"{v['key']}" + ("" if v["tf"] == "none" else f"_{v['tf']}") for role in ("x", "c") for v in s[role]]
    nt = len(terms)
    names = terms + [f"fe{j}" for j in range(1, X.shape[1] - nt)]
    ml = method == "ml"
    robust = d["robust"]
    L = [f"# Spatial refit of test #{e['id']} from {ctx.code_header} (Anora's lag_of, method {method})"]
    if s.get("statement"):
        L.append(f'# "{one_line(s["statement"])}"')
    L += ["# Needs numpy, libpysal and spreg (pip install numpy libpysal spreg); written for spreg 1.9",
          "import numpy as np",
          "from libpysal.weights import W",
          "from libpysal.weights.spatial_lag import lag_spatial",
          "from spreg import " + ("ML_Lag, ML_Error" if ml else "GM_Lag, TSLS, " + ("GM_Error_Het, GM_Combo_Het" if robust else "GM_Error, GM_Combo")),
          "",
          f"# {n} units: the outcome, then the design without its constant (spreg adds one)",
          f"y = np.array({_arr(y)})[:, None]",
          "X = np.array([" + ",\n              ".join(_arr(r) for r in X[:, 1:]) + "])",
          f"names = {names!r}",
          "# each unit's neighbours by position, row-standardised (a unit with none keeps a zero row)",
          f"w = W({ {i: list(map(int, a)) for i, a in enumerate(nb)}!r}, silence_warnings=True)",
          'w.transform = "r"',
          f"WX = lag_spatial(w, X[:, :{nt}])          # the test's variables' neighbour averages, not the dummies'",
          "Xd = np.hstack([X, WX])",
          f"names_d = names + ['W_' + v for v in names[:{nt}]]",
          ""]
    if ml:
        L += ["lag = ML_Lag(y, X, w, name_x=names, method='full')",
              "err = ML_Error(y, X, w, name_x=names, method='full')",
              "sdm = ML_Lag(y, Xd, w, name_x=names_d, method='full')",
              "sdem = ML_Error(y, Xd, w, name_x=names_d, method='full')"]
    else:
        rb = "'white'" if robust else "None"
        fe = X.shape[1] - 1 > nt
        L += [f"lag = GM_Lag(y, X, w=w, w_lags=1, robust={rb}, name_x=names)",
              ("err = GM_Error_Het(y, X, w=w, name_x=names)" if robust else "err = GM_Error(y, X, w=w, name_x=names)"),
              "# Spatial Durbin by S2SLS: W y instrumented by the lags of [X, W x] that are not already in it",
              "Q = lag_spatial(w, " + (f"np.hstack([X[:, {nt}:], WX])" if fe else "WX") + ")",
              f"sdm = TSLS(y, Xd, yend=lag_spatial(w, y), q=Q, robust={rb}, name_x=names_d, name_yend=['W_y'])",
              ("sdem = GM_Error_Het(y, Xd, w=w, name_x=names_d)" if robust else "sdem = GM_Error(y, Xd, w=w, name_x=names_d)"),
              f"sac = GM_Combo{'_Het' if robust else ''}(y, X, w=w, w_lags=1, name_x=names)   # lag and error together: b, rho, then lambda"]
    L += ["for name, m in (('spatial lag', lag), ('spatial error', err), ('Spatial Durbin', sdm), ('Spatial Durbin error', sdem)"
          + ("" if ml else ", ('SAC', sac)") + "):",
          "    print(name, 'coefficients:', np.round(m.betas.ravel(), 6))",
          "    print(name, 'standard errors:', np.round(np.sqrt(np.diag(m.vm)), 6))",
          "",
          "# Anora's estimates (" + ("maximum likelihood" if ml else "GMM") + "):",
          (f"#   spatial lag: not fitted ({one_line(d['lag_error'])})" if d.get("lag_error") else
           f"#   spatial lag: rho {d['rho']!r} (se {d['se_rho']!r}); "
           + "; ".join(f"{t} {r['b']!r} (se {r['se']!r})" for t, r in zip(terms, d["terms"], strict=True)))]
    se = d["spatial_error"]
    if "lam" in se:
        L.append(f"#   spatial error: lambda {se['lam']!r}" + (f" (se {se['se_lam']!r})" if "se_lam" in se else "")
                 + "; " + "; ".join(f"{t} {r['b_err']!r} (se {r['se_err']!r})" for t, r in zip(terms, d["terms"], strict=True)))
    else:
        L.append(f"#   spatial error: not fitted ({one_line(se['error'])})")
    sd = d["sdm"]
    if "rho" in sd:
        L.append(f"#   Spatial Durbin: rho {sd['rho']!r} (se {sd['se_rho']!r}); "
                 + "; ".join(f"{t} {r['b']!r}, W_{t} {r['theta']!r}" for t, r in zip(terms, sd["terms"], strict=True)))
    else:
        L.append(f"#   Spatial Durbin: not fitted ({one_line(sd['error'])})")
    sm = d.get("sdem") or {"error": "not fitted"}
    if "lam" in sm:
        L.append(f"#   Spatial Durbin error: lambda {sm['lam']!r}; "
                 + "; ".join(f"{t} {r['b']!r}, W_{t} {r['theta']!r}" for t, r in zip(terms, sm["terms"], strict=True)))
    else:
        L.append(f"#   Spatial Durbin error: not fitted ({one_line(sm['error'])})")
    sc = d.get("sac") or {"error": "not fitted"}
    if not ml and "rho" in sc:
        L.append(f"#   SAC: rho {sc['rho']!r} (se {sc['se_rho']!r}), lambda {sc['lam']!r}"
                 + (f" (se {sc['se_lam']!r})" if sc.get("se_lam") is not None else "") + "; "
                 + "; ".join(f"{t} {r['b']!r} (se {r['se']!r})" for t, r in zip(terms, sc["terms"], strict=True)))
    elif not ml:
        L.append(f"#   SAC: not fitted ({one_line(sc['error'])})")
    L.append("# spreg stops its searches earlier than Anora: expect agreement to about 1e-6 for lambda and ML's rho.")
    return "\n".join(L) + "\n"
