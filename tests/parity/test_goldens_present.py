"""The recorded reference outputs exist and decode. If this fails, run tools/goldens/make_goldens.cjs."""
import goldens


def test_meta():
    m = goldens.load("meta.json")
    assert m["DATA_ID"] == "1bf567c454769b"
    assert m["n"] == {"hex": 19197, "tehsil": 577, "district": 160, "province": 7}


def test_every_spec_file_loads():
    names = goldens.spec_names()
    assert len(names) == 24
    for n in names:
        assert goldens.load(f"specs/{n}.json.gz")["name"] == n


def test_tables_match_meta():
    m = goldens.load("meta.json")
    for u, n in m["n"].items():
        assert len(goldens.load(f"tables/{u}.json.gz")["ids"]) == n
