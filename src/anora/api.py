"""Anora from Python: the CLI's and the server's actions as methods, for a notebook or a script.

    import anora
    p = anora.open("projects/pakistan")
    res = p.add_table("pop.csv", level=2, key="district")     # recipes/, matches/, checks/, build/layers/
    for row in res.unresolved:
        print(row["source_key"], row["suggestions"])
    p.confirm("pop", "East Lowr", "D2b")                        # matches/pop.tsv; replayed when none is left
    e = p.test("More shrines go with more welfare", "welfare", "n_shrines", "+")   # analyses/log.jsonl

Every write goes through the function the CLI or the server calls for the same action, so a project
changed here and one changed with `anora` or the page are the same files: frame_build, rebuild, new and
export run the CLI command itself (and print its report); add_*, confirm and reject call the ingest
functions `anora data` calls; test, every_unit and curve call what the conjecture endpoints call. Nothing
here computes a number of its own. See docs/API.md.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from anora import cli
from anora import project as proj
from anora.ingest import recipe as rc

__all__ = ["Project", "Refused", "Verdict", "new_project", "open_project"]


class Refused(ValueError):
    """A test the page would refuse (with the page's message), or a logged test whose code, run,
    curve or every-unit table cannot be made (it did not run, or its data changed since)."""


@dataclass
class Verdict:
    """confirm/reject: the matches/<key>.tsv row as saved, how many keys are still unresolved and,
    when none is, the re-import (anora.ingest.recipe.replay), as `anora data confirm` does."""
    row: dict
    unresolved: int
    result: rc.ImportResult | None


def _cli(argv: list[str]) -> int:
    """Run one `anora` command in this process; its exceptions propagate (cli.main would turn them
    into exit code 2). Returns the command's exit code."""
    try:
        args = cli.build_parser().parse_args(argv)
    except SystemExit as e:             # argparse exits on bad arguments; a notebook must not
        raise ValueError(f"anora {' '.join(argv)}: bad arguments (see the message above)") from e
    return int(args.func(args))


def open_project(path) -> Project:
    """The project in `path` (a folder holding anora.toml). Nothing is read beyond anora.toml."""
    proj.load(path)                     # ProjectError now, not at the first call
    return Project(Path(path))


def new_project(path, country: str, provider: str | None = None, *, h3: int | None = None, cap: int | None = None,
                level0: list[str] | None = None, study_area_note: str | None = None,
                study_area_label: str | None = None, levels: list[str] | None = None,
                level_names: list[str] | None = None, add_country_level: bool = False,
                country_name: str | None = None, licence: str | None = None,
                publisher: str | None = None) -> Project:
    """`anora new path --country ISO3 ...`: fetch the boundaries (the network is used here, and only
    here) and write anora.toml, sources.tsv and .gitignore. `levels`: provider "local" only, the CLI's
    `path:id_column:name_column[:parent_column]` mappings, coarsest first."""
    argv = ["new", str(path), "--country", country]
    # Built as the shell would type it, so cmd_new parses and checks it exactly as for `anora new`.
    for flag, v in (("--provider", provider), ("--h3", h3), ("--cap", cap), ("--study-area-note", study_area_note),
                    ("--study-area-label", study_area_label), ("--country-name", country_name),
                    ("--licence", licence), ("--publisher", publisher)):
        if v is not None:
            argv += [flag, str(v)]
    if level0:
        argv += ["--level0", *level0]
    for spec in levels or []:
        argv += ["--level", spec]
    if level_names:
        argv += ["--level-names", ",".join(level_names)]
    if add_country_level:
        argv.append("--add-country-level")
    _cli(argv)
    return open_project(path)


class Project:
    """One project folder. anora.toml is read again by every call, as each `anora` command does."""

    def __init__(self, folder: Path):
        """Hold the folder only; open_project() is the checked way in."""
        self.folder = Path(folder)

    def __repr__(self) -> str:
        """The folder, for a notebook's echo."""
        return f"anora.Project({str(self.folder)!r})"

    @property
    def p(self) -> proj.Project:
        """anora.project.Project, read from anora.toml now."""
        return proj.load(self.folder)

    def _cache(self):
        """The folder's ContextCache; .get() gives (Context, codebook), a copy each call."""
        from anora.analysis import jobs as jb
        return jb.ContextCache(self.folder)      # shared per folder; rebuilt when a layer or recipe changes

    # ---- the frame ---------------------------------------------------------------------------------

    def frame_build(self) -> list[dict]:
        """`anora frame build`: fetch what is missing, write build/frame/ (with the display geometry)
        and checks/frame.csv. Returns the checks; with a FAIL the frame is still written, to inspect."""
        _cli(["frame", "build", "--project", str(self.folder)])     # exit 1 on a FAIL; the checks say which
        return self.checks()

    def rebuild(self) -> bool:
        """`anora rebuild`: sources, frame, checks, every crosswalk and every dataset replayed from its
        recipe and saved verdicts. True when no check FAILed."""
        return _cli(["rebuild", "--project", str(self.folder)]) == cli.EXIT_OK

    def checks(self) -> list[dict]:
        """checks/frame.csv: {check, measured, reference, result, detail}; [] before the first build."""
        from anora.frame.checks import read_checks
        p = self.p
        return read_checks(p.checks_path) if p.checks_path.is_file() else []

    def status(self) -> dict:
        """What `anora status` shows: anora.toml as tables, each source's state, the frame's
        frame.json (None before a build) and its checks."""
        from anora.frame.io import META_FILE
        p = self.p
        meta = p.frame_dir / META_FILE
        sources = [{"key": s.source.key, "path": p.relative(s.source.path), "present": s.present, "sha256_ok": s.ok}
                   for s in (proj.source_states(p) if p.sources_path.is_file() else [])]
        return {"folder": str(p.folder), **p.to_toml(), "sources": sources,
                "frame": json.loads(meta.read_text(encoding="utf-8")) if meta.is_file() else None,
                "checks": self.checks()}

    @property
    def levels(self) -> dict[int, str]:
        """{level: name}, 0 the country (or the study area's level-0 rows)."""
        return dict(self.p.level_names)

    def units(self, level: int):
        """The frame's units at `level` (build/frame/units.parquet): a GeoDataFrame with unit_id, name,
        name_alt, parent_id and the geometry."""
        import geopandas as gpd

        from anora.frame.io import FILES
        p = self.p
        path = p.frame_dir / FILES["units"]
        if not path.is_file():
            raise proj.ProjectError(f"no frame has been built in {p.frame_dir}; run frame_build() first")
        u = gpd.read_parquet(path)
        if level not in set(u["level"]):
            raise proj.ProjectError(f"the frame has no level {level}; its levels are "
                                    f"{', '.join(map(str, sorted(set(u['level']))))}")
        return u[u["level"] == level].reset_index(drop=True)

    # ---- data --------------------------------------------------------------------------------------

    def datasets(self) -> list[dict]:
        """Each dataset as `anora data list` and GET /api/datasets describe it (anora.ingest.recipe.describe)."""
        p = self.p
        return [rc.describe(p, k) for k in rc.list_keys(p)]

    @staticmethod
    def _file(path) -> Path:
        """path as a Path, FileNotFoundError before any import writes a thing when it is missing."""
        path = Path(path)
        if not path.is_file():
            raise FileNotFoundError(f"{path} does not exist")
        return path

    def _key(self, name: str | None, path: Path) -> str:
        """The dataset key: name as given, else the file name made safe, as `anora data add` derives it."""
        from anora.ingest.table import dataset_key
        return name or dataset_key(path.name)

    def add_table(self, path, *, level: int, key: str, by: str = "name", parent_col: str | None = None,
                  columns: list | None = None, name: str | None = None, sheet: str | None = None) -> rc.ImportResult:
        """`anora data add FILE --level N --key COL`: pin the file in build/sources/datasets/<name>/, write
        recipes/<name>.toml, matches/<name>.tsv, checks/<name>.csv and, when no check FAILs,
        build/layers/<name>.parquet. Exact matches only: .unresolved lists every other key with its
        suggestions (confirm or reject each). `columns`: names, or dicts with codebook fields."""
        path = self._file(path)
        return self._noted(rc.add_dataset(self.p, path, key=self._key(name, path), level=level, key_column=key, by=by,
                                          parent_column=parent_col or "", columns=columns or None, sheet=sheet))

    def _verdict(self, key: str, source_key: str, unit_id: str | None, parent: str | None) -> Verdict:
        """Record a verdict on one source row of dataset key; returns it with how many rows are left and, once
        none is, the replayed import's result."""
        p = self.p
        row, left = rc.set_verdict(p, key, source_key, unit_id, parent)
        return Verdict(row, left, None if left else self._noted(rc.replay(p, key)))

    def confirm(self, key: str, source_key: str, unit_id: str, parent: str | None = None) -> Verdict:
        """`anora data confirm`: match one source key to a unit in matches/<key>.tsv; once no key is
        unresolved the dataset is imported again (its checks and layer written)."""
        return self._verdict(key, source_key, unit_id, parent)

    def reject(self, key: str, source_key: str, parent: str | None = None) -> Verdict:
        """`anora data reject`: leave one source key out, explicitly, in matches/<key>.tsv (then as confirm)."""
        return self._verdict(key, source_key, None, parent)

    def discard(self, key: str) -> dict:
        """`anora data discard`: an import no logged test used moved to build/discarded/<date>/<key>/; InUse (a
        ProjectError) names what holds it (anora.ingest.remove). The manifest; restore(key) puts it all back."""
        from anora.ingest import remove as rm
        return rm.discard(self.p, key)

    def retire(self, key: str) -> dict:
        """`anora data retire`: a dataset a logged test used hidden from the pickers, every file kept; its row."""
        from anora.ingest import remove as rm
        return rm.retire(self.p, key)

    def restore(self, key: str, folder: str | None = None) -> dict:
        """`anora data restore`: un-retire the dataset, else put its last discard (or the one in folder) back."""
        from anora.ingest import remove as rm
        return rm.restore(self.p, key, folder)

    def add_points(self, path, *, lat: str, lon: str, urban_col: str | None = None, displacement: str = "none",
                   max_outside: int = 0, value: str | None = None, stat: str = "sum", name: str | None = None,
                   sheet: str | None = None) -> rc.ImportResult:
        """`anora data add FILE --lat COL --lon COL`: points counted into every unit and hexagon
        (anora.ingest.points); writes the recipe, checks and layer as add_table does, no matches."""
        from anora.ingest import points
        path = self._file(path)
        return self._noted(points.add_points(self.p, path, key=self._key(name, path), lat=lat, lon=lon, sheet=sheet,
                                             urban_column=urban_col or "", displacement=displacement,
                                             max_outside=max_outside, value_column=value or "", value_stat=stat))

    def add_raster(self, path, *, stat: str = "mean", weights=None, band: int = 1, negatives_valid: bool = False,
                   name: str | None = None) -> rc.ImportResult:
        """`anora data add FILE.tif`: a raster's zonal statistic for every unit and hexagon
        (anora.ingest.raster); `weights` a second raster on the same grid, pinned beside it."""
        from anora.ingest import raster
        path = self._file(path)
        if weights is not None:
            self._file(weights)
        return self._noted(raster.add_raster(self.p, path, key=self._key(name, path), stat=stat, band=band,
                                             weights=weights, negatives_valid=negatives_valid))

    def add_polygons(self, path, *, id: str, extensive=(), intensive=(), polygons=None, layer: str | None = None,
                     name: str | None = None, sheet: str | None = None) -> rc.ImportResult:
        """`anora data add FILE --id COL --extensive a,b --intensive c` (with `polygons` when the values
        are in a table keyed to them): values moved onto every unit and hexagon by area
        (anora.ingest.interpolate), flagged as modelled."""
        from anora.ingest import interpolate
        path = self._file(path)
        if polygons is not None:
            self._file(polygons)
        return self._noted(interpolate.add_polygons(self.p, path, key=self._key(name, path), id_column=id,
                                                    extensive=list(extensive), intensive=list(intensive),
                                                    polygons=polygons, layer=layer, sheet=sheet))

    def add_crosswalk(self, path, *, id: str, name_col: str | None = None, level: int | None = None,
                      tolerance: float | None = None, name: str | None = None):
        """`anora crosswalk add FILE --id COL`: old boundaries compared with the frame's units at `level` (default:
        the level whose unit count is closest), written to crosswalks/<name>.tsv (anora.ingest.crosswalk)."""
        from anora import graph
        from anora.ingest import crosswalk as cw
        path = self._file(path)
        xw = cw.build_crosswalk(self.p, path, id, name_col, level, key=name,
                                tolerance=cw.SLIVER_TOLERANCE if tolerance is None else tolerance)
        graph.note_built(self.p, f"crosswalk:{xw.key}")
        return xw

    def add_bridged(self, path, *, crosswalk: str, key: str, by: str = "name", extensive=(), intensive=(),
                    weights: str = "area", name: str | None = None, sheet: str | None = None) -> rc.ImportResult:
        """`anora data add FILE --old-boundaries XW --key COL`: a table keyed to old boundaries, matched to the
        crosswalk's old units and moved onto the frame through it; flagged as modelled."""
        from anora.ingest import crosswalk as cw
        path = self._file(path)
        return self._noted(cw.add_bridged(self.p, path, key=self._key(name, path), crosswalk=crosswalk,
                                          key_column=key, by=by, extensive=list(extensive),
                                          intensive=list(intensive), weights=weights, sheet=sheet))

    def _noted(self, res: rc.ImportResult) -> rc.ImportResult:
        """The import, recorded in build/graph.json when its layer was written (anora.graph.note_built)."""
        if res.layer is not None:
            from anora import graph
            graph.note_built(self.p, f"dataset:{res.recipe.key}")
        return res

    def layer(self, key: str, column: str, level):
        """One column of a dataset's layer at `level` (a level number, or "hex"), as the map reads it
        (GET /api/datasets/{key}/layer/{column}): a Series indexed by unit id over every unit of the
        level, NaN where a unit has no value."""
        import pandas as pd
        p = self.p
        r = rc.read_recipe(p, key)
        if column not in r.column_names:
            raise KeyError(f"dataset {key} has no column {column!r}; it has {', '.join(r.column_names)}")
        self._blind([key if column == "value" else column])     # a lone "value" column goes by its dataset's key
        if level == "hex":
            from anora.frame.io import FILES
            ids = [str(c) for c in pd.read_parquet(p.frame_dir / FILES["crosswalk"], columns=["h3_id"])["h3_id"]]
        else:
            if r.kind == "table" and level != r.level:
                raise ValueError(f"dataset {key} is at level {r.level}, not {level}")
            ids = [str(u) for u in self.units(level)["unit_id"]]
        path = rc.layer_path(p, key)
        if not path.is_file():
            raise FileNotFoundError(f"dataset {key} has no layer: it is not imported or a check FAILed")
        df = pd.read_parquet(path, columns=["unit_id", column])
        s = pd.Series(df[column].to_numpy(), index=df["unit_id"].astype(str), name=column)
        return s.reindex(pd.Index(ids, name="unit_id"))

    # ---- tests -------------------------------------------------------------------------------------

    def variables(self) -> list[dict]:
        """The variables a test can use, as GET /api/variables lists them: key, label, group, count, rate,
        good, layer, units (where it has values), caveat, retired (its dataset is: anora.ingest.remove)."""
        from anora.ingest.remove import retired
        ctx, codebook = self._cache().get()
        gone = set(retired(self.p))
        vs = sorted(ctx.variables.values(), key=lambda v: (v.label.lower(), v.key))
        return [{"key": v.key, "label": v.label, "group": v.group, "count": v.is_count(), "rate": v.rate,
                 "good": v.good, "layer": v.layer, "units": v.units,
                 "caveat": str((codebook.get(v.key) or {}).get("caveat") or ""), "retired": v.layer in gone} for v in vs]

    def test(self, statement: str | dict, outcome=None, x=None, signs=None, *, controls=(), unit: str | None = None,
             model: str = "ols", se: str | None = None, fe: str | None = None, exposure: str | None = None,
             weights: str = "contig", k: int = 6, perms: int = 2000, mperms: int = 999,
             seed: int = 20261030, via: str | None = None) -> dict:
        """Run a conjecture and append it to analyses/log.jsonl (its per-unit values to
        analyses/units/<id>.json), as POST /api/conjectures does. Returns the logged entry, which holds
        "error" when the run itself failed (logged, as the page logs it). Raises Refused, with the
        page's message, for a specification the page refuses; nothing is logged then.

        test(spec) takes a specification dict as the page sends it. Otherwise: outcome, each of x and
        each control is a variable key or (key, transform); x and signs may be lists ("+", "-", or "0"
        for no prediction; a string such as "+-" gives one sign per variable). The defaults are the
        page's blank form (perms 2000, mperms 999, seed 20261030; the finest unit that is not hexagons);
        se defaults to hc1 for OLS, robust for Poisson. via: "ai:<provider>/<model>" when an AI ran it (anora.ai)."""
        from anora.analysis.log import run_and_log
        from anora.stats.run import valid_spec
        cache = self._cache()
        ctx, _ = cache.get()
        spec = statement if isinstance(statement, dict) else self._spec(
            ctx, statement, outcome, x, signs, controls, unit, model, se, fe, exposure, weights, k, perms, mperms, seed)
        self._blind_spec(spec)              # first, as the server's Blind middleware refuses before the route
        msg = valid_spec(ctx, spec)
        # The page also requires the statement; valid_spec does not, so it is checked here as the page does.
        if msg is None and not (isinstance(spec.get("statement"), str) and spec["statement"].strip()):
            msg = "Write the conjecture in words first: it is saved with the test."
        if msg is not None:
            raise Refused(msg)
        e = run_and_log(self.folder, ctx, spec, via=via)
        if "refused" in e:                # run_and_log validates again; nothing was logged then
            raise Refused(e["refused"])
        return e

    @staticmethod
    def _spec(ctx, statement, outcome, x, signs, controls, unit, model, se, fe, exposure, weights, k, perms, mperms,
              seed) -> dict:
        """The page's blankSpec filled in, then its specOf (web/src/Conjecture.tsx), keys in its order."""
        def term(v):
            """A key or (key, transform) as the page's {"key", "tf"} term."""
            key, tf = (v, "none") if isinstance(v, str) else v
            return {"key": key, "tf": tf}

        xs = [x] if isinstance(x, (str, tuple)) else list(x or [])    # a tuple is one (key, transform)
        sg = list(signs or [])                  # "+-" splits into one sign per character
        if len(sg) != len(xs):
            raise Refused(f"{len(xs)} explanatory variables but {len(sg)} expected signs (+, - or 0 each)")
        unit = unit or next((u for u in ctx.units if u != "hex"), ctx.units[0])
        cl = se.startswith("cl_") if se else False      # Poisson keeps a "cl_<level>" se, else robust
        # As specOf: exposure only for Poisson, and hexagons always on H3 neighbours.
        return {
            "statement": str(statement or "").strip(), "unit": unit, "y": None if outcome is None else term(outcome),
            "x": [{**term(v), "sign": s} for v, s in zip(xs, sg)], "c": [term(v) for v in controls], "model": model,
            "se": (se or "hc1") if model == "ols" else se if cl else "robust", "fe": fe,
            "exposure": (exposure or None) if model == "poisson" else None,
            "weights": "h3" if unit == "hex" else "knn" if weights == "knn" else "contig",
            "k": k, "perms": perms, "mperms": mperms, "seed": seed, "places": None, "composite": None,
        }

    def log(self) -> list[dict]:
        """analyses/log.jsonl, oldest first."""
        from anora.analysis.log import read_log
        return read_log(self.folder)

    def bh(self) -> dict:
        """Benjamini-Hochberg across every explanatory-variable hypothesis in the log: {m, runs, hidden,
        adjusted: {hypothesis: adjusted p}}."""
        from anora.analysis.log import log_bh
        return log_bh(self.folder)

    def adjust(self, method: str = "holm") -> dict:
        """Holm, Bonferroni ("bonferroni") or Benjamini-Yekutieli ("by") over the Benjamini-Hochberg family:
        {method, name, m, adjusted: {test id: [p per term]}} (GET /api/analyses/adjust)."""
        from anora.analysis.log import log_adjust
        try:
            return log_adjust(self.folder, method)
        except ValueError as err:
            raise Refused(str(err)) from None

    def hide(self, id_: int | str, hidden: bool = True) -> dict:
        """Hide a test (or show it again) by appending an event; it stays in the log and in the BH family."""
        from anora.analysis.log import parse_id, set_hidden
        return set_hidden(self.folder, parse_id(id_), hidden)

    def explore(self, x, y=None, *, unit: str | None = None, controls=()) -> dict:
        """One variable's distribution at a unit, or two against each other (anora.analysis.explore): n, missing,
        mean, sd, quartiles, histogram bins; with y, every unit's pair, Pearson's r and Spearman's rho. No p-value.
        Each variable is a key or (key, transform); controls (the same) adjust only the binned scatter. Refused for an
        outcome the plan blinds, as the app refuses it."""
        from anora.analysis import explore as ex
        from anora.analysis import prereg as pr
        ctx, _ = self._cache().get()
        (kx, tx), (ky, ty) = [((v, "none") if isinstance(v, str) or v is None else tuple(v)) for v in (x, y)]
        cs = [(v, "none") if isinstance(v, str) else tuple(v) for v in controls]
        # A sealed plan blinds its outcomes; a composite could hide one, so any blinding refuses it too.
        blind = set(pr.state(self.folder)["blinded"])
        asked = {kx, ky} | {k for k, _ in cs}
        hit = sorted(asked & blind) or (["a composite"] if blind and "composite" in asked else [])
        if hit:
            raise Refused(f"{', '.join(hit)} is blinded by the plan until it is sealed")
        unit = unit or next((u for u in ctx.units if u != "hex"), ctx.units[0])
        try:
            return ex.explore(ctx, unit, kx, tx, ky, ty, cs)
        except ex.ExploreError as e:
            raise Refused(str(e)) from None

    def correlations(self, keys, *, unit: str | None = None, method: str = "pearson") -> dict:
        """Pearson's r (or Spearman's rho, method="spearman") of every pair of the variables keys at a unit, with
        each pair's count; no p-value. Refused when the plan blinds one of them (or for a composite while anything
        is blinded)."""
        return self._open_keys("correlations", keys, unit, method)

    def segregation(self, a: str, b: str, *, group: str | None = None, unit: str | None = None) -> dict:
        """How unevenly two counts a and b (two separate groups' populations: each unit's total is a + b, so not a
        group and a population that holds it) are spread over the units: Duncan's dissimilarity D, isolation and
        exposure, Theil's H (anora.analysis.segregation; Stata's seg), and with a grouping each within each group.
        Refused as correlations() is for a blinded count."""
        from anora.analysis.segregation import segregation
        return self._open_keys(lambda ctx, u, ks: segregation(ctx, u, *ks, group), [a, b], unit)

    def neighbours(self, *, weights: str = "contig", k: int = 6, unit: str | None = None) -> dict:
        """How the units' neighbours look before a spatial statistic uses them: links per unit, the islands, the
        connected pieces (anora.analysis.weights; spdep's summary.nb and n.comp.nb). weights: "contig" (shared
        boundary; H3 ring-1 for hexagons), "knn" (the k nearest centroids) or "dist" (centroids within the least
        distance that gives each a neighbour). Reads no variable."""
        from anora.analysis.explore import ExploreError
        from anora.analysis.weights import summary
        ctx, _ = self._cache().get()
        try:
            return summary(ctx, unit or next((u for u in ctx.units if u != "hex"), ctx.units[0]), weights, k)
        except ExploreError as e:
            raise Refused(str(e)) from None

    def oaxaca(self, y, by, x, *, tf: str = "none", unit: str | None = None) -> dict:
        """The gap in y's mean between the units where the 0/1 variable by is 1 and where it is 0, split by
        Oaxaca-Blinder into the part from different levels of the variables x (keys, or (key, tf) pairs) and the part
        from different coefficients, twofold (pooled, with by) and threefold (anora.analysis.decompose; Stata's oaxaca with
        swap).
        Refused as correlations() is for a blinded variable."""
        from anora.analysis.decompose import oaxaca
        terms = [{"key": t, "tf": "none"} if isinstance(t, str) else {"key": t[0], "tf": t[1]} for t in x]
        return self._open_keys(lambda ctx, u, ks: oaxaca(ctx, u, y, tf, by, terms), [y, by, *(t["key"] for t in terms)], unit)

    def clusters(self, keys, k: int | None = None, *, method: str = "ward", min_size: int = 1,
                 unit: str | None = None) -> dict:
        """Which units are alike on the variables keys: Ward's clusters on them standardized, k of them (None: the
        highest Calinski-Harabasz pseudo-F of 2 to 8), with each cluster's means and every unit's cluster
        (anora.analysis.cluster; Stata's cluster wardslinkage, cluster generate and cluster stop). method="skater":
        regions contiguous on the map instead (R spdep's skater), none smaller than min_size units; "medoids":
        k-medoids around typical units (R cluster's pam); "kmeans": Ward's clusters moved to the nearest mean
        (Stata's cluster kmeans, start(group())). Each k's silhouette width beside its pseudo-F. Refused as
        correlations() is."""
        from anora.analysis.cluster import clusters
        return self._open_keys(lambda ctx, u, ks: clusters(ctx, u, ks, k, method, min_size), keys, unit)

    def scale(self, keys, *, unit: str | None = None) -> dict:
        """How well the variables keys hang together as one index (a composite's parts, say): Cronbach's alpha with
        each item's correlation with the rest and the alpha without it, and the principal components of their
        correlations (anora.analysis.scale; Stata's alpha, asis item and pca). Refused as correlations() is."""
        from anora.analysis.scale import scale
        return self._open_keys(scale, keys, unit)

    def by_group(self, x, group: str, *, unit: str | None = None) -> dict:
        """x (a key or (key, transform)) summarised within each group (a province or district level): n, mean, sd,
        quartiles (anora.analysis.bygroup). Refused for a blinded variable or a composite while anything is."""
        from anora.analysis import bygroup as bg
        from anora.analysis import explore as ex
        from anora.analysis import prereg as pr
        ctx, _ = self._cache().get()
        kx, tx = (x, "none") if isinstance(x, str) else tuple(x)
        blind = set(pr.state(self.folder)["blinded"])
        if kx in blind or (blind and kx == "composite"):
            raise Refused(f"{'a composite' if kx == 'composite' else kx} is blinded by the plan until it is sealed")
        unit = unit or next((u for u in ctx.units if u != "hex"), ctx.units[0])
        try:
            return bg.by_group(ctx, unit, kx, tx, group)
        except ex.ExploreError as e:
            raise Refused(str(e)) from None

    def inequality(self, x, *, weight: str | None = None, group: str | None = None, unit: str | None = None) -> dict:
        """How unequal x (a key or (key, transform)) is across the units: Gini, Theil T and L, CV, each unit weighted
        by weight (say population) when given, both Theil indices split within and between group's groups
        (anora.analysis.inequality; Stata's ineqdeco). Refused for a blinded variable or a composite while anything is."""
        from anora.analysis import explore as ex
        from anora.analysis import prereg as pr
        from anora.analysis.inequality import inequality
        ctx, _ = self._cache().get()
        kx, tx = (x, "none") if isinstance(x, str) else tuple(x)
        blind = set(pr.state(self.folder)["blinded"])
        for k in (kx, weight):
            if k in blind or (blind and k == "composite"):
                raise Refused(f"{'a composite' if k == 'composite' else k} is blinded by the plan until it is sealed")
        unit = unit or next((u for u in ctx.units if u != "hex"), ctx.units[0])
        try:
            return inequality(ctx, unit, kx, tx, weight, group)
        except ex.ExploreError as e:
            raise Refused(str(e)) from None

    def rates(self, x, per, *, weights: str = "contig", k: int = 6, unit: str | None = None) -> dict:
        """The count x's rate per the population column per at each unit: raw, Empirical Bayes towards the overall rate
        and towards the unit's neighbourhood, the spatial rate and the excess risk (anora.analysis.rates; R spdep's
        EBest, EBlocal with geoda = TRUE, probmap; GeoDa's Rates maps). Refused for a blinded variable."""
        from anora.analysis.rates import rates
        return self._open_keys(lambda ctx, u, ks: rates(ctx, u, x, per, weights, k), [x, per], unit)

    def describe(self, keys, *, unit: str | None = None) -> dict:
        """Each of the variables keys at a unit: n, missing, mean, sd, min, quartiles, max (Stata's summarize), and how
        their gaps fall together: complete and the commonest patterns (misstable patterns).
        Refused as correlations() is for a blinded variable."""
        return self._open_keys("describe", keys, unit)

    def rows(self, *, unit: str | None = None, dataset: str | None = None, sort: str | None = None, desc: bool = False,
             q: str = "", offset: int = 0, limit: int = 100) -> dict:
        """A page of the table at a unit, as the Data sheet's Browse shows it (anora.analysis.browse; GET
        /api/explore/rows): every variable there (or one dataset's), sorted by a column, "name" or "id" (missing
        last), filtered by part of a name or id, at most browse.PAGE_MAX rows. A blinded variable's values come back
        None, and sorting by it is Refused."""
        from anora.analysis import browse
        from anora.analysis import explore as ex
        from anora.analysis import prereg as pr
        from anora.ingest.remove import retired
        ctx, codebook = self._cache().get()
        try:
            return browse.rows(ctx, unit or next((u for u in ctx.units if u != "hex"), ctx.units[0]), dataset=dataset,
                               blinded=frozenset(pr.state(self.folder)["blinded"]), codebook=codebook, sort=sort,
                               desc=desc, q=q, offset=offset, limit=limit, retired=frozenset(retired(self.folder)))
        except ex.ExploreError as e:
            raise Refused(str(e)) from None

    def power(self, x, controls=(), *, unit: str | None = None, fe: str | None = None, alpha: float = 0.05,
              power: float = 0.8) -> dict:
        """The minimum detectable effect of each explanatory variable of a planned OLS test (anora.analysis.power),
        from x and controls alone (each a key or (key, transform)); no outcome is read. Refused for a blinded
        regressor."""
        from anora.analysis import explore as ex
        from anora.analysis import prereg as pr
        from anora.analysis.power import mde
        ctx, _ = self._cache().get()
        as_terms = lambda vs: [{"key": v, "tf": "none"} if isinstance(v, str) else {"key": v[0], "tf": v[1]} for v in vs]
        xs, cs = as_terms([x] if isinstance(x, (str, tuple)) else x), as_terms(controls)
        blinded = set(pr.state(self.folder)["blinded"])
        keys = {t["key"] for t in xs + cs}
        hit = sorted(keys & blinded) or (["a composite"] if blinded and "composite" in keys else [])
        if hit:
            raise Refused(f"{', '.join(hit)} is blinded by the plan until it is sealed")
        unit = unit or next((u for u in ctx.units if u != "hex"), ctx.units[0])
        try:
            return mde(ctx, unit, xs, cs, fe, alpha, power)
        except ex.ExploreError as e:
            raise Refused(str(e)) from None

    def _open_keys(self, what: str, keys, unit: str | None, *args) -> dict:
        """explore.<what> (or what itself, a function) (ctx, unit, keys, *args) unless the plan blinds a key; its
        errors as Refused."""
        from anora.analysis import explore as ex
        from anora.analysis import prereg as pr
        ctx, _ = self._cache().get()
        blinded = set(pr.state(self.folder)["blinded"])
        hit = sorted(set(keys) & blinded) or (["a composite"] if blinded and "composite" in keys else [])
        if hit:
            raise Refused(f"{', '.join(hit)} is blinded by the plan until it is sealed")
        unit = unit or next((u for u in ctx.units if u != "hex"), ctx.units[0])
        try:
            return (what if callable(what) else getattr(ex, what))(ctx, unit, list(keys), *args)
        except ex.ExploreError as e:
            raise Refused(str(e)) from None

    def correlogram(self, x, *, unit: str | None = None, perms: int = 999, seed: int = 1) -> dict:
        """Moran's I of one variable by distance band up to each Conley cutoff (anora.analysis.explore.correlogram).
        x is a key or (key, transform). Descriptive. Refused for a variable the plan blinds."""
        from anora.analysis import explore as ex
        from anora.analysis import prereg as pr
        ctx, _ = self._cache().get()
        kx, tx = (x, "none") if isinstance(x, str) else tuple(x)
        blind = set(pr.state(self.folder)["blinded"])
        if kx in blind or (blind and kx == "composite"):
            raise Refused(f"{'a composite' if kx == 'composite' else kx} is blinded by the plan until it is sealed")
        unit = unit or next((u for u in ctx.units if u != "hex"), ctx.units[0])
        try:
            return ex.correlogram(ctx, unit, kx, tx, perms, seed)
        except ex.ExploreError as e:
            raise Refused(str(e)) from None

    def lisa(self, x, y=None, *, unit: str | None = None, **kw) -> dict:
        """Local Moran's I clusters of one variable (anora.analysis.explore.lisa): per unit its quadrant (HH, LL,
        HL, LH), pseudo p and adjusted p. x (and y) a key or (key, transform); with y the bivariate local Moran's I,
        x at a unit against y among its neighbours. kw: stat, weights, k, perms, seed, alpha, adjust, per (a
        population column: x's Empirical Bayes standardised rate per it, x a count). Descriptive,
        not a test. Refused for an outcome the plan blinds."""
        from anora.analysis import explore as ex
        from anora.analysis import prereg as pr
        ctx, _ = self._cache().get()
        kx, tx = (x, "none") if isinstance(x, str) else tuple(x)
        ky, ty = (None, "none") if y is None else (y, "none") if isinstance(y, str) else tuple(y)
        blind = set(pr.state(self.folder)["blinded"])
        for k in (kx, ky, kw.get("per")):
            if k in blind or (blind and k == "composite"):
                raise Refused(f"{'a composite' if k == 'composite' else k} is blinded by the plan until it is sealed")
        unit = unit or next((u for u in ctx.units if u != "hex"), ctx.units[0])
        try:
            return ex.lisa(ctx, unit, kx, tx, y=ky, tf_y=ty, **kw)
        except ex.ExploreError as e:
            raise Refused(str(e)) from None

    def _blind(self, keys) -> None:
        """Refused when the plan blinds one of keys, or one is "composite" (built from parts not named here) while
        anything is blinded: the one check Project.layer, test, code and run_local share (anora.analysis.prereg)."""
        from anora.analysis import prereg as pr
        blinded = set(pr.state(self.folder)["blinded"])
        hit = sorted(set(keys) & blinded) or (["a composite"] if blinded and "composite" in keys else [])
        if hit:
            raise Refused(f"{', '.join(hit)} is blinded by the plan until it is sealed")

    def _blind_spec(self, spec: dict) -> None:
        """_blind of every variable a specification reads; its composite's parts are listed in it, so a composite
        is refused only when one of them is blinded."""
        from anora.server.plan_routes import spec_keys
        self._blind(spec_keys(spec))

    def _entry(self, id_: int | str) -> dict:
        """The logged entry with that id, its events folded in; KeyError when there is none."""
        from anora.analysis.log import parse_id
        key = parse_id(id_)            # "12" is the v1 id 12; "rauf-3" an author's
        e = None if key is None else next((x for x in self.log() if x.get("id") == key), None)
        if e is None:
            raise KeyError(f"no test #{id_} in the log")
        return e

    def _current(self, id_: int | str):
        """The entry and a fresh Context, refused as the per-test endpoints refuse (409)."""
        from anora.analysis import jobs as jb
        e = self._entry(id_)
        ctx, _ = self._cache().get()
        if e.get("error"):
            raise Refused(f"test #{id_} did not run ({e['error']}), so it has no code")
        # A refit on changed data would not be the logged test; dataId hashes the layers it ran on.
        if jb.current_data_id(self.folder, ctx, e["spec"]) != e.get("dataId"):
            raise Refused(f"the data changed since test #{id_} was run; run it again first")
        return e, ctx

    def _open(self, id_: int | str):
        """_current, also refused while the plan blinds a variable of the test (as the server's per-test
        units, every-unit, curve, lm, diagnostics and predictions are)."""
        from anora.analysis import prereg as pr
        from anora.server.plan_routes import _keys
        e, ctx = self._current(id_)
        # _keys is the server's blinding guard's own reader, so both refuse the same tests.
        hit = sorted(_keys(e["spec"]) & set(pr.state(self.folder)["blinded"]))
        if hit:
            raise Refused(f"{', '.join(hit)} is blinded by the plan until it is sealed")
        return e, ctx

    def _check(self, id_: int | str, name: str, *args):
        """Run the on-demand check more.<name>(ctx, e, *args) on test id_, its ValueError a Refused (the shared
        body of the per-test methods below)."""
        # A new on-demand check also goes in anora/analysis/more.py, anora/server/analysis_more.py,
        # anora/server/plan_routes.py (its blinding list), web/src/api.ts, ResultExtras.tsx, docs/API.md.
        from anora.analysis import more
        e, ctx = self._open(id_)
        try:
            return getattr(more, name)(ctx, e, *args)
        except ValueError as err:
            raise Refused(str(err)) from None

    def lm(self, id_: int | str) -> dict:
        """The LM tests for a spatial lag or error process after an OLS test (GET /api/analyses/{id}/lm)."""
        from anora.analysis import more
        try:                                # reversed: _open gives (e, ctx), the *_of take (ctx, e)
            return more.lm_of(*reversed(self._open(id_)))
        except ValueError as err:
            raise Refused(str(err)) from None

    def diagnostics(self, id_: int | str) -> dict:
        """VIF, Breusch-Pagan (Koenker), Jarque-Bera and RESET of an OLS test (GET /api/analyses/{id}/diagnostics)."""
        from anora.analysis import more
        try:
            return more.diagnostics_of(*reversed(self._open(id_)))
        except ValueError as err:
            raise Refused(str(err)) from None

    def residual_correlogram(self, id_: int | str, perms: int = 999) -> dict:
        """Moran's I of a test's residuals by distance band up to its Conley cutoffs
        (GET /api/analyses/{id}/correlogram)."""
        from anora.analysis import more
        try:
            return more.correlogram_of(*reversed(self._open(id_)), perms)
        except ValueError as err:
            raise Refused(str(err)) from None

    def regimes(self, id_: int | str, group: str, vc: str = "classical") -> dict:
        """An OLS test with every coefficient free across the provinces or districts, and Chow's tests that they do
        not differ (spreg's OLS_Regimes; GET /api/analyses/{id}/regimes)."""
        from anora.analysis import more
        try:
            return more.regimes_of(*reversed(self._open(id_)), group, vc)
        except ValueError as err:
            raise Refused(str(err)) from None

    def mixed(self, id_: int | str, group: str, method: str | None = None, vc: str = "model", x: int | None = None) -> dict:
        """A test with a random intercept by province or district. OLS (Stata's mixed, method "reml" or "ml"): the
        share of the unexplained variance between groups (ICC) and its LR test, the within-group b with Hausman's and
        Mundlak's tests; vc="robust" clusters b's errors by group, ML only; x: that explanatory variable's slope random
        too, with each group's slope. Poisson (Stata's mepoisson, method "aghq", 30 quadrature points, or "laplace";
        or negative binomial, "nb", as menbreg, with alpha): sd_u on the log scale and the LR test against the model
        without it. An OLS test of a 0/1 outcome with method "logit": Stata's melogit, sd_u on the log-odds scale, the
        latent ICC (GET /api/analyses/{id}/mixed)."""
        from anora.analysis import more
        try:
            return more.mixed_of(*reversed(self._open(id_)), group, method, vc, x)
        except ValueError as err:
            raise Refused(str(err)) from None

    def dominance(self, id_: int | str) -> dict:
        """Each variable's Shapley share of an OLS test's R² (relaimpo's lmg; GET /api/analyses/{id}/dominance)."""
        from anora.analysis import more
        try:
            return more.dominance_of(*reversed(self._open(id_)))
        except ValueError as err:
            raise Refused(str(err)) from None

    def dispersion(self, id_: int | str) -> dict:
        """Pearson, deviance and Cameron-Trivedi overdispersion checks of a Poisson test
        (GET /api/analyses/{id}/dispersion)."""
        from anora.analysis import more
        try:
            return more.dispersion_of(*reversed(self._open(id_)))
        except ValueError as err:
            raise Refused(str(err)) from None

    def boxcox(self, id_: int | str) -> dict:
        """Which power of an OLS test's outcome (as recorded) fits best: Box-Cox's theta with its interval and LR tests
        of -1, 0 (log) and 1 (as Stata's boxcox, model(lhsonly)) (GET /api/analyses/{id}/boxcox)."""
        from anora.analysis import more
        try:
            return more.boxcox_of(*reversed(self._open(id_)))
        except ValueError as err:
            raise Refused(str(err)) from None

    def sensitivity(self, id_: int | str) -> dict:
        """How strong an omitted variable would have to be to move an OLS test's coefficients (Cinelli and Hazlett
        2020, as sensemakr): partial R², robustness values, bounds benchmarked on each control
        (GET /api/analyses/{id}/sensitivity)."""
        from anora.analysis import more
        try:
            return more.sensitivity_of(*reversed(self._open(id_)))
        except ValueError as err:
            raise Refused(str(err)) from None

    def avplot(self, id_: int | str, x: int = 0) -> dict:
        """The added-variable plot's points of an OLS test's explanatory variable x; the slope is its coefficient
        (GET /api/analyses/{id}/avplot)."""
        return self._check(id_, "avplot_of", x)

    def predictive(self, id_: int | str, group: str | None = None) -> dict:
        """An OLS test's fit out of sample with and without its explanatory variables: in the sample, leaving each
        unit out (PRESS), and with group, leaving each province or district out (spatial block cross-validation)
        (GET /api/analyses/{id}/predictive)."""
        return self._check(id_, "predictive_of", group)

    def dfbeta(self, id_: int | str, x: int = 0) -> dict:
        """DFBETAS of an OLS test's explanatory variable x: the units that move its coefficient most when left out
        (GET /api/analyses/{id}/dfbeta)."""
        from anora.analysis import more
        e, ctx = self._open(id_)                       # blinding first; a bad number is then refused, not raised
        try:
            return more.dfbeta_of(ctx, e, int(x))
        except ValueError as err:
            raise Refused(str(err)) from None

    def wildboot(self, id_: int | str, x: int = 0, B: int = 9999, seed: int = 1) -> dict:
        """The wild cluster bootstrap p (WCR, Rademacher; exact by enumeration when 2^G <= B) of a clustered OLS
        test's explanatory variable x (GET /api/analyses/{id}/wildboot)."""
        return self._check(id_, "wildboot_of", x, B, seed)

    def permutation(self, id_: int | str, x: int = 0, B: int = 9999, seed: int = 1, within: str | None = None) -> dict:
        """Freedman and Lane's permutation p of an OLS test's explanatory variable x, its t studentised by the
        test's own standard errors (R's permuco; GET /api/analyses/{id}/permutation)."""
        return self._check(id_, "permutation_of", x, B, seed, within)

    def predictions(self, id_: int | str, x: int = 0, points: int = 25) -> dict:
        """The average prediction as explanatory variable x (an index) runs over its range, with a 95% band
        (GET /api/analyses/{id}/predictions; Stata's margins, at())."""
        return self._check(id_, "predictions_of", x, points)

    def gwr(self, id_: int | str) -> dict:
        """An OLS test as a geographically weighted regression (mgwr's; GET /api/analyses/{id}/gwr)."""
        return self._check(id_, "gwr_of")

    def residual_lisa(self, id_: int | str, perms: int = 999) -> dict:
        """Local Moran's I of a test's residuals under its own neighbours (GET /api/analyses/{id}/residual-lisa)."""
        return self._check(id_, "residual_lisa_of", perms)

    def quantile(self, id_: int | str, q: float = 0.5) -> dict:
        """An OLS test refitted as a quantile regression at q (Stata's qreg, R's rq; GET /api/analyses/{id}/quantile)."""
        return self._check(id_, "quantile_of", q)

    def compare(self, id_: int | str, other: int | str, x: int = 0, std: float = 0.1) -> dict:
        """The difference of a test's x-th explanatory variable's coefficient from the same variable's in another test
        of the same unit, model and outcome, under both fits' joint covariance (as Stata's suest), and two one-sided
        tests that it lies inside ±bound (GET /api/analyses/{id}/compare?with=)."""
        from anora.analysis import more
        e, ctx = self._open(id_)
        o, _ = self._open(other)            # the other test is refused on the same grounds
        try:
            return more.compare_of(ctx, e, o, int(x), float(std))
        except ValueError as err:
            raise Refused(str(err)) from None

    def spline(self, id_: int | str, x: int = 0, knots: int = 4) -> dict:
        """A test refitted with its x-th explanatory variable as a restricted cubic spline (rms's rcs) with 3 to 5
        knots: Wald tests that the relation is linear and that there is none, and the fitted curve
        (GET /api/analyses/{id}/spline)."""
        from anora.analysis import more
        e, ctx = self._open(id_)                       # blinding first; a bad number is then refused, not raised
        try:
            return more.spline_of(ctx, e, int(x), int(knots))
        except ValueError as err:
            raise Refused(str(err)) from None

    def equivalence(self, id_: int | str, x: int = 0, std: float = 0.1, bound: float | None = None) -> dict:
        """Two one-sided tests (TOST) that a test's x-th explanatory variable's coefficient lies inside (-bound,
        bound), by default std standard deviations of the outcome per standard deviation of x, under the test's own
        covariance (GET /api/analyses/{id}/equivalence)."""
        from anora.analysis import more
        e, ctx = self._open(id_)                       # blinding first; a bad number is then refused, not raised
        try:
            return more.equivalence_of(ctx, e, int(x), float(std), None if bound is None else float(bound))
        except ValueError as err:
            raise Refused(str(err)) from None

    def lincom(self, id_: int | str, w) -> dict:
        """A weighted sum of a test's coefficients (w over its explanatory variables then its controls), its
        standard error under the test's own covariance and a test that it is 0 (Stata's lincom;
        GET /api/analyses/{id}/lincom)."""
        return self._check(id_, "lincom_of", w)

    def logit(self, id_: int | str, link: str = "logit") -> dict:
        """An OLS test of a 0/1 outcome refitted as a logit (Stata's logit and margins, dydx(*)): coefficients, odds
        ratios and average slopes of the probability beside the linear probability model's (GET /api/analyses/{id}/logit); a share from 0 to 1 as a fractional logit (fracreg logit); link="probit" a probit (probit), "cloglog" a complementary log-log model (cloglog, for a rare 1); "ologit" or "oprobit" an outcome with 3 to 10 ordered values as an ordered logit or probit (ologit, oprobit: cutpoints, and the average slope of the chance of each value); "firth" Firth's penalized logit (R's logistf), finite under separation, with penalized likelihood-ratio p's and profile intervals; "mlogit" an outcome with 3 to 10 unordered values as a multinomial logit (Stata's mlogit: per value but the base, coefficients and relative-risk ratios; a joint test per term; the average slope of each value's chance); "clogit" a 0/1 outcome of a test with fixed effects as a conditional logit (Stata's clogit, xtlogit, fe: the groups' intercepts conditioned out, no incidental-parameter bias); "beta" shares strictly between 0 and 1 as a beta regression (Stata's betareg: the mean share's odds ratios and average slopes, and the precision phi)."""
        return self._check(id_, "logit_of", link)

    def lag(self, id_: int | str, method: str = "gm") -> dict:
        """An OLS test refitted as spatial lag and error models under its own neighbours (method "gm": spreg's GM_Lag
        and GM_Error; "ml": ML_Lag and ML_Error, GeoDa's) and as SLX: rho, lambda, the coefficients beside OLS's and
        b / (1 - rho) (GET /api/analyses/{id}/lag)."""
        return self._check(id_, "lag_of", method)

    def lag_code(self, id_: int | str, method: str = "gm") -> str:
        """That spatial refit as a PySAL spreg script carrying its data and neighbours, with Anora's estimates as
        comments (GET /api/analyses/{id}/lag-code)."""
        from anora.codegen.spreg import spreg_code
        e, ctx = self._open(id_)
        try:
            return spreg_code(ctx, e, method)
        except ValueError as err:
            raise Refused(str(err)) from None

    def tobit(self, id_: int | str, limits: str = "lower") -> dict:
        """An OLS test refitted as a Tobit model (Stata's tobit, R's survreg), censored at the outcome's lowest value
        ("lower"), highest ("upper") or both: latent coefficients and average slopes of E[y | x] beside OLS's, sigma,
        the units at each limit (GET /api/analyses/{id}/tobit)."""
        return self._check(id_, "tobit_of", limits)

    def jackknife(self, id_: int | str) -> dict:
        """An OLS test's jackknife standard errors: CV3 over its clusters (MacKinnon, Nielsen and Webb 2023,
        summclust) and CR2 with Bell-McCaffrey df (clubSandwich), else HC3, beside the test's own (GET /api/analyses/{id}/jackknife)."""
        return self._check(id_, "jackknife_of")

    def ppml(self, id_: int | str) -> dict:
        """An OLS test refitted by Poisson pseudo-maximum likelihood on its outcome untransformed (Stata's poisson,
        vce(robust); ppmlhdfe's separated units left out): b, exp(b) and the average slope beside OLS's
        (GET /api/analyses/{id}/ppml)."""
        return self._check(id_, "ppml_of")

    def gamma(self, id_: int | str) -> dict:
        """An OLS test of an outcome above 0 refitted as a gamma GLM with a log link (Stata's glm, family(gamma)
        link(log)): coefficients, exp(b) and the average slope of the expected outcome beside OLS's, and Pearson's
        dispersion (GET /api/analyses/{id}/gamma)."""
        return self._check(id_, "gamma_of")

    def huber(self, id_: int | str) -> dict:
        """An OLS test refitted by Huber's M-estimator (statsmodels' RLM, MASS::rlm): robust coefficients with H1
        standard errors beside OLS's, and the units downweighted (GET /api/analyses/{id}/huber)."""
        return self._check(id_, "huber_of")

    def weighted(self, id_: int | str, by: str) -> dict:
        """An OLS test refitted by weighted least squares, each unit weighted by the variable by (Stata's regress
        [aweight=], R's lm(weights=)), beside the unweighted fit (GET /api/analyses/{id}/weighted?by=)."""
        from anora.analysis import more
        from anora.analysis import prereg as pr
        e, ctx = self._open(id_)
        blinded = set(pr.state(self.folder)["blinded"])     # by is outside the spec; _open missed it
        if blinded and (by in blinded or by == "composite"):
            raise Refused(f"{by} is blinded by the plan until it is sealed")
        try:
            return more.weighted_of(ctx, e, str(by))
        except ValueError as err:
            raise Refused(str(err)) from None

    def hurdle(self, id_: int | str, dist: str = "poisson") -> dict:
        """A Poisson test refitted as a hurdle model (R's pscl::hurdle): a logit of any count and a zero-truncated
        Poisson of the positive counts (dist="negbin": negative binomial, as tnbreg, with alpha), each term's
        coefficients beside Poisson's (GET /api/analyses/{id}/hurdle)."""
        return self._check(id_, "hurdle_of", dist)

    def zip(self, id_: int | str, inflate: str = "cons", dist: str = "poisson") -> dict:
        """A Poisson test refitted as zero-inflated Poisson (Stata's zip) or, dist="negbin", negative binomial (zinb,
        with alpha), the inflation a constant ("cons") or on the test's variables ("vars", inflate(varlist)): the share
        of excess zeros, the coefficients beside Poisson's, zeros observed and predicted (GET /api/analyses/{id}/zip)."""
        return self._check(id_, "zip_of", inflate, dist)

    def negbin(self, id_: int | str) -> dict:
        """A Poisson test refitted as negative binomial (NB2; Stata's nbreg), its own kind of standard errors, with
        alpha and the LR test of alpha = 0 (GET /api/analyses/{id}/negbin)."""
        return self._check(id_, "negbin_of")

    def iv(self, id_: int | str, x: int, z) -> dict:
        """An OLS test by two-stage least squares (Stata's ivregress 2sls, fixest), its explanatory variable x (an
        index) instrumented by z (variable keys, a list or a comma-joined string): 2SLS beside OLS, the first stage's
        F, the endogeneity test, Sargan's when overidentified (GET /api/analyses/{id}/iv)."""
        from anora.analysis import more
        from anora.analysis import prereg as pr
        zs = [k for k in z.split(",") if k] if isinstance(z, str) else [str(k) for k in z]
        e, ctx = self._open(id_)
        blinded = set(pr.state(self.folder)["blinded"])     # the instruments are not in the spec either
        hit = sorted(set(zs) & blinded) or (["a composite"] if blinded and "composite" in zs else [])
        if hit:
            raise Refused(f"{', '.join(hit)} is blinded by the plan until it is sealed")
        try:
            return more.iv_of(ctx, e, int(x), zs)
        except ValueError as err:
            raise Refused(str(err)) from None

    def interaction(self, id_: int | str, x: int, m: int) -> dict:
        """A test refitted with the product of two of its terms (indices over its explanatory variables then its
        controls): the product's coefficient and x's slope at m's 10th to 90th percentiles (Stata's c.x##c.m and
        margins; GET /api/analyses/{id}/interaction)."""
        return self._check(id_, "interaction_of", x, m)

    def joint(self, id_: int | str, pick) -> dict:
        """A joint Wald test that a test's coefficients at pick (indices over its explanatory variables then its
        controls) are all 0, under its own covariance (Stata's test; GET /api/analyses/{id}/joint)."""
        return self._check(id_, "joint_of", pick)

    def flags(self, id_: int | str) -> list[dict]:
        """The warnings on each explanatory variable of a logged test (anora.analysis.flags), as the page
        shows them under the result (in "Read with care"'s order, decision 20)."""
        from anora.analysis.flags import care_order, flags
        ctx, codebook = self._cache().get()
        return care_order(flags(self._entry(id_), ctx, codebook))

    def code(self, id_: int | str, lang: str) -> str:
        """The test's generated code in "stata", "r" or "python" (GET /api/analyses/{id}/code/{lang})."""
        from anora.codegen.python import python_code
        from anora.codegen.r import r_code
        from anora.codegen.stata import stata_code
        from anora.stats.design import ensure_composite
        gen = {"stata": stata_code, "r": r_code, "python": python_code}.get(lang)
        if gen is None:
            raise ValueError(f"no code in {lang!r}; the languages are stata, r and python")
        e, ctx = self._current(id_)
        self._blind_spec(e["spec"])         # the code carries the test's data inline
        if e["spec"].get("composite"):      # the generators read "composite" from ctx; register it first
            ensure_composite(ctx, e["spec"]["composite"], e["spec"]["unit"])
        return gen(ctx, e)

    def run_local(self, id_: int | str, lang: str) -> dict:
        """`anora run ID --lang`: run the generated code in Stata, R or Python on this machine (300 s
        limit), compare it with the test to 1e-6 and save the result as analyses/runs/<id>_<lang>.json."""
        from anora.analysis import jobs as jb
        e, ctx = self._current(id_)
        self._blind_spec(e["spec"])         # the run prints the test's estimates
        return jb.run_local(self.folder, ctx, e, lang)

    def every_unit(self, id_: int | str) -> dict:
        """The test at every unit where it can run, each appended to the log as a re-run of it (counted
        in Benjamini-Hochberg). Returns {of, ids, rows, note}."""
        from anora.analysis import more
        e, ctx = self._open(id_)
        return more.every_unit(self.folder, ctx, e)

    def curve(self, id_: int | str, x: int = 0, show_p: bool = False, **choices: bool) -> dict:
        """The specification curve of the test's explanatory variable x (an index), saved as
        analyses/curves/<id>.json; exploratory, nothing is logged. choices: c, u, tf, fe (True or
        False), defaulting to the page's first ticks. A clustered specification's p is withheld when its G - 1
        is below 10 (more.curve's p rule, decision 2); show_p=True shows it anyway."""
        from anora.analysis import more
        e, ctx = self._open(id_)
        dims = more.default_dims(e)
        for name, v in choices.items():
            if name not in dims or not isinstance(v, bool):
                raise ValueError(f"{name}={v!r}: the choices are {', '.join(dims)}, each True or False")
            dims[name] = v
        # bool is an int to isinstance; True must not pass as x=1.
        if isinstance(x, bool) or not isinstance(x, int) or not 0 <= x < len(e["spec"]["x"]):
            raise ValueError(f"x must be the index of an explanatory variable, 0 to {len(e['spec']['x']) - 1}")
        return more.curve(ctx, e, dims, x, show_p, save_to=self.folder)   # saved withheld, whatever show_p

    # ---- the package -------------------------------------------------------------------------------

    def export(self, out_dir, zip: bool = False) -> Path:
        """`anora export OUT_DIR [--zip]`: the replication package (README, data, code, results) in
        out_dir, new or empty, and out_dir.zip with zip=True. Returns out_dir."""
        _cli(["export", "--project", str(self.folder), str(out_dir), *(["--zip"] if zip else [])])
        return Path(out_dir)


# The p rule (decision 2): each on-demand check above withholds its p-values below 10 residual df of the fit it rests
# on (anora.analysis.more.withhold_p; compare's other test counts too), as the page's checks and the paper's table do;
# show_p=True is the page's "Show anyway". Wrapped here, so each check's own body stays as the page's route calls it.
P_RULE = ["lm", "diagnostics", "residual_correlogram", "regimes", "mixed", "dominance", "dispersion", "boxcox",
          "sensitivity", "avplot", "predictive", "dfbeta", "wildboot", "permutation", "predictions", "gwr",
          "residual_lisa", "quantile", "compare", "spline", "equivalence", "lincom", "logit", "lag", "tobit",
          "jackknife", "ppml", "gamma", "huber", "weighted", "hurdle", "zip", "negbin", "iv", "interaction",
          "joint"]


def _p_rule(f, check: str):
    """Project method f with the p rule of more.<check> applied to its answer, and its show_p escape."""
    import functools

    @functools.wraps(f)
    def run(self, id_, *args, show_p: bool = False, **kw):
        from anora.analysis import more
        out = f(self, id_, *args, **kw)
        if show_p:
            return out
        other = kw.get("other", args[0] if args else None) if check == "compare_of" else None
        fits = [self._entry(id_), *([] if other is None else [self._entry(other)])]
        return more.withhold_p(self._cache().get()[0], out, check, *fits)
    run.__doc__ = f"{f.__doc__} Its p-values are withheld below 10 residual df of the test's fit; show_p=True shows them."
    return run


for _name in P_RULE:
    setattr(Project, _name, _p_rule(getattr(Project, _name), "correlogram_of" if _name == "residual_correlogram"
                                    else f"{_name}_of"))
