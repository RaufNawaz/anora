"""Public data: `anora data add URL` and POST /api/datasets/fetch (HTTP replaced, no network), and the
catalog of public tables (anora.catalog): its shipped file's schema, the schema's refusals, and the
filter by country, provider and the frame's codes. The CLI tests run on test_cli_data's country
(level 2: D1a, D1c, D2b, D2d, D2f)."""
from __future__ import annotations

import copy
import shutil
import tomllib

import pytest
from fastapi.testclient import TestClient
from test_cli import run
from test_cli_data import built_template, folder  # noqa: F401 - fixtures
from test_fetch import FakeResponse
from test_server import BASE

from anora import catalog, fetch
from anora import project as proj
from anora.ingest.table import IngestError, fetch_url
from anora.server.app import create_app

URL = "https://data.example.org/files/pop_district.csv"
BODY = b"code,pop\nD1a,10\nD1c,20\nD2b,30\nD2d,40\nD2f,5\n"


@pytest.fixture
def http(monkeypatch):
    """The one HTTP seam of anora.fetch, answering BODY for URL and 404 otherwise; `http` lists the calls."""
    log = []

    def fake(method, url, *, stream=False, params=None):
        log.append(url)
        return FakeResponse(200, BODY) if url == URL else FakeResponse(404, b"")

    monkeypatch.setattr(fetch, "_http_request", fake)
    return log


def source_row(where, key):
    return next(s for s in proj.read_sources(proj.load(where)) if s.key == f"dataset:{key}")


def test_data_add_from_a_url_records_where_it_came_from(folder, capsys, http):  # noqa: F811
    code, out, err = run(capsys, "data", "add", URL, "--project", str(folder), "--level", "2", "--key", "code",
                         "--by", "code", "--publisher", "Example Statistics Office", "--licence", "CC BY 4.0")
    assert code == 0, out + err
    assert "Dataset pop_district: pop_district.csv (csv, 5 rows" in out and "Layer written" in out
    row = source_row(folder, "pop_district")
    assert (row.url, row.publisher, row.licence) == (URL, "Example Statistics Office", "CC BY 4.0")
    assert "downloaded" in row.note and row.sha256 == fetch.sha256_file(row.path)
    # Added again: the cached copy is used (no second request) and the row keeps its source.
    code, out, err = run(capsys, "data", "add", URL, "--project", str(folder), "--level", "2", "--key", "code",
                         "--by", "code")
    assert code == 0, out + err
    assert http == [URL]
    row = source_row(folder, "pop_district")
    assert (row.url, row.publisher, row.licence) == (URL, "Example Statistics Office", "CC BY 4.0")
    # A later add that names another licence replaces it, and keeps the publisher it does not name.
    assert run(capsys, "data", "add", URL, "--project", str(folder), "--level", "2", "--key", "code",
               "--by", "code", "--licence", "CC0")[0] == 0
    row = source_row(folder, "pop_district")
    assert (row.publisher, row.licence) == ("Example Statistics Office", "CC0")


def test_size_cap_and_deadline(folder, http, monkeypatch):  # noqa: F811
    p = proj.load(folder)
    with pytest.raises(fetch.FetchError, match="more than the 10 bytes allowed"):     # Content-Length up front
        fetch_url(p, URL, max_bytes=10)

    def unstated(method, url, *, stream=False, params=None):        # no Content-Length: refused while reading
        return FakeResponse(200, BODY * 3000, headers={})
    monkeypatch.setattr(fetch, "_http_request", unstated)
    with pytest.raises(fetch.FetchError, match="more than the 1,000 bytes allowed"):
        fetch_url(p, URL, max_bytes=1000)
    clock = iter(range(0, 10_000, 100))
    monkeypatch.setattr(fetch.time, "monotonic", lambda: next(clock))
    with pytest.raises(fetch.FetchError, match="took more than 50 s"):
        fetch_url(p, URL, deadline_s=50)
    web = p.uploads_dir / "web"
    assert not [f for f in web.rglob("*") if f.is_file()]             # nothing half-downloaded is kept


@pytest.mark.parametrize("name", ["a%00.csv", "a%3C%3E.csv", "a" * 300 + ".csv", "NUL.csv", "con.txt.csv"])
def test_file_names_windows_cannot_use_are_refused_before_any_request(folder, http, tmp_path, name):  # noqa: F811
    with TestClient(create_app(folder, web_dist=tmp_path), base_url=BASE) as c:
        r = c.post("/api/datasets/fetch", json={"url": f"https://x.org/{name}"}, headers={"X-Anora": "1"})
    assert r.status_code == 400 and "cannot be used" in r.json()["detail"], r.text
    assert http == [] and not (proj.load(folder).uploads_dir / "web").exists()


def test_url_failures_are_one_line_errors(folder, capsys, http):  # noqa: F811
    code, _, err = run(capsys, "data", "add", "https://data.example.org/gone.csv", "--project", str(folder),
                         "--level", "2", "--key", "code", "--by", "code")
    assert code != 0 and "HTTP 404" in err
    p = proj.load(folder)
    with pytest.raises(IngestError, match="does not end in a file name"):
        fetch_url(p, "https://data.example.org/api/table?id=3")
    with pytest.raises(IngestError, match="not an http"):
        fetch_url(p, "ftp://data.example.org/a.csv")
    code, _, err = run(capsys, "data", "add", "x.csv", "--project", str(folder), "--publisher", "P")
    assert code != 0 and "from a URL" in err
    assert http == ["https://data.example.org/gone.csv"]       # nothing was requested for the refusals


def test_server_fetch_then_add(folder, http, tmp_path):  # noqa: F811
    with TestClient(create_app(folder, web_dist=tmp_path), base_url=BASE) as c:
        r = c.post("/api/datasets/fetch", json={"url": URL}, headers={"X-Anora": "1"})
        assert r.status_code == 200, r.text
        d = r.json()
        assert d["filename"] == "pop_district.csv" and d["columns"] == ["code", "pop"] and d["url"] == URL
        r = c.post("/api/datasets/popd/add", json={"kind": "table", "sha256": d["sha256"], "filename": d["filename"],
                                                    "level": 2, "key_column": "code", "by": "code"},
                   headers={"X-Anora": "1"})
        assert r.status_code == 200 and r.json()["layer"], r.text
        assert source_row(folder, "popd").url == URL
        assert c.post("/api/datasets/fetch", json={"url": "https://data.example.org/gone.csv"},
                      headers={"X-Anora": "1"}).status_code == 502
        assert c.get("/api/catalog").json() == []        # the shipped catalog has nothing for a local frame


ENTRY = {"id": "pop", "title": "t", "publisher": "p", "licence": "l", "licence_url": "https://l", "redistributable": True,
         "url": "https://x.org/pop.csv", "page": "https://x.org", "countries": ["PAK"], "provider": "ocha",
         "level": 2, "key": "ADM2_PCODE", "by": "code", "example": "PK101", "description": "d",
         "verified": {"date": "2026-12-12", "frame": "f", "matched": "1 of 1"}}


def test_the_shipped_catalog_meets_its_schema():
    entries = catalog.load()
    assert entries and catalog.problems(entries) == []
    with catalog.PATH.open("rb") as f:
        assert len(tomllib.load(f)["dataset"]) == len(entries)


@pytest.mark.parametrize("change, problem", [
    ({"level": True}, "level must be"), ({"countries": ["pk"]}, "ISO3"), ({"by": "fuzzy"}, "by must be"),
    ({"url": "http://x.org/pop.csv"}, "url must be https"), ({"url": "https://x.org/pop.pdf"}, "url must be"),
    ({"id": "Pop Data"}, "id must be"), ({"verified": {"date": "x"}}, "verified needs"),
    ({"redistributable": "yes"}, "redistributable must be"), ({"extra": 1}, "unknown field"),
])
def test_catalog_schema_refusals(change, problem):
    assert catalog.problems([ENTRY]) == []
    bad = {**copy.deepcopy(ENTRY), **change}
    assert any(problem in p for p in catalog.problems([bad]))
    del bad["title"]
    assert any("title must be" in p for p in catalog.problems([bad]))
    assert any("used twice" in p for p in catalog.problems([ENTRY, ENTRY]))


def test_catalog_filtered_by_country_provider_and_the_frames_codes(tmp_path):
    path = tmp_path / "c.toml"
    shutil.copyfile(catalog.PATH, path)
    with path.open("a", encoding="utf-8") as f:
        f.write('\n[[dataset]]\nid = "npl_names"\ntitle = "t"\npublisher = "p"\nlicence = "l"\nlicence_url = "u"\n'
                'redistributable = false\nurl = "https://x.org/n.xlsx"\npage = "https://x.org"\n'
                'countries = ["NPL", "BGD"]\nprovider = "gadm"\nlevel = 1\nkey = "Province"\nby = "name"\n'
                'example = "Koshi"\ndescription = "d"\nverified = { date = "d", frame = "f", matched = "m" }\n')
    pak = catalog.entries("pak", "ocha", path=path)
    assert pak and all("PAK" in e["countries"] and e["provider"] == "ocha" for e in pak)
    assert catalog.entries("PAK", "gadm", path=path) == []
    assert [e["id"] for e in catalog.entries("BGD", "gadm", path=path)] == ["npl_names"]
    # A frame whose codes are not the ones verified (a recoded COD-AB) hides the by-code entries only.
    assert catalog.entries("PAK", "ocha", {2: {"PAK.001.001"}}, path=path) == []
    assert len(catalog.entries("PAK", "ocha", {2: {"PK101", "PK102"}}, path=path)) == len(pak)
    assert [e["id"] for e in catalog.entries("NPL", "gadm", {1: set()}, path=path)] == ["npl_names"]
