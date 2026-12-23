"""Three points where the viewer's recorded results are wrong, and the check that replaces the recording there.

The goldens are the viewer's output, kept byte for byte (GOLDEN.sha256), and Anora is held to them. In tests with
fixed effects the viewer's fragility check was wrong at three points, by rounding or by its design, and Anora no
longer copies it (anora.stats.robust.fragility and refit):

1. A unit alone in its fixed-effect group (Islamabad, alone in its province) is fitted exactly by its own dummy:
   leverage 1, residual 0, and dropping it changes no coefficient, so its Cook's distance is 0. The viewer computed
   h = 1 -+ 1e-16 and a residual of 1e-16, so D came out anywhere from 0 to infinity (5.1, or Infinity), and named
   Islamabad "the most influential" unit. Anora names the most influential unit that is not alone.
2. Of the units with leverage 1 (each alone in its group), the viewer named the one rounding put highest; Anora,
   with h exactly 1, names the first.
3. Dropping the province holding the base group left dummies that sum to the intercept: the viewer refused the
   refit as collinear (no fit). Anora makes the lowest group left the base and fits.

check(ctx, spec, got, want) checks each of these in got against a direct fit, written here independently of
Anora's fitting code (least squares for OLS, Newton's method for Poisson, on the named columns and one indicator
per group present), and then puts the recording's values in their place, so that test_run's _judge holds
everything else to the recording as before.
"""
from __future__ import annotations

import goldens
import numpy as np

from anora.stats.design import cj_data


def direct(ctx, spec, keep):
    """The named coefficients [intercept, x..., c...] on the sample units that keep selects, with one indicator per
    group present and no intercept column (the lowest group present is the base: its indicator's coefficient is the
    intercept). Returns (b, n)."""
    d = cj_data(ctx, spec, spec["unit"])                        # the viewer's design: its sample and named columns
    m = 1 + len(spec["x"]) + len(spec["c"])
    keep = np.asarray(keep)
    fe = np.asarray(ctx.group_of(spec["fe"], spec["unit"]))[np.asarray(d["idx"])][keep]
    D = np.column_stack([(fe == v).astype(float) for v in sorted(set(fe.tolist()))])
    X = np.column_stack([np.asarray(c)[keep] for c in d["X"][1:m]] + [D])
    y = np.asarray(d["y"])[keep]
    if spec["model"] == "poisson":
        off = np.asarray(d["off"])[keep] if d.get("off") is not None else 0.0
        b = np.linalg.lstsq(X, np.log(y + 0.5) - off, rcond=None)[0]
        for _ in range(100):                                    # Newton's method on the Poisson log likelihood
            mu = np.exp(X @ b + off)
            step = np.linalg.solve(X.T @ (X * mu[:, None]), X.T @ (y - mu))
            b = b + step
            if np.max(np.abs(step)) < 1e-13 * max(1.0, float(np.max(np.abs(b)))):
                break
    else:
        b = np.linalg.lstsq(X, y, rcond=None)[0]
    return [b[m - 1], *b[:m - 1]], int(keep.sum())


def _close(got, want):
    return len(got) == len(want) and all(goldens.close(a, b, rel=1e-9) for a, b in zip(got, want, strict=True))


def _alone(ctx, spec, idx):
    """Per sample unit, whether it is the only one of its fixed-effect group."""
    g = np.asarray(ctx.group_of(spec["fe"], spec["unit"]))[idx]
    _, inv, counts = np.unique(g, return_inverse=True, return_counts=True)
    return counts[inv] == 1


def check(ctx, spec, got, want):
    """Check the three points of the module docstring in got against the direct fit, then put the recording's values
    in their place (in got)."""
    fg, fw = got.get("frag"), want.get("frag")
    if not fg or not spec.get("fe"):
        return
    u = spec["unit"]
    idx = np.asarray(cj_data(ctx, spec, u)["idx"])
    n = got["n"]
    names = [ctx.tables[u].names[f] for f in idx] if u != "hex" else None
    alone = _alone(ctx, spec, idx)
    top = fg["top"]
    assert np.isfinite(top["D"])
    if fw["top"]["name"] != top["name"]:
        # 1: the recording's top unit is alone in its group, its D rounding; got's is a real one, and its refit
        # is the direct fit without it.
        assert names is not None and alone[names.index(fw["top"]["name"])], fw["top"]
        i = names.index(top["name"])
        assert not alone[i]
        b, nn = direct(ctx, spec, np.arange(n) != i)
        assert nn == top["fit"]["n"] and _close(top["fit"]["b"][:len(b)], b), (top["fit"], b)
        fg["top"] = fw["top"]
    if fw["lev"]["name"] != fg["lev"]["name"]:
        # 2: a tie at leverage 1, between units alone in their groups.
        assert fg["lev"]["h"] == 1.0 and goldens.close(fw["lev"]["h"], 1.0, rel=1e-9)
        assert names is not None and alone[names.index(fw["lev"]["name"])] and alone[names.index(fg["lev"]["name"])]
        fg["lev"] = {**fg["lev"], "name": fw["lev"]["name"]}
    # 3: a province dropped where the recording has no fit: the direct fit.
    prov = np.asarray(ctx.group_of(ctx.top_group or "province", u))[idx]
    for o, w in zip(fg["lopo"], fw["lopo"], strict=True):
        if w["fit"] is None and o["fit"] is not None:
            b, nn = direct(ctx, spec, prov != o["id"])
            assert nn == o["fit"]["n"] and _close(o["fit"]["b"][:len(b)], b), (o["fit"], b)
            o["fit"] = None
