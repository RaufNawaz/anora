"""SKATER regions (anora.spatial.skater) against R spdep's mstree(ini = 1) and skater on a 12 x 12 queen grid:
the same tree, and the same regions numbered the same way after each of 7 cuts, and after 5 with a minimum size 15."""
import json
from pathlib import Path

import numpy as np
import pytest

from anora.spatial.skater import mst, skater

R = json.loads((Path(__file__).parent / "spdep_skater.json").read_text(encoding="utf-8"))
Z = np.array(R["Z"])


def test_tree_matches_spdep():
    np.testing.assert_allclose(mst(Z, R["nb"]), R["mst"], rtol=0, atol=1e-12)


@pytest.mark.parametrize(("key", "regions", "least"), [("groups", 8, 1), ("groups_min15", 6, 15)])
def test_regions_match_spdep(key, regions, least):
    got = skater(Z, R["nb"], regions, least)
    assert [g.tolist() for g in got] == R[key]


def test_disconnected_refused():
    with pytest.raises(ValueError, match="not connected"):
        mst(np.zeros((3, 1)), [[1], [0], []])
