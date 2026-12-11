"""Grants (anora.ai.grants): once, for this session or always for this project, never wider than each kind allows
(rows per dataset; editing and running code once; tests and new data for a session at most); always-grants kept
with the user's settings, not in the project; a session's grants end with it."""
from __future__ import annotations

import pytest

from anora.ai import grants as gr
from anora.ai import settings as st


@pytest.fixture
def g(tmp_path, monkeypatch):
    monkeypatch.setenv(st.ENV_DIR, str(tmp_path / "settings"))
    (tmp_path / "proj").mkdir()
    return gr.Grants(tmp_path / "proj")


def test_nothing_is_granted_at_first(g):
    assert not any(g.allowed(k, "d") for k in gr.KINDS) and g.listing() == []


def test_once_grants_nothing_that_lasts(g):
    g.grant(1, "once")
    assert not g.allowed(1)


def test_session_and_always(g, tmp_path):
    g.grant(2, "session")
    g.grant(1, "always")
    assert g.allowed(1) and g.allowed(2)
    assert {(x["kind"], x["scope"]) for x in g.listing()} == {(1, "always"), (2, "session")}
    g.end_session()                                             # a disconnect, a new provider, a restart
    assert g.allowed(1) and not g.allowed(2)
    assert gr.Grants(tmp_path / "proj").allowed(1)              # a new server remembers "always"
    assert not list((tmp_path / "proj").rglob("*"))             # and nothing is written in the project
    other = tmp_path / "other"
    other.mkdir()
    assert not gr.Grants(other).allowed(1)                      # "always for this project" only
    g.revoke(1)
    assert not g.allowed(1) and not gr.Grants(tmp_path / "proj").allowed(1)


def test_rows_are_granted_per_dataset(g):
    with pytest.raises(ValueError, match="dataset"):
        g.grant(4, "always")
    g.grant(4, "always", "welfare")
    assert g.allowed(4, "welfare") and not g.allowed(4, "census")
    assert g.listing() == [{"kind": 4, "dataset": "welfare", "scope": "always", "text": gr.KINDS[4]}]


@pytest.mark.parametrize("kind,widest", [(6, "once"), (7, "once"), (8, "session"), (9, "session")])
def test_limits(g, kind, widest):
    assert gr.scopes(kind)[-1] == widest
    for scope in ("session", "always"):
        if scope not in gr.scopes(kind):
            with pytest.raises(ValueError, match="at most"):
                g.grant(kind, scope)
            assert not g.allowed(kind)


def test_bad_values(g):
    for args in ((0, "once"), (1, "forever"), (10, "session")):
        with pytest.raises(ValueError):
            g.grant(*args)
