"""tools/goldens/sample_page.py (docs/PLAN_1_0.md A14): the Shrines viewer's page with the sample's tables in place of
Pakistan's, in the encoding check_conjecture_reference.py reads, its code changed only by the listed CHANGES, and no
Pakistan or GADM data left in it (tools/release/public_tree.py's markers)."""
from __future__ import annotations

import base64
import contextlib
import gzip
import importlib.util
import io
import json
import re
from pathlib import Path

import geopandas as gpd
import pytest
from shapely.geometry import mapping

ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / "tests" / "parity" / "pakistan" / "source" / "viewer_index.html"
pytestmark = pytest.mark.skipif(not SOURCE.is_file(), reason="the viewer's page is in the private repository only")


def _tool(rel):
    spec = importlib.util.spec_from_file_location(Path(rel).stem, ROOT / rel)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    from anora import sample
    folder = tmp_path_factory.mktemp("sample_page") / "sample"
    with contextlib.redirect_stdout(io.StringIO()):
        sample.build(folder, say=lambda *_: None)
    sp = _tool("tools/goldens/sample_page.py")
    return folder, sp, sp.data(folder)


def test_the_data_are_the_samples_in_the_viewers_shape(built):
    folder, _, D = built
    assert {u: len(D[u]["features"]) for u in ("province", "district", "tehsil")} == \
        {"province": 4, "district": 48, "tehsil": 0}
    assert D["hex"]["cols"] == ["n_clinics"] and len(D["hex"]["rows"]) > 1000
    assert sorted(i["key"] for i in D["indicators"]) == \
        ["clinics_per_10k", "health_budget_pp", "n_clinics", "population", "welfare"]
    units = gpd.read_parquet(folder / "build" / "frame" / "units.parquet")
    geom = dict(zip(units["unit_id"].astype(str), units.geometry))
    for u in ("province", "district"):
        for f in D[u]["features"]:
            # exact coordinates: the viewer's centroids and shared-vertex neighbours are of the polygons Anora reads
            assert f["geometry"] == json.loads(json.dumps(mapping(geom[f["properties"]["id"]])))
    assert all(D[k] == [] for k in ("sites", "leads", "places", "cities", "checks", "coverage"))


def test_the_page_embeds_them_as_the_reference_script_reads_and_changes_only_the_listed_lines(built):
    _, sp, D = built
    html = sp.page(D)
    # check_conjecture_reference.py's own reading of the page's data
    got = json.loads(gzip.decompress(base64.b64decode(json.loads(re.findall(r'atob\(("[A-Za-z0-9+/=]*")\)', html)[0]))))
    assert got == D
    src = SOURCE.read_text(encoding="utf-8")
    blob = sp.BLOB.findall(src)[0]
    want = src.replace(blob, sp.BLOB.findall(html)[0])
    for _, old, new in sp.CHANGES:
        assert src.count(old) == 1 and html.count(new) == 1
        want = want.replace(old, new)
    assert html == want
    assert len(sp.CHANGES) == 2


def test_no_pakistan_or_gadm_data_is_left(built):
    _, sp, D = built
    pt = _tool("tools/release/public_tree.py")
    raw = json.dumps(D, ensure_ascii=False).encode()
    assert pt.markers("sample_data.json", raw) == []
    # The page itself carries its data in the viewer's encoding, which is that marker by design, and nothing else.
    assert pt.markers("sample_page.html", sp.page(D).encode()) == \
        ["a long base64 gzip run (data embedded as the Shrines viewer embeds it)"]
    assert b"PK617" not in raw and b"Pakistan" not in raw
