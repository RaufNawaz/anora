"""Fit statistics of a 0/1 model (anora.stats.classify.fit_stats) against Stata 19's lroc, estat classification and
estat gof, group(10), on Stata's own predicted probabilities (stata_classify.json; data set B takes 8 values of p, so
the deciles collapse to 8 groups)."""
import json
from pathlib import Path

import numpy as np
import pytest

from anora.stats.classify import fit_stats

REF = json.loads((Path(__file__).parent / "stata_classify.json").read_text())


@pytest.mark.parametrize("case", ["A_logit", "A_probit", "B_logit", "B_probit"])
def test_fit_stats_match_stata(case):
    """AUC to 1e-7 (p is exported to about 1e-9); the classification shares exact; Hosmer-Lemeshow to 1e-9."""
    c = REF["cases"][case]
    s, m = case.split("_")
    r = fit_stats(REF["data"][s][f"p_{m}"], REF["data"][s]["y"])
    assert r["auc"] == pytest.approx(c["auc"], abs=1e-7)
    for k in ("sensitivity", "specificity", "correct"):
        assert r[k] == pytest.approx(c[k], rel=1e-12), k
    assert (r["hl"]["chi2"], r["hl"]["df"], r["hl"]["groups"]) == (pytest.approx(c["chi2"], rel=1e-9), c["df"], c["groups"])


def test_fit_stats_degenerate():
    r = fit_stats([0.2, 0.2, 0.8, 0.8], [0, 1, 0, 1])           # two values of p: no Hosmer-Lemeshow
    assert r["auc"] == 0.5 and r["hl"] is None and r["correct"] == 0.5
    assert fit_stats([0.1, 0.9], [1, 1])["auc"] is None


@pytest.mark.parametrize("case", ["C3", "C4", "C5", "C7"])
def test_hosmer_lemeshow_edges_match_lfit(case):
    """Groups whose p is all 1 or all 0 add 0 (not 0 / 0); fewer units than groups: none, as lfit refuses (r(498))."""
    from scipy.special import expit
    c = REF["lfit"][case]
    h = fit_stats(expit(np.array(c["x"])), c["y"])["hl"]
    if c["hl"] is None:
        assert h is None
    else:
        assert (h["chi2"], h["df"], h["groups"]) == (pytest.approx(c["hl"]["chi2"], rel=1e-9), c["hl"]["df"], c["hl"]["groups"])
