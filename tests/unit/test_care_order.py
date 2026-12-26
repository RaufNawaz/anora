"""The order "Read with care" shows a test's warnings in (anora.analysis.flags.care_order; PLAN_1_0 decision 20,
Rauf, 26 December 2026): few degrees of freedom or few clusters; one unit decides the sign (fragility); residual
spatial autocorrelation; units left out for a missing value; modelled data; then the rest in today's order (warnings
before notes, each in the order flags() gives). Only the order of what flags() returns changes; the log does not."""
from __future__ import annotations

from anora.analysis import flags as fl


def f(key, severity="warning", term="a"):
    return {"key": key, "severity": severity, "term": term, "text": key}


# flags() as it gives them for one term: its own order, which the page used to show warnings first.
TODAY = [f("independent_only"), f("placebo_capped", "note"), f("modelled", "note"), f("dropped", "note"),
         f("coarse_support"), f("few_values"), f("moran"), f("big_move", "note"), f("lopo_sign"), f("conley_not_pd", "note"),
         f("one_unit"), f("leverage", "note"), f("drop"), f("lopo_p"), f("no_p"), f("few_clusters")]


def test_every_category_in_decision_20s_order():
    got = [x["key"] for x in fl.care_order(TODAY)]
    assert got == [
        "no_p", "few_clusters",                           # 1 few df or few clusters
        "lopo_sign", "one_unit", "drop", "lopo_p",        # 2 one unit decides the sign (fragility)
        "moran",                                          # 3 residual spatial autocorrelation
        "dropped",                                        # 4 units left out
        "coarse_support", "modelled",                     # 5 modelled data (support coarser than the unit)
        "independent_only", "few_values",                 # then today's order: warnings,
        "placebo_capped", "big_move", "conley_not_pd", "leverage",   # then notes
    ]


def test_order_is_stable_and_changes_nothing_else():
    two = [f("modelled", "note", "a"), f("few_clusters", term="a"), f("coarse_support", term="b"),
           f("few_clusters", term="b"), f("big_move", "note", "a"), f("independent_only", term="b")]
    got = fl.care_order(two)
    assert [(x["key"], x["term"]) for x in got] == [
        ("few_clusters", "a"), ("few_clusters", "b"), ("coarse_support", "b"), ("modelled", "a"),
        ("independent_only", "b"), ("big_move", "a")]
    assert sorted(map(repr, got)) == sorted(map(repr, two)) and got is not two
    assert two[0]["key"] == "modelled"        # the list given is not reordered in place
    assert fl.care_order([]) == []


def test_few_clusters_comes_first_when_clustered():
    """A clustered test with G - 1 under 10 says so in its first line (decision 2), whatever else is raised."""
    got = fl.care_order([f("one_unit"), f("moran"), f("modelled", "note"), f("few_clusters")])
    assert got[0]["key"] == "few_clusters"


def entry(**kw):
    e = {"spec": {"model": "ols", "se": "robust"}, "unit": "district", "n": 30, "k": 2, "few": False,
         "nMiss": 0, "nBad": 0,
         "terms": [{"role": "const", "key": "const", "b": 1.0},
                   {"role": "x", "key": "a", "b": 0.5, "pR": 0.01, "pH": 0.01, "pK": [0.01]},
                   {"role": "x", "key": "b", "b": 0.5, "pR": 0.01, "pH": 0.01, "pK": [0.01]}]}
    e.update(kw)
    return e


def test_units_left_out_for_a_missing_value_are_a_caveat():
    assert fl.flags(entry()) == []
    got = fl.flags(entry(nMiss=6, nBad=2))
    assert got == [{"key": "dropped", "severity": "note", "term": "a",
                    "text": "6 district missing a value are left out, so the estimate rests on the other 30."}]
    one = fl.flags(entry(nMiss=1))
    assert [x["text"] for x in one] == ["1 district missing a value is left out, so the estimate rests on the other 30."]
    assert fl.flags(entry(nMiss=4, error="x")) == []
