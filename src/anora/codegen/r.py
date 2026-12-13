"""R replication code for a recorded test: port of the viewer's rCode (viewer_index.html lines
6512-6591). The text is the viewer's, character for character."""
from __future__ import annotations

from anora.codegen.data import one_line, signl, test_data, viewer_result
from anora.codegen.jsnum import js_str
from anora.stats.context import Context
from anora.stats.design import cluster_of


def r_code(ctx: Context, e: dict) -> str:
    """The viewer's rCode(e)."""
    s = e["spec"]
    vars_ = [
        ("y", s["y"]),
        *((f"x{i + 1}", v) for i, v in enumerate(s["x"])),
        *((f"c{i + 1}", v) for i, v in enumerate(s["c"])),
    ]
    T = test_data(ctx, e)
    keys, groups, rows = T["keys"], T["groups"], T["rows"]
    L = [f"# Test #{e['id']} from {ctx.code_header}, recorded {e['ts']}"]
    if s.get("statement"):
        L.append(f'# "{one_line(s["statement"])}"')
    L.extend(f"# expected sign of x{i + 1} ({v['key']}): {signl(v.get('sign'))}" for i, v in enumerate(s["x"]))
    if s.get("places"):
        raise NotImplementedError("the places filter is not supported")
    # Ids and group ids read as text, so numeric-looking codes are never converted (or lose leading zeros).
    col_classes = ", ".join(f'{g} = "character"' for g in ["id", *groups])
    # Complete cases over the test's columns and the groups it uses (fixed effects, clusters).
    complete =", ".join(f'"{k}"' for k in [*keys, *T["used"]])
    L += [
        "# Two packages from CRAN, installed on first use",
        'for (p in c("sandwich", "lmtest")) if (!requireNamespace(p, quietly = TRUE)) install.packages(p)',
        "library(sandwich); library(lmtest)",
        (
            f"# Data: every {ctx.unit1[s['unit']]} ({len(rows)}), its id and the {len(keys)} columns this test "
            "reads. Missing is NA"
        ),
        f'd <- read.csv(colClasses = c({col_classes}), text = "',
        ",".join(["id", *groups, *keys]),
        *(",".join("NA" if v is None else v for v in r) for r in rows),
        '")',
        f"d <- d[complete.cases(d[, c({complete})]), ]",
    ]
    clv = cluster_of(s.get("se"))
    if s["model"] == "poisson" and s.get("exposure"):
        L.append(f"d <- d[d${s['exposure']} > 0, ]")
    if s["model"] == "poisson" and s.get("fe"):
        L.append(
            f"# as the viewer: a {s['fe']} whose count is zero everywhere has an infinite fixed effect; drop it"
        )
        L.append(f"d <- d[ave(d${s['y']['key']}, d${s['fe']}, FUN = max) > 0, ]")
    for nm, v in vars_:
        tf, k = v["tf"], v["key"]
        expr = f"log1p(d${k})" if tf.startswith("log1p") else f"asinh(d${k})" if tf.startswith("asinh") else f"d${k}"
        L.append(f"d${nm} <- {expr}")
        if tf.endswith("z"):  # scale() uses the n - 1 SD, as the viewer does
            L.append(f"d${nm} <- as.numeric(scale(d${nm}))")
    f = "y ~ " + " + ".join([nm for nm, _ in vars_[1:]] + ([f"factor({s['fe']})"] if s.get("fe") else []))
    if s["model"] == "poisson":
        off = f", offset = log({s['exposure']})" if s.get("exposure") else ""
        L.append(f"m <- glm({f}, family = poisson, data = d{off})")
        if clv:
            L.append(f"# clustered by {clv}, with the G/(G-1) factor Stata's poisson vce(cluster) uses")
            L.append(f'coeftest(m, vcov = vcovCL(m, cluster = ~{clv}, type = "HC0"))')
        else:
            L.append("# robust (sandwich) SEs with the n/(n-1) factor the viewer and Stata use")
            L.append('coeftest(m, vcov = vcovHC(m, type = "HC0") * nrow(d) / (nrow(d) - 1))')
    else:
        L.append(f"m <- lm({f}, data = d)")
        if clv:
            L.append(f"# clustered by {clv}: CR1, Stata's vce(cluster), and t on G - 1 df as Stata reports")
            L.append(
                f'coeftest(m, vcov = vcovCL(m, cluster = ~{clv}, type = "HC1"), '
                f"df = length(unique(d${clv})) - 1)"
            )
        else:
            L.append("summary(m)" if s["se"] == "classical" else 'coeftest(m, vcov = vcovHC(m, type = "HC1"))')
    cuts = ", ".join(js_str(c) for c in (e.get("cuts") or []))
    moran = e.get("moran")
    tail = (
        "; with the same weights, spdep::lm.morantest(m, listw, zero.policy = TRUE, alternative = 'two.sided')"
        " is the same test"
        if s["model"] == "ols"
        else "; Pearson residuals, two-sided permutation test"
    )
    L += [
        f"# The viewer's Conley SEs: Bartlett kernel, cutoffs {cuts} km, centroids in cent_lat / cent_lon, with",
        (
            "# the robust SEs' small-sample factor. fixest::feols(..., vcov = conley(cutoff = ...)) is comparable; "
            "its kernel and"
        ),
        "# small-sample conventions may differ, so compare rather than expect equality.",
        f"# Moran's I in the viewer used {moran['w'] if moran is not None else 'no weights'}{tail}.",
        *viewer_result(e, "#"),
    ]
    return "\n".join(L)
