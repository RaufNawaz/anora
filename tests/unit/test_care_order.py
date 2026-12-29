"""The order "Read with care" shows a test's warnings in (anora.analysis.flags.care_order; PLAN_1_0 decision 20,
Rauf, 26 December 2026): few degrees of freedom or few clusters; one unit decides the sign (fragility); residual
spatial autocorrelation; units left out for a missing value; modelled data; then the rest in today's order (warnings
before notes, each in the order flags() gives). Only the order of what flags() returns changes; the log does not."""
from __future__ import annotations

from anora.analysis import flags as fl


def f(key, severity="warning", term="a"):
    return {"key": key, "severity": severity, "term": term, "text": f"{key} on {term}"}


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
    """Every unit the fit left out counts (nMiss, nBad and a Poisson FE fit's separated groups, nZeroFe), as the
    paper's N note counts them, and n is said as the units used, not as the rest of those named."""
    assert fl.flags(entry()) == []
    text = [x["text"] for x in fl.flags(entry(nMiss=6, nBad=2))]
    assert text == ["8 district are left out for a missing or undefined value; the estimate rests on the 30 used."]
    assert [x["key"] for x in fl.flags(entry(nMiss=6, nBad=2))] == ["dropped"]
    assert [x["term"] for x in fl.flags(entry(nMiss=6, nBad=2))] == ["a"]
    one = fl.flags(entry(nMiss=1))
    assert [x["text"] for x in one] == [("1 district is left out for a missing or undefined value; the estimate rests "
                                         "on the 30 used.")]
    bad = fl.flags(entry(nBad=5))        # left out only for an undefined value: still a caveat
    assert [x["text"] for x in bad] == [("5 district are left out for a missing or undefined value; the estimate "
                                         "rests on the 30 used.")]
    both = fl.flags(entry(nMiss=3, nZeroFe=4))
    assert [x["text"] for x in both] == [("7 district are left out, 3 for a missing or undefined value and 4 in a "
                                          "fixed-effect group whose count is zero in every unit; the estimate rests "
                                          "on the 30 used.")]
    sep = fl.flags(entry(nZeroFe=2))
    assert [x["text"] for x in sep] == [("2 district are left out in a fixed-effect group whose count is zero in "
                                         "every unit; the estimate rests on the 30 used.")]
    assert fl.flags(entry(nMiss=4, error="x")) == []


def test_a_caveat_of_the_whole_fit_shows_once():
    """few_clusters, no_p and moran are of the whole fit, so flags() repeats them on each variable; the page shows
    the first three, so care_order folds those repeats into the first, and the three hold three different caveats."""
    three = [{"role": "x", "key": k, "b": 0.5, "pR": 0.2, "pH": 0.2, "pK": [0.2]} for k in "abc"]
    e = entry(spec={"model": "ols", "se": "cl_province"}, G=4, terms=[{"role": "const", "key": "const"}] + three,
              moran={"I": 0.4, "EI": -0.03, "p": 0.001}, nMiss=2)
    raw = fl.flags(e)
    assert [x["key"] for x in raw].count("few_clusters") == 3 and [x["key"] for x in raw].count("moran") == 3
    got = fl.care_order(raw)
    assert [(x["key"], x["term"]) for x in got] == [("few_clusters", "a"), ("moran", "a"), ("dropped", "a")]
    few = fl.care_order(fl.flags(entry(few=True, k=25)))
    assert [(x["key"], x["term"]) for x in few] == [("no_p", "a")]
    # A caveat of one variable is not folded, though its words are the same on each.
    ind = [f("independent_only", term="a"), f("independent_only", term="b")]
    assert fl.care_order(ind) == ind
