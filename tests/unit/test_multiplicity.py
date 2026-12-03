"""Holm, Bonferroni and Benjamini-Yekutieli (anora.stats.multiplicity) against statsmodels' multipletests."""
from __future__ import annotations

import numpy as np
import pytest
from statsmodels.stats.multitest import multipletests

from anora.stats.multiplicity import adjust


@pytest.mark.parametrize(("method", "ref"), [("holm", "holm"), ("bonferroni", "bonferroni"), ("by", "fdr_by")])
def test_adjust_matches_statsmodels(method, ref):
    rng = np.random.default_rng(7)
    for p in (rng.uniform(size=25), np.r_[rng.uniform(0, 0.01, 5), rng.uniform(size=10)], [0.03, 0.03, 0.5], [0.2]):
        assert adjust(p, method) == pytest.approx(multipletests(p, method=ref)[1].tolist(), rel=1e-12)
    assert adjust([], method) == []


def test_adjust_refuses_other_methods():
    with pytest.raises(ValueError, match="holm"):
        adjust([0.1], "hochberg")
