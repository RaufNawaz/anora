"""Python replication code for a recorded test. New in Anora: the viewer had Stata and R only.

python_code(ctx, e) returns a script that needs only pandas, numpy and statsmodels and carries its
own data (the same rows and columns as the Stata and R code, from anora.codegen.data.test_data).
It draws the sample by the viewer's rules (cjData, viewer_index.html lines 3094-3223), fits the
model with statsmodels, and computes the covariance explicitly with numpy so that every small-sample
factor is visible and equals Stata's:

- OLS classical: s^2 (X'X)^-1, s^2 = e'e / (n - k)                       (regress)
- OLS HC1: (X'X)^-1 X' diag(e^2) X (X'X)^-1 * n / (n - k)               (regress, vce(robust))
- OLS clustered: cluster sandwich * G/(G-1) * (n-1)/(n-k), t on G-1 df  (regress, vce(cluster))
- Poisson robust: HC0 * n / (n - 1)                                     (poisson, vce(robust))
- Poisson clustered: cluster sandwich * G/(G-1)                         (poisson, vce(cluster))

The script prints each named term (constant, x1.., c1..; not the fixed-effect dummies) as one line
`name b se`, both to 17 significant digits, and ends with the viewer's estimates as comments.
"""
from __future__ import annotations

from anora.codegen.data import one_line, signl, test_data, viewer_result
from anora.stats.context import Context
from anora.stats.design import cluster_of


def _lit(v) -> str:
    """A value from test_data's rows as a Python literal: a string (id, group), a number, or None.

    Numbers arrive as JavaScript's String(x) (shortest round-trip digits, e.g. `12.5`, `1e-7`,
    `1e+21`), which is also a valid Python numeric literal for the same double.
    """
    return "None" if v is None else v


def _str_lit(v) -> str:
    """An id or group id as a quoted Python string literal, or None."""
    return "None" if v is None else repr(v)


def _tf_expr(tf: str, k: str) -> str:
    """The pandas expression for column k under tf (z-scoring is added after it)."""
    if tf.startswith("log1p"):
        return f'np.log1p(d["{k}"])'
    if tf.startswith("asinh"):
        return f'np.arcsinh(d["{k}"])'
    return f'd["{k}"]'


def python_code(ctx: Context, e: dict) -> str:
    """A self-contained Python script reproducing the recorded test e (a log entry)."""
    s = e["spec"]
    if s.get("places"):
        raise NotImplementedError("the places filter is not supported")
    vars_ = [
        ("y", s["y"]),
        *((f"x{i + 1}", v) for i, v in enumerate(s["x"])),
        *((f"c{i + 1}", v) for i, v in enumerate(s["c"])),
    ]
    pois = s["model"] == "poisson"
    ex = s.get("exposure") if pois else None
    fe = s.get("fe") or None
    clv = cluster_of(s.get("se"))
    T = test_data(ctx, e)
    keys, groups, used, rows = T["keys"], T["groups"], T["used"], T["rows"]
    ng = len(groups)
    ykey = s["y"]["key"]

    L = [f"# Test #{e['id']} from {ctx.code_header}, recorded {e['ts']}"]
    if s.get("statement"):
        L.append(f'# "{one_line(s["statement"])}"')
    L.extend(
        f"# expected sign of x{i + 1} ({v['key']}): {signl(v.get('sign'))}" for i, v in enumerate(s["x"])
    )
    L += [
        "# Needs pandas, numpy and statsmodels (pip install pandas numpy statsmodels)",
        "import numpy as np",
        "import pandas as pd",
        "import statsmodels.api as sm",
        "",
        (
            f"# Data: every {ctx.unit1[s['unit']]} ({len(rows)}), its id"
            f"{', its ' + ' and '.join(groups) if ng else ''} and the {len(keys)} columns this test reads. "
            "Missing is None"
        ),
        f"COLUMNS = {['id', *groups, *keys]!r}",
        "ROWS = [",
    ]
    for r in rows:
        parts = [_str_lit(r[0]), *(_str_lit(v) for v in r[1:1 + ng]), *(_lit(v) for v in r[1 + ng:])]
        # A one-element tuple needs its trailing comma, or Python reads it as a parenthesised value.
        L.append(f"    ({', '.join(parts)}{',' if len(parts) == 1 else ''}),")
    L += [
        "]",
        "d = pd.DataFrame.from_records(ROWS, columns=COLUMNS)",
        f"d[{keys!r}] = d[{keys!r}].astype(\"float64\")",
        "",
        "# The sample, as the viewer draws it: every unit with all of these values (listwise deletion)",
        f"d = d.dropna(subset={[*keys, *used]!r}).copy()",
    ]
    logs = [v["key"] for _, v in vars_ if v["tf"].startswith("log1p")]
    if logs:
        L += [
            "# log(1+x) is undefined at x <= -1; the viewer refuses rather than drop those units",
            f"for k in {list(dict.fromkeys(logs))!r}:",
            "    if (d[k] <= -1).any():",
            '        raise SystemExit(f"log(1+x) is undefined for {k} <= -1: use asinh(x) instead")',
        ]
    if pois:
        expo = ", the exposure positive" if ex else ""
        L.append(f"# Poisson: the count must be a non-negative whole number{expo}")
        cond = f'(d["{ykey}"] >= 0) & (d["{ykey}"] == np.floor(d["{ykey}"]))'
        if ex:
            cond = f'(d["{ex}"] > 0) & {cond}'
        L.append(f"d = d[{cond}].copy()")
        if fe:
            L += [
                (
                    f"# as the viewer: a {fe} whose count is zero everywhere has an infinite fixed effect; "
                    "drop it"
                ),
                f'd = d[d.groupby("{fe}")["{ykey}"].transform("max") > 0].copy()',
            ]
    L.append("")
    L.append(
        "# The variables; z standardises with the mean and n-1 standard deviation of the units that remain"
    )
    for nm, v in vars_:
        L.append(f'd["{nm}"] = {_tf_expr(v["tf"], v["key"])}')
        if v["tf"].endswith("z"):
            L.append(f'd["{nm}"] = (d["{nm}"] - d["{nm}"].mean()) / d["{nm}"].std(ddof=1)')
    names = ["constant", *(nm for nm, _ in vars_[1:])]
    L += [
        "",
        "# The regressors: the constant, then each named term" + (", then the fixed effects" if fe else ""),
        "X = pd.DataFrame({\"constant\": 1.0}, index=d.index)",
        f"for nm in {names[1:]!r}:",
        "    X[nm] = d[nm]",
    ]
    if fe:
        L += [
            f"# {fe} fixed effects as dummies, the lowest {fe} id the base (as Stata's i. and R's factor())",
            f'for g in sorted(d["{fe}"].unique())[1:]:',
            f'    X["fe_" + g] = (d["{fe}"] == g).astype("float64")',
        ]
    L += [
        'y = d["y"].to_numpy(dtype="float64")',
        'Xm = X.to_numpy(dtype="float64")',
        "n, k = Xm.shape",
    ]
    if clv:
        L += [
            f'cl = d["{clv}"].to_numpy()',
            "G = len(np.unique(cl))",
            "",
            "",
            "def cluster_meat(scores):",
            "    # sum over clusters of (X_g' u_g)(X_g' u_g)'",
            "    S = np.zeros((k, k))",
            "    for g in np.unique(cl):",
            "        s = Xm[cl == g].T @ scores[cl == g]",
            "        S += np.outer(s, s)",
            "    return S",
            "",
        ]
    L.append("")
    if pois:
        if ex:
            L += [
                f"# exposure: an offset of log({ex})",
                f'off = np.log(d["{ex}"].to_numpy(dtype="float64"))',
            ]
        else:
            L.append("off = np.zeros(n)")
        L += [
            "# Converged when the deviance changes by less than 1e-12 relative, as the viewer",
            "m = sm.GLM(y, Xm, family=sm.families.Poisson(), offset=off)",
            # statsmodels stops when |change in deviance| <= tol + rtol |deviance|; tiny tol leaves the relative rule.
            "m = m.fit(maxiter=100, tol=1e-13, rtol=1e-12)",
            "if not m.converged:",
            '    raise SystemExit("the Poisson fit did not converge")',
            "b = np.asarray(m.params)",
            "mu = np.exp(Xm @ b + off)",
            "u = y - mu",
            "bread = np.linalg.inv(Xm.T @ (Xm * mu[:, None]))  # (X'WX)^-1 at the fitted means",
        ]
        if clv:
            L += [
                f"# clustered by {clv}, with the G/(G-1) factor Stata's poisson vce(cluster) uses",
                "V = bread @ cluster_meat(u) @ bread * G / (G - 1)",
            ]
        elif s["se"] == "classical":
            L += ["# model-based (non-robust) SEs", "V = bread"]
        else:
            L += [
                "# robust (sandwich) SEs with the n/(n-1) factor the viewer and Stata use",
                "V = bread @ (Xm.T @ (Xm * (u ** 2)[:, None])) @ bread * n / (n - 1)",
            ]
    else:
        L += [
            "m = sm.OLS(y, Xm).fit()",
            "b = np.asarray(m.params)",
            "e = y - Xm @ b",
            "bread = np.linalg.inv(Xm.T @ Xm)",
        ]
        if clv:
            L += [
                f"# clustered by {clv}: Stata's vce(cluster) factor G/(G-1) (n-1)/(n-k), and t on G - 1 df",
                "V = bread @ cluster_meat(e) @ bread * G / (G - 1) * (n - 1) / (n - k)",
            ]
        elif s["se"] == "classical":
            L += ["# classical SEs: s^2 (X'X)^-1", "V = bread * (e @ e) / (n - k)"]
        else:
            L += [
                "# robust SEs, HC1: Stata's vce(robust)",
                "V = bread @ (Xm.T @ (Xm * (e ** 2)[:, None])) @ bread * n / (n - k)",
            ]
    L += [
        "",
        "# The named terms (the fixed-effect dummies are not shown), to 17 significant digits",
        'print(f"N = {n}")',
    ]
    if clv:
        L.append('print(f"G = {G} clusters; t-tests take G - 1 = {G - 1} degrees of freedom")')
    L += [
        f"for j, nm in enumerate({names!r}):",
        '    print(f"{nm} {b[j]:.17g} {np.sqrt(V[j, j]):.17g}")',
        "",
        "# The viewer's Conley SEs, Moran's I and placebo are not reproduced here.",
        *viewer_result(e, "#"),
    ]
    return "\n".join(L) + "\n"
