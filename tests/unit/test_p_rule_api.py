"""The p rule for checks (decision 2; anora.analysis.more.withhold_p) beyond the page: anora.api's on-demand checks,
`anora check` and the specification curve withhold a p below 10 residual df of the fit it rests on, as GET
/api/analyses/{id}/<check> does, each with the same "shown anyway" escape (show_p=True, --show-p, "show_p": true).
A test clustered on the 3 provinces of tests/synthetic_project.py has G - 1 = 2: its checks' p are withheld, its
headline p shown (n - k = 34)."""
from __future__ import annotations

import csv as csv_mod
import io
import json
import re
import shutil

import pytest
import synthetic_project as sp
from fastapi.testclient import TestClient
from test_server_analysis import BASE, W, make, run, wait

import anora
from anora import cli
from anora.analysis import more
from anora.analysis.log import read_log
from anora.server.app import create_app as make_app


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    return make(tmp_path_factory.mktemp("prule"))


@pytest.fixture(scope="module")
def logged(built, tmp_path_factory):
    """A copy of the project with two tests: plain (34 residual df) and clustered on the provinces (G - 1 = 2)."""
    root = tmp_path_factory.mktemp("prule_p") / "p"
    shutil.copytree(built, root)
    with TestClient(create_app(root), base_url=BASE) as c:
        plain = run(c)
        few = run(c, se=f"cl_{sp.TOP_KEY}")
    return root, plain, few


def create_app(root):
    return make_app(root, web_dist=root.parent)


def test_the_api_withholds_a_checks_p_as_the_page_does(logged, monkeypatch):
    root, plain, few = logged
    p = anora.open(root)
    lines = len(read_log(root))
    assert "p_rule" not in p.diagnostics(plain) and p.diagnostics(plain)["bp"]["p"] is not None
    d = p.diagnostics(few)
    assert d["p_rule"]["withheld"] and d["p_rule"]["df"] == 2 and d["bp"]["p"] is None and d["jb"]["p"] is None
    assert "shown, flagged" in d["p_rule"]["text"] and d["bp"]["stat"] is not None
    shown = p.diagnostics(few, show_p=True)                          # "Show anyway": the values as computed
    assert "p_rule" not in shown and shown["bp"]["p"] is not None
    assert {tuple(k): v for k, v in d["p_rule"]["values"]}[("bp", "p")] == pytest.approx(shown["bp"]["p"])
    with TestClient(create_app(root), base_url=BASE) as c:             # the same answer as the page's route
        page = c.get(f"/api/analyses/{few}/diagnostics").json()
    assert page["p_rule"] == json.loads(json.dumps(d["p_rule"])) and page["bp"]["p"] is None
    # A check through _check and one with its own body; a rank among sign patterns is shown, with why.
    assert p.joint(few, pick=[0, 1])["p_rule"]["withheld"] and p.joint(few, [0, 1], show_p=True).get("p_rule") is None
    wb = p.wildboot(few, B=99)
    assert wb["p"] is not None and wb["p_rule"]["withheld"] is False and "rank" in wb["p_rule"]["text"]
    # compare: the other test counts too, wherever it is named (these two have the same b, so a stand-in p).
    monkeypatch.setattr(more, "compare_of", lambda *a: {"p": 0.5, "p_tost": 0.01})
    assert p.compare(plain, few)["p_rule"]["df"] == 2 and p.compare(plain, other=few)["p_rule"]["df"] == 2
    assert p.compare(few, plain)["p"] is None and p.compare(plain, few, show_p=True) == {"p": 0.5, "p_tost": 0.01}
    assert "show_p" in (p.diagnostics.__doc__ or "")
    assert len(read_log(root)) == lines                              # nothing logged


def test_anora_check_withholds_and_show_p_shows(logged, capsys):
    root, _, few = logged
    capsys.readouterr()
    assert cli.main(["check", str(few), "diagnostics", "--compact", "--project", str(root)]) == 0
    d = json.loads(capsys.readouterr().out)
    assert d["p_rule"]["withheld"] and d["bp"]["p"] is None
    assert cli.main(["check", str(few), "diagnostics", "--compact", "--show-p", "--project", str(root)]) == 0
    d = json.loads(capsys.readouterr().out)
    assert "p_rule" not in d and d["bp"]["p"] is not None
    assert cli.main(["check", str(few), "flags", "--show-p", "--project", str(root)]) == 2    # flags hold no p


def test_the_curve_withholds_a_clustered_specifications_p_below_10_clusters(logged):
    root, plain, few = logged
    p = anora.open(root)
    c = p.curve(few)
    cl = [x for x in c["items"] if x["spec"]["se"] == f"cl_{sp.TOP_KEY}"]
    assert cl and all(x["p"] is None for x in cl)
    assert all(x["lo"] is not None and x["b"] is not None for x in cl)          # only p is withheld
    r = c["p_rule"]
    assert r["withheld"] and r["min_df"] == 10 and len(r["values"]) == len(cl) and "3 clusters" in r["text"]
    shown = p.curve(few, show_p=True)
    assert "p_rule" not in shown and all(x["p"] is not None for x in shown["items"])
    got = {tuple(k): v for k, v in r["values"]}
    for k, x in enumerate(shown["items"]):
        if x["spec"]["se"] == f"cl_{sp.TOP_KEY}":
            assert got[("items", k, "p")] == pytest.approx(x["p"])
    assert c["summary"]["sig"] <= shown["summary"]["sig"]                  # a withheld p is no p < 0.05
    unclustered = p.curve(plain)                                            # 34 residual df, no cluster
    assert "p_rule" not in unclustered and all(x["p"] is not None for x in unclustered["items"])
    with TestClient(create_app(root), base_url=BASE) as t:                 # the page's curve, and its escape
        j = wait(t, t.post(f"/api/analyses/{few}/curve", headers=W, json={}).json()["job"])
        assert j["state"] == "done" and j["result"]["p_rule"]["values"] == json.loads(json.dumps(r["values"]))
        j = wait(t, t.post(f"/api/analyses/{few}/curve", headers=W, json={"show_p": True}).json()["job"])
        assert "p_rule" not in j["result"]
        assert t.post(f"/api/analyses/{few}/curve", headers=W, json={"show_p": 1}).status_code == 422


def test_a_curve_shown_anyway_is_not_saved_and_its_summary_says_what_was_withheld(logged):
    """Review: "Show anyway" lasts only in the answer: analyses/curves/<id>.json, which the paper's appendix and
    curve.csv read, keeps the withheld curve; and the summary sentence (the page's and the appendix's) says how many
    p were withheld rather than counting them silently as not p < 0.05."""
    root, _, few = logged
    p = anora.open(root)
    c = p.curve(few)
    k = sum(1 for x in c["items"] if x["spec"]["se"] == f"cl_{sp.TOP_KEY}")
    assert f"p withheld on {k} of them" in c["summary"]["text"] and "not counted" in c["summary"]["text"]
    shown = p.curve(few, show_p=True)
    assert "withheld" not in shown["summary"]["text"]
    saved = more.read_curve(root, few)
    # The shown-anyway call saves the withheld curve it computed: the same in all but its run time.
    def timeless(sm):
        return {**{k: v for k, v in sm.items() if k != "seconds"}, "text": re.sub(r" in [0-9.]+ (ms|s)\b", "", sm["text"])}
    assert saved["p_rule"] == json.loads(json.dumps(c["p_rule"])) and timeless(saved["summary"]) == timeless(c["summary"])
    assert all(x["p"] is None for x in saved["items"] if x["spec"]["se"] == f"cl_{sp.TOP_KEY}")
    with TestClient(create_app(root), base_url=BASE) as t:                 # the page's route: the same
        j = wait(t, t.post(f"/api/analyses/{few}/curve", headers=W, json={"show_p": True}).json()["job"])
        assert j["state"] == "done" and "p_rule" not in j["result"]
        assert more.read_curve(root, few)["p_rule"]["withheld"]
        csv = t.get(f"/api/analyses/{few}/curve.csv").text
    rows = [r for r in csv_mod.DictReader(io.StringIO(csv.lstrip("\ufeff"))) if r["se"] == f"cl_{sp.TOP_KEY}"]
    assert len(rows) == k and all(r["p"] == "" for r in rows)                # their p cells empty


def test_a_checks_arguments_are_cast_as_the_route_casts_them(logged):
    """A single pick is a one-item list (refused by joint_of's own rule, not a TypeError), and a comma-joined z
    drops its empty keys, as the route's (anora.analysis.registry._iv) and the methods before the registry did."""
    root, plain, _ = logged
    p = anora.open(root)
    with pytest.raises(anora.api.Refused, match="two or more different terms"):
        p.joint(plain, 3)
    def why(z):
        try:
            p.iv(plain, 0, z)
        except anora.api.Refused as err:
            return str(err)
        return None

    assert why("population,") == why("population") and "unknown variable" not in str(why("population,"))
    assert why(["population", ""]) == why("population")
