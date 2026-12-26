"""Unit names where the boundaries may not travel (decision 16, anora.analysis.unit_names): the ids a result is
produced with, the names put back for the screen, and tests logged before the ruling recognised by their names."""
import pytest
import synthetic_project as sp

from anora.analysis import unit_names
from anora.analysis.context import project_context_for
from anora.stats.run import run_spec


@pytest.fixture(scope="module")
def ctx(tmp_path_factory):
    root = tmp_path_factory.mktemp("names")
    sp.build(root)
    return project_context_for(root)


def test_ids_context_names_units_by_id_and_changes_nothing_else(ctx):
    named = run_spec(ctx, sp.spec(), sp.FINE_KEY, True)
    by_id = run_spec(unit_names.ids_context(ctx), sp.spec(), sp.FINE_KEY, True)
    assert by_id["frag"]["top"]["name"] in ctx.tables[sp.FINE_KEY].ids
    assert by_id["frag"]["drop"]["name"] == "P2" and named["frag"]["drop"]["name"] == "Province 2"
    named.pop("_"), by_id.pop("_")
    back = unit_names.on_screen(ctx, {"unit": sp.FINE_KEY, **by_id})
    assert back["frag"] == named["frag"]                       # the screen sees what an OCHA project logs
    assert {k: v for k, v in by_id.items() if k != "frag"} == {k: v for k, v in named.items() if k != "frag"}
    assert ctx.tables[sp.FINE_KEY].names[0] == "District 00"   # the Context itself is untouched


def test_entries_logged_with_names(ctx):
    named = {"id": "a-1", "unit": sp.FINE_KEY, **run_spec(ctx, sp.spec(), sp.FINE_KEY, True)}
    by_id = {"id": "a-2", "unit": sp.FINE_KEY, **run_spec(unit_names.ids_context(ctx), sp.spec(), sp.FINE_KEY, True)}
    assert unit_names.named(ctx, [named, by_id, {"id": "a-3", "error": "x"}]) == ["a-1"]
    assert unit_names.on_screen(ctx, named) == named           # a name logged before the ruling stays as it is


def test_a_hexagon_row_gets_its_polygon_name_back(ctx):
    near = ctx.units[1]
    tail = f" {ctx.unit1[near]})"
    e = {"unit": "hex", "frag": {"top": {"name": f"hexagon 831f00fffffffff (D00{tail}", "D": 1},
                                 "lev": {"name": f"hexagon 831f00fffffffff (no {ctx.unit1[near]}{tail}"}}}
    f = unit_names.on_screen(ctx, e)["frag"]
    assert f["top"]["name"] == f"hexagon 831f00fffffffff (District 00{tail}"
    assert f["lev"] == e["frag"]["lev"]
