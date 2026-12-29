"""Initials in new ids (docs/PLAN_1_0.md A9; Rauf's decision 4 of 26 December 2026): `by` stays the author slug, a
new id takes the person's initials ("rn-4"), grown when another author's ids already hold that prefix ("rna-4");
logged ids never change; no initials gives today's ids exactly; the sample's lines keep "sample"."""
from __future__ import annotations

import json

import pytest

from anora import author as au
from anora import cli, userconf
from anora.ai import settings as st
from anora.analysis.log import _next_id


@pytest.fixture(autouse=True)
def settings(tmp_path, monkeypatch):
    monkeypatch.setenv(st.ENV_DIR, str(tmp_path / "settings"))
    return tmp_path / "settings"


def _t(id_, by):
    return {"type": "test", "id": id_, "by": by}


def test_no_initials_gives_todays_ids_exactly():
    log = [_t("rauf-nawaz-1", "rauf-nawaz"), _t("ana-2", "ana"), _t(7, None)]
    assert au.prefix(log, "rauf-nawaz") == "rauf-nawaz"
    assert _next_id(log, "rauf-nawaz", au.prefix(log, "rauf-nawaz")) == "rauf-nawaz-2"
    assert _next_id(log, "rauf-nawaz") == "rauf-nawaz-2"                    # the old call, unchanged
    assert _next_id([], "ana", au.prefix([], "ana")) == "ana-1"
    userconf.set_initials("")                                               # asked, and none chosen
    assert userconf.asked() and userconf.initials() is None and au.prefix(log, "rauf-nawaz") == "rauf-nawaz"


def test_initials_name_new_ids_and_the_count_goes_on_from_the_authors_old_ones():
    userconf.set_initials("R. N.")
    assert userconf.initials() == "rn"
    old = [_t("rauf-nawaz-1", "rauf-nawaz"), _t("rauf-nawaz-3", "rauf-nawaz"), _t("ana-9", "ana")]
    assert au.prefix(old, "rauf-nawaz") == "rn"
    assert _next_id(old, "rauf-nawaz", "rn") == "rn-4"                      # "rauf-nawaz-1".."-3" stay as they are
    assert _next_id([*old, _t("rn-4", "rauf-nawaz")], "rauf-nawaz", "rn") == "rn-5"


def test_initials_that_are_the_first_word_of_the_slug_go_on_from_the_old_ids():
    # "ann-lee-1" starts with "ann-", but its number is the last part, not "lee-1"
    old = [_t("ann-lee-1", "ann-lee"), _t("ann-lee-2", "ann-lee")]
    assert _next_id(old, "ann-lee", "ann") == "ann-3"
    assert _next_id([*old, _t("ann-3", "ann-lee")], "ann-lee", "ann") == "ann-4"
    assert _next_id([_t("rauf-nawaz-5", "rauf-nawaz")], "rauf-nawaz", "rauf") == "rauf-6"


def test_a_prefix_another_author_holds_grows_by_the_next_letters_of_the_slug():
    userconf.set_initials("RN")
    log = [_t("rn-1", "rachel-north"), _t("rn-2", "rachel-north")]
    assert au.prefix(log, "rauf-nawaz") == "rna"
    assert _next_id(log, "rauf-nawaz", "rna") == "rna-1"
    log += [_t("rna-1", "ruth-nash")]
    assert au.prefix(log, "rauf-nawaz") == "rnaw"
    assert au.prefix(log, "rachel-north") == "rn"                         # her own ids are no clash
    # initials that are not in the slug grow by the slug's letters, then by a number
    userconf.set_initials("xy")
    assert au.prefix([_t("xy-1", "other")], "ab") == "xya"
    assert au.prefix([_t("xy-1", "o"), _t("xya-1", "o"), _t("xyab-1", "o")], "ab") == "xy2"


def test_the_sample_keeps_sample_whatever_the_initials(tmp_path):
    userconf.set_initials("rn")
    with au.fixed("sample"):
        assert au.prefix([], au.author(tmp_path)) == "sample"
    assert au.prefix([], "rauf-nawaz") == "rn"


@pytest.mark.parametrize("bad", ["r1", "abcdefg", "sample", "Sam ple", 3])
def test_initials_are_one_to_six_letters_and_never_the_samples(bad):
    with pytest.raises(ValueError):
        userconf.set_initials(bad)
    assert not userconf.asked()


def test_user_json_lives_in_the_settings_folder_outside_the_project(settings):
    userconf.set_initials("RN")
    assert json.loads((settings / "user.json").read_text(encoding="utf-8")) == {"initials": "rn"}


def test_the_config_command_sets_and_shows_the_initials(capsys, settings):
    assert cli.main(["config", "initials", "RN"]) == cli.EXIT_OK
    assert userconf.initials() == "rn" and "rn-" in capsys.readouterr().out
    assert cli.main(["config", "initials"]) == cli.EXIT_OK
    assert "rn" in capsys.readouterr().out
    assert cli.main(["config", "initials", "sample"]) == cli.EXIT_ERROR
    assert userconf.initials() == "rn"


def test_a_logged_test_takes_the_initials_and_keeps_the_slug_as_by(tmp_path):
    import synthetic_project as sp
    from test_server_analysis import make

    from anora.analysis.context import project_context_for
    from anora.analysis.log import read_log, run_and_log
    root = make(tmp_path / "p")
    ctx = project_context_for(root)
    first = run_and_log(root, ctx, sp.spec(perms=99, mperms=99))
    assert first["id"] == f"{au.author(root)}-1" == sp.tid(root, 1)        # no initials: today's id
    userconf.set_initials("zq")
    assert sp.tid(root, 2) == "zq-2"
    second = run_and_log(root, ctx, sp.spec(perms=99, mperms=99))
    assert second["id"] == "zq-2" and second["by"] == au.author(root)
    assert [e["id"] for e in read_log(root)] == [first["id"], "zq-2"]      # the first id did not change


def test_get_and_put_api_user(tmp_path):
    from fastapi.testclient import TestClient
    from test_server_analysis import BASE, W, make

    from anora.server.app import create_app
    c = TestClient(create_app(make(tmp_path / "p"), web_dist=tmp_path), base_url=BASE)
    got = c.get("/api/user").json()
    assert got["initials"] is None and got["asked"] is False and got["author"]
    r = c.put("/api/user", headers=W, json={"initials": "R N"})
    assert r.status_code == 200 and r.json()["initials"] == "rn" and r.json()["asked"] is True
    assert c.get("/api/user").json()["initials"] == "rn"
    assert c.put("/api/user", headers=W, json={"initials": "sample"}).status_code == 422
    assert c.put("/api/user", headers=W, json={"nope": 1}).status_code == 422
    assert c.put("/api/user", json={"initials": "ab"}).status_code == 403        # the write guard stands
    r = c.put("/api/user", headers=W, json={"initials": ""})                     # asked, and none chosen
    assert r.json() == {**r.json(), "initials": None, "asked": True}
