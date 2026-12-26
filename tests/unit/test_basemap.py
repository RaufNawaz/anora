"""The bundled offline basemap (PLAN_1_0 0.3, decision 11): Natural Earth 5.1.2 at 1:50m, served from web/dist so the
map draws land, lakes and ice with no network. The source files are pinned (URL, licence, SHA-256, version) in
web/public/basemap/SOURCE.md and in tools/basemap/build_basemap.py, which must agree; the built files match the
SHA-256 SOURCE.md records, carry geometry only (no names, so no font is needed) and stay under 2 MB together."""
from __future__ import annotations

import hashlib
import importlib.util
import json
import os
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
OUT = REPO / "web" / "public" / "basemap"
SOURCE_MD = OUT / "SOURCE.md"
BUILT = ("land.geojson", "lakes.geojson", "ice.geojson")


def _builder():
    spec = importlib.util.spec_from_file_location("build_basemap", REPO / "tools" / "basemap" / "build_basemap.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _row(text: str, name: str) -> str:
    rows = [line for line in text.splitlines() if line.startswith("|") and f"`{name}`" in line]
    assert len(rows) == 1, f"{name}: {len(rows)} rows in SOURCE.md"
    return rows[0]


def test_source_md_pins_every_source_as_the_builder_does():
    text = SOURCE_MD.read_text(encoding="utf-8")
    b = _builder()
    assert f"Natural Earth {b.VERSION}" in text and "public domain" in text.lower()
    for name, (sha, _target) in b.SOURCES.items():
        row = _row(text, name)
        assert b.BASE + name in row and sha in row


def test_built_files_match_source_md_and_hold_geometry_only():
    text = SOURCE_MD.read_text(encoding="utf-8")
    total = 0
    for name in BUILT:
        data = (OUT / name).read_bytes()
        total += len(data)
        row = _row(text, name)
        assert hashlib.sha256(data).hexdigest() in row
        assert f"{len(data):,}" in row
        fc = json.loads(data)
        assert fc["type"] == "FeatureCollection" and fc["features"]
        for f in fc["features"]:
            assert f["properties"] == {} and f["geometry"]["type"] == "MultiPolygon"
    assert total < 2_000_000
    assert f"{total:,}" in text


def test_rounding_drops_repeated_points_and_collapsed_rings():
    b = _builder()
    square = [[0.001, 0.001], [1.004, 0.0], [1.0, 1.0], [0.0, 1.0], [0.0, 0.0]]
    assert b.ring(square) == [[0.0, 0.0], [1.0, 0.0], [1.0, 1.0], [0.0, 1.0], [0.0, 0.0]]
    speck = [[0.001, 0.001], [0.002, 0.0], [0.0, 0.002], [0.001, 0.001]]
    assert b.ring(speck) is None
    geom = {"type": "MultiPolygon", "coordinates": [[speck], [square, speck]]}
    assert list(b.polygons(geom)) == [[b.ring(square)]]


def test_third_party_notices_name_natural_earth():
    text = (REPO / "THIRD_PARTY_NOTICES.md").read_text(encoding="utf-8")
    assert "Natural Earth" in text and "public domain" in text.lower() and "web/public/basemap/SOURCE.md" in text


@pytest.mark.skipif(not os.environ.get("ANORA_NE_CACHE"), reason="needs the pinned Natural Earth files (ANORA_NE_CACHE)")
def test_rebuild_from_the_pinned_files_gives_the_same_bytes(tmp_path):
    _builder().main(["--cache", os.environ["ANORA_NE_CACHE"], "--out", str(tmp_path)])
    for name in BUILT:
        assert (tmp_path / name).read_bytes() == (OUT / name).read_bytes(), name


def test_the_default_map_fetches_nothing_from_another_host():
    """basemap.ts asks OpenFreeMap for nothing unless the person chose it in Settings (decision 11)."""
    ts = (REPO / "web" / "src" / "basemap.ts").read_text(encoding="utf-8")
    # Module-level statements (not indented, not a declaration or comment) that fetch a style.
    top = [line for line in ts.splitlines() if "loadBasemap(" in line and not line.startswith((" ", "export", "/"))]
    assert top == ['if (chosenSource() === "openfreemap") for (const t of ["light", "dark"] as const) loadBasemap(t);']
    store = (REPO / "web" / "src" / "settingsStore.ts").read_text(encoding="utf-8")
    assert 'basemapSource: "bundled"' in store
