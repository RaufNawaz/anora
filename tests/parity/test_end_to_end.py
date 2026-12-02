"""Task F: the whole chain from a specification alone to the generated Stata and R code.

valid_spec -> run_spec -> the log entry (the viewer's entryOf, lines 4433-4446, with the golden's
fixed id and timestamp) -> stata_code and r_code, compared character for character with the
viewer's recorded stataCode and rCode. Nothing recorded is fed in but the specification, the id,
the timestamp and the data id.
"""
import difflib

import goldens
import pytest
from pk import pk_context

from anora.analysis.log import entry_of
from anora.codegen.r import r_code
from anora.codegen.stata import stata_code
from anora.stats.run import run_spec, valid_spec

DATA_ID = goldens.load("meta.json")["DATA_ID"]


def _diff(got: str, want: str, what: str):
    if got == want:
        return
    lines = list(difflib.unified_diff(want.splitlines(), got.splitlines(), "viewer", "anora", n=0, lineterm=""))
    pytest.fail(f"{what} differs ({len(lines)} diff lines):\n" + "\n".join(lines[:40]))


@pytest.mark.parametrize("name", ["ols_district_hc1", "poisson_district_exposure"])
def test_spec_to_code(name):
    g = goldens.load(f"specs/{name}.json.gz")
    spec = g["spec"]
    ctx = pk_context()
    assert valid_spec(ctx, spec) is None
    res = run_spec(ctx, spec, spec["unit"], True)
    assert "error" not in res
    e = entry_of(spec, res, g["entry"]["id"], g["entry"]["ts"], DATA_ID)
    assert set(e) == set(g["entry"])
    assert e["dataId"] == g["entry"]["dataId"]
    _diff(stata_code(ctx, e), g["stataCode"], f"{name} stataCode")
    _diff(r_code(ctx, e), g["rCode"], f"{name} rCode")
