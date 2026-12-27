"""Writes a private copy of the Shrines viewer page with the sample's tables in it, for recording the synthetic goldens
(docs/PLAN_1_0.md A14; docs/findings/synthetic_goldens_2026-12.md).

The page is tests/parity/pakistan/source/viewer_index.html, read and never edited. Its embedded data (Pakistan's
atlas, gzipped JSON in base64, the encoding tests/parity/pakistan/source/check_conjecture_reference.py reads) is
replaced by the sample's, and CHANGES below are made to its code, each by exact text that must occur exactly once.
Nothing else of the page changes: its statistics (cjData, runSpec, fitOLS, fitPoisson, Moran's I, Conley, the
placebo, fragility, the generated Stata and R code) are the viewer's own, so goldens recorded from this page stay an
independent reference for Anora's engine, as the Pakistan goldens are.

The data come from a sample project (`anora demo`, src/anora/sample; made up, CC0 1.0): every unit's id, name and
geometry as the frame holds them (build/frame/units.parquet, exact coordinates, so the viewer's centroids and
shared-vertex contiguity are computed on the polygons Anora reads), the hexagons of the frame's crosswalk, and every
variable's values at each level, label, group and direction as Anora's project context reads the layers
(anora.analysis.context.project_context_for). The viewer's other tables (shrine sites, leads, places, cities,
checks, coverage, research findings) are left empty: no specification reads them. The page has four levels; the
sample has three (province, district, hexagons), so the viewer's tehsil level is an empty collection and no
tehsil specification is recorded.

Usage, from the repository root (the page is a build artefact, never committed: it carries the viewer's code):
    python tools/goldens/sample_page.py OUT.html                   # builds the sample in a temporary folder
    python tools/goldens/sample_page.py OUT.html --sample FOLDER   # a sample already built by `anora demo FOLDER`
"""
from __future__ import annotations

import argparse
import base64
import contextlib
import gzip
import io
import json
import math
import re
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / "tests" / "parity" / "pakistan" / "source" / "viewer_index.html"
BLOB = re.compile(r'atob\(("[A-Za-z0-9+/=]*")\)')

# The page's code changed for the sample's shape, each (what, old text, new text). Nothing here is statistics:
# the first is how the viewer reads a unit's province from its id, the second which variables can be an exposure.
CHANGES = [
    (("A district's province is its id's first 4 characters (the sample's XSM1 holds XSM101..XSM112); Pakistan's "
     "p-codes put it in the first 3 (PK617 is in PK6). Read by adminOf, so by fixed effects, clusters, the "
     "leave-one-province-out rows and the Stata request's group columns."),
     "u === 'province' ? f.id : dist[i] ? dist[i].slice(0, 3) : null,",
     "u === 'province' ? f.id : dist[i] ? dist[i].slice(0, 4) : null,"),
    (("The exposures a Poisson model may take: the sample's population, where the viewer listed Pakistan's two "
     "population columns. Read by validSpec only."),
     "const EXPO = ['pop2023', 'pop_kontur_2023'];",
     "const EXPO = ['population'];"),
]


def _num(v):
    """A JSON number or null: NaN and None are missing; whole floats stay floats (the same double in JavaScript)."""
    if v is None:
        return None
    v = float(v) if not isinstance(v, int) else v
    return None if isinstance(v, float) and not math.isfinite(v) else v


def data(sample: Path) -> dict:
    """The page's D for a sample project: the shape the viewer's build writes (see the module docstring)."""
    import geopandas as gpd
    from shapely.geometry import mapping

    from anora.analysis.context import project_context_for
    ctx = project_context_for(sample)
    if ctx.units != ["hex", "district", "province"]:
        raise SystemExit(f"{sample}: expected the sample's levels (hex, district, province), found {ctx.units}")
    units = gpd.read_parquet(sample / "build" / "frame" / "units.parquet")
    D: dict = {}
    for u in ("province", "district"):
        t = ctx.tables[u]
        geom = dict(zip(units["unit_id"].astype(str), units.geometry))
        feats = []
        for i, (uid, name) in enumerate(zip(t.ids, t.names)):
            props = {"id": uid, "name": name}
            props.update({k: _num(col[i]) for k, col in t.columns.items()})
            feats.append({"type": "Feature", "properties": props, "geometry": mapping(geom[uid])})
        D[u] = {"type": "FeatureCollection", "features": feats}
    D["tehsil"] = {"type": "FeatureCollection", "features": []}
    h = ctx.tables["hex"]
    cols = list(h.columns)
    D["hex"] = {"cols": cols, "rows": [[hid, *(_num(h.columns[c][i]) for c in cols)] for i, hid in enumerate(h.ids)]}
    for k in ("sites", "leads", "places", "cities", "checks", "coverage"):
        D[k] = []
    D["research"] = None
    D["indicators"] = [{"key": v.key, "label": v.label, "group": v.group, "good": v.good,
                        "def": f"{v.label}, from the sample (anora demo).", "units": list(v.units)}
                       for v in ctx.variables.values()]
    return json.loads(json.dumps(D, allow_nan=False))           # plain JSON values, as the page parses them


def page(D: dict) -> str:
    """The viewer's page with D embedded (gzip, then base64, as the viewer's build embeds its data) and CHANGES."""
    html = SOURCE.read_text(encoding="utf-8")
    blobs = BLOB.findall(html)
    if len(blobs) != 1:
        raise SystemExit(f"{SOURCE}: expected one embedded data blob, found {len(blobs)}")
    raw = json.dumps(D, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    b64 = base64.b64encode(gzip.compress(raw, compresslevel=9, mtime=0)).decode("ascii")
    html = html.replace(blobs[0], json.dumps(b64), 1)
    for what, old, new in CHANGES:
        if html.count(old) != 1:
            raise SystemExit(f"{SOURCE}: expected exactly one {old!r} ({what})")
        html = html.replace(old, new, 1)
    return html


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("out", type=Path, help="the page to write (outside the repository's tracked files)")
    ap.add_argument("--sample", type=Path, help="a sample project built by `anora demo` (default: build one)")
    ap.add_argument("--data", type=Path, help="also write the embedded data as plain JSON here, for checking")
    a = ap.parse_args(argv)
    with tempfile.TemporaryDirectory() as tmp:
        sample = a.sample
        if sample is None:
            from anora import sample as smp
            sample = Path(tmp) / "sample"
            with contextlib.redirect_stdout(io.StringIO()):     # the frame build's report
                smp.build(sample, say=lambda *_: None)
        D = data(sample.resolve())
    a.out.parent.mkdir(parents=True, exist_ok=True)
    a.out.write_text(page(D), encoding="utf-8", newline="\n")
    if a.data:
        a.data.write_text(json.dumps(D, separators=(",", ":"), ensure_ascii=False), encoding="utf-8")
    n = {u: len(D[u]["features"]) for u in ("province", "district")} | {"hex": len(D["hex"]["rows"])}
    print(f"wrote {a.out}: the sample's {n} with {len(D['indicators'])} variables; {len(CHANGES)} lines of the "
          f"viewer's code changed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
