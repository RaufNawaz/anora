"""The sample: `anora demo FOLDER` (docs/PLAN_1_0.md A4; docs/VISION_1_0.md, Move 2).

`build(folder)` writes a project in a new or empty folder, with no network:

1. the made-up country (anora.sample.country): its boundary files and datasets under made_up/, a project
   created from them through the local provider (redistributable, CC0 1.0) and its frame built and checked;
2. the datasets imported as `anora data add` imports them: districts.xlsx (48 exact keys), district_survey.csv
   (two inexact keys left undecided for a person, so its layer is not written) and clinics.csv (points);
   every match and every line written is by "sample" (anora.author.fixed), never a person;
3. the study (A4b: a sealed plan, six tests, a table, a package) is not written yet: it waits for Rauf's
   decision 21. It goes in anora.sample.study (new), called at the end of build() inside the same
   fixed("sample") block, so its log lines carry `by: "sample"` and its ids read "sample-<n>".
"""
from __future__ import annotations

from pathlib import Path

from anora import project as proj
from anora.sample import country as cty

TABLE_KEY, CSV_KEY, POINTS_KEY = "districts", "district_survey", "clinics"
AUTHOR = "sample"
PUBLISHER = f"anora demo ({cty.MADE_UP})"
VERSION = f"seed {cty.SEED}"


def project(folder) -> proj.Project:
    """The sample's anora.project.Project."""
    return proj.load(Path(folder))


def build(folder, say=print) -> proj.Project:
    """Write the sample into `folder` (new, or an empty folder); see the module docstring. Raises ProjectError
    when the folder holds anything, before writing a thing. A build that fails removes what it wrote, so the
    folder is as it was and the next try is not refused."""
    folder = Path(folder).expanduser().resolve()      # "~/x" unexpanded (quoted; PowerShell 5.1) is the home's x
    if folder.exists() and (not folder.is_dir() or any(folder.iterdir())):
        raise proj.ProjectError(f"{folder} is not empty; `anora demo` writes the sample into a new or empty "
                                f"folder, so nothing of yours is changed")
    from anora.author import fixed
    existed = folder.exists()
    try:
        with fixed(AUTHOR):
            p = _country(folder, say)
            _datasets(p, say)
            # A4b: the study is written here (anora.sample.study), after decision 21.
    except BaseException:
        _remove_written(folder, existed)
        raise
    return p


def _remove_written(folder: Path, existed: bool) -> None:
    """After a failed build: the folder removed if build() made it, else emptied (it was empty)."""
    import shutil
    if not existed:
        shutil.rmtree(folder, ignore_errors=True)
        return
    for child in folder.iterdir():
        if child.is_dir() and not child.is_symlink():
            shutil.rmtree(child, ignore_errors=True)
        else:
            child.unlink(missing_ok=True)


def _country(folder: Path, say) -> proj.Project:
    """The files under made_up/, the project made from them through the local provider, the frame built."""
    from anora import cli
    from anora.frame.providers.local import LocalLevel, LocalProvider
    say(f"Writing the made-up country and its datasets into {folder / 'made_up'} (seed {cty.SEED}) ...")
    files = cty.write_files(folder / "made_up")
    levels = [LocalLevel(path=files["provinces"], id_column="province_id", name_column="province", name="province"),
              LocalLevel(path=files["districts"], id_column="district_id", name_column="district",
                         parent_column="province_id", name="district")]
    meta = {"add_country_level": True, "country_name": cty.COUNTRY_NAME, "licence": cty.LICENCE,
            "publisher": PUBLISHER}
    provider = LocalProvider(levels, version=VERSION, redistributable=True, **meta)
    bs = proj.fetch_boundaries("local", cty.ISO3, folder / "build" / "sources", provider=provider)
    p = proj.create(folder, bs, h3_res=cty.H3_RES, local=proj.local_levels_to_toml(levels, **meta),
                    study_area_note=f"The whole country, {cty.MADE_UP}.")
    if cli.build_project(p) != cli.EXIT_OK:
        raise proj.ProjectError(f"the sample's frame failed a check (see {p.checks_path}); please report this")
    return p


def _datasets(p: proj.Project, say) -> None:
    """The three imports, as `anora data add` makes them, each column labelled from country.CODEBOOK."""
    from anora import graph
    from anora.api import Project
    from anora.ingest import recipe as rc
    files = p.folder / "made_up" / "data"
    ap = Project(p.folder)

    def cols(*names):
        return [cty.codebook(n) for n in names]
    res = ap.add_table(files / "districts.xlsx", level=2, key="district", parent_col="province",
                       columns=cols("welfare", "clinics_per_10k", "population"), name=TABLE_KEY, sheet="districts")
    say(f"  {TABLE_KEY}: {sum(r['how'].startswith('exact') for r in res.rows)} of {len(res.rows)} keys exact")
    res = ap.add_table(files / "district_survey.csv", level=2, key="district", parent_col="province",
                       columns=cols("literacy_pct", "rainfall_mm"), name=CSV_KEY)
    say(f"  {CSV_KEY}: {len(res.unresolved)} keys to decide (left for you, as every inexact key is)")
    res = ap.add_points(files / "clinics.csv", lat="lat", lon="lon", name=POINTS_KEY)
    r = rc.read_recipe(p, POINTS_KEY)                       # the count column's label and caveat
    r.columns = [rc.codebook_entry(c["name"], {**c, **cty.codebook(c["name"])}) for c in r.columns]
    rc.write_recipe(p, r)
    graph.note_built(p, f"dataset:{POINTS_KEY}")
    say(f"  {POINTS_KEY}: {res.recipe.rows} points")
    # The import records a dataset as supplied by the user, with no publisher or licence; these were generated.
    rows = proj.read_sources(p)
    for s in rows:
        if s.key.startswith(proj.DATASET_SOURCE_PREFIX):
            s.publisher, s.licence = PUBLISHER, cty.LICENCE
            s.note = f"{s.note.rsplit(', supplied by the user', 1)[0]}, generated by anora demo ({cty.MADE_UP})"
    proj.write_sources(p, rows)
