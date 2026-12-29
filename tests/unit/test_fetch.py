"""anora.fetch: download, reuse, hand-placed files and failures. No network: HTTP is replaced."""
from __future__ import annotations

import hashlib
from pathlib import Path
from types import SimpleNamespace

import pytest
import requests

from anora import fetch

URL = "https://data.example.org/files/thing.gpkg"
BODY = b"boundary bytes " * 1000
DIGEST = hashlib.sha256(BODY).hexdigest()


class FakeResponse:
    def __init__(self, status: int = 200, body: bytes = b"", json_body=None, headers=None):
        self.status_code = status
        self._body = body
        self._json = json_body
        self.headers = headers or {"Content-Length": str(len(body))}
        self.closed = False

    def iter_content(self, chunk_size: int = 1024):
        for i in range(0, len(self._body), chunk_size):
            yield self._body[i:i + chunk_size]

    def json(self):
        if self._json is None:
            raise ValueError("not JSON")
        return self._json

    def close(self):
        self.closed = True


@pytest.fixture
def calls(monkeypatch):
    """Replace the one HTTP seam; `calls.respond` decides each answer; `calls.log` records them."""
    Calls = SimpleNamespace(log=[], respond=lambda method, url: FakeResponse(200, BODY))

    def fake(method, url, *, stream=False, params=None):
        Calls.log.append((method, url, params))
        return Calls.respond(method, url)

    monkeypatch.setattr(fetch, "_http_request", fake)
    return Calls


def no_part_files(folder: Path) -> bool:
    return not any(p.name.endswith(".part") for p in folder.iterdir())


def test_download_writes_file_and_sidecar(tmp_path, calls):
    dest = tmp_path / "sub" / "thing.gpkg"
    got = fetch.download(URL, dest)
    assert dest.read_bytes() == BODY
    assert got.sha256 == DIGEST and got.size == len(BODY) and not got.reused
    assert got.path == dest and got.url == URL and got.fetched.endswith("+00:00")
    side = dest.with_name("thing.gpkg.sha256")
    assert side.read_bytes() == f"{DIGEST}  thing.gpkg\n".encode()      # sha256sum format, LF
    assert fetch.read_sidecar(dest) == DIGEST
    assert no_part_files(dest.parent)
    assert len(calls.log) == 1


def test_source_file_fields(tmp_path, calls):
    sf = fetch.download(URL, tmp_path / "thing.gpkg").source_file("k", "Pub", "Lic", "https://l", "n")
    assert (sf.key, sf.url, sf.sha256, sf.publisher, sf.licence, sf.licence_url, sf.note) == \
        ("k", URL, DIGEST, "Pub", "Lic", "https://l", "n")


def test_reuses_cached_file_without_network(tmp_path, calls):
    dest = tmp_path / "thing.gpkg"
    fetch.download(URL, dest)

    def refuse(method, url):
        raise AssertionError("a cached file must not be downloaded again")

    calls.respond = (refuse)
    again = fetch.download(URL, dest, expected_sha256=DIGEST.upper())
    assert again.reused and again.sha256 == DIGEST


def test_refuses_file_that_no_longer_matches_its_sidecar(tmp_path, calls):
    dest = tmp_path / "thing.gpkg"
    fetch.download(URL, dest)
    dest.write_bytes(b"changed")
    with pytest.raises(fetch.FetchError, match="changed after it was recorded"):
        fetch.download(URL, dest)
    assert dest.read_bytes() == b"changed"      # not overwritten silently


def test_refuses_download_with_wrong_expected_hash(tmp_path, calls):
    dest = tmp_path / "thing.gpkg"
    with pytest.raises(fetch.FetchError, match="was expected"):
        fetch.download(URL, dest, expected_sha256="0" * 64)
    assert not dest.exists()
    assert not fetch.sidecar_path(dest).exists()
    assert no_part_files(tmp_path)


def test_accepts_file_placed_by_hand(tmp_path, calls):
    dest = tmp_path / "thing.gpkg"
    dest.write_bytes(BODY)

    def refuse(method, url):
        raise AssertionError("a hand-placed file must not be downloaded")

    calls.respond = (refuse)
    got = fetch.download(URL, dest, expected_sha256=DIGEST)
    assert got.reused and got.sha256 == DIGEST
    assert fetch.read_sidecar(dest) == DIGEST


def test_refuses_hand_placed_file_with_wrong_hash(tmp_path, calls):
    dest = tmp_path / "thing.gpkg"
    dest.write_bytes(b"something else")
    with pytest.raises(fetch.FetchError, match="placed by hand"):
        fetch.download(URL, dest, expected_sha256=DIGEST)
    assert not fetch.sidecar_path(dest).exists()


def test_certificate_failure_names_host_and_hand_placement_without_retry(tmp_path, calls):
    def ssl(method, url):
        raise requests.exceptions.SSLError("certificate verify failed")

    calls.respond = (ssl)
    dest = tmp_path / "thing.gpkg"
    with pytest.raises(fetch.FetchError) as e:
        fetch.download(URL, dest)
    msg = str(e.value)
    assert "data.example.org" in msg and "certificate" in msg
    assert str(dest) in msg and "by hand" in msg
    assert e.value.host == "data.example.org"
    assert len(calls.log) == 1                   # a certificate failure is not retried
    assert no_part_files(tmp_path)


def test_connection_error_is_retried_twice_then_reported(tmp_path, calls):
    def down(method, url):
        raise requests.exceptions.ConnectionError("connection refused")

    calls.respond = (down)
    dest = tmp_path / "thing.gpkg"
    with pytest.raises(fetch.FetchError, match="data.example.org") as e:
        fetch.download(URL, dest)
    assert "by hand" in str(e.value)
    assert len(calls.log) == 1 + fetch.MAX_RETRIES == 3


def test_retry_succeeds_after_a_timeout(tmp_path, calls):
    answers = iter([requests.exceptions.Timeout("slow"), FakeResponse(200, BODY)])

    def flaky(method, url):
        a = next(answers)
        if isinstance(a, Exception):
            raise a
        return a

    calls.respond = (flaky)
    got = fetch.download(URL, tmp_path / "thing.gpkg")
    assert got.sha256 == DIGEST and len(calls.log) == 2


def test_http_error_status(tmp_path, calls):
    calls.respond = (lambda method, url: FakeResponse(404, b"nope"))
    with pytest.raises(fetch.FetchError) as e:
        fetch.download(URL, tmp_path / "thing.gpkg")
    assert e.value.status == 404 and "HTTP 404" in str(e.value) and "data.example.org" in str(e.value)
    assert not (tmp_path / "thing.gpkg").exists()


def test_broken_off_download_leaves_nothing(tmp_path, calls):
    class Broken(FakeResponse):
        def iter_content(self, chunk_size=1024):
            yield b"partial"
            raise requests.exceptions.ChunkedEncodingError("connection reset")

    calls.respond = (lambda method, url: Broken(200, b""))
    dest = tmp_path / "thing.gpkg"
    with pytest.raises(fetch.FetchError, match="broke off"):
        fetch.download(URL, dest)
    assert not dest.exists() and no_part_files(tmp_path)


def test_bad_sidecar_is_reported(tmp_path):
    dest = tmp_path / "thing.gpkg"
    dest.write_bytes(BODY)
    fetch.sidecar_path(dest).write_text("not a digest\n", encoding="utf-8")
    with pytest.raises(fetch.FetchError, match="does not hold a SHA-256"):
        fetch.download(URL, dest)


def test_get_json_returns_api_answer_even_on_404(calls):
    calls.respond = (lambda method, url: FakeResponse(404, json_body={"success": False}))
    assert fetch.get_json("https://api.example.org/x", params={"id": "a"}) == {"success": False}
    assert calls.log == [("GET", "https://api.example.org/x", {"id": "a"})]


def test_get_json_rejects_non_json(calls):
    calls.respond = (lambda method, url: FakeResponse(502, b"<html>"))
    with pytest.raises(fetch.FetchError) as e:
        fetch.get_json("https://api.example.org/x")
    assert e.value.status == 502 and "api.example.org" in str(e.value)


def test_firewall_challenge_is_reported(tmp_path, calls):
    calls.respond = (lambda method, url: FakeResponse(202, b"", headers={"x-amzn-waf-action": "challenge"}))
    with pytest.raises(fetch.FetchError, match="firewall challenge") as e:
        fetch.get_json("https://data.humdata.org/api/3/action/package_show")
    assert e.value.status == 202 and e.value.host == "data.humdata.org"
    with pytest.raises(fetch.FetchError, match="by hand"):
        fetch.download(URL, tmp_path / "thing.gpkg")
    assert len(calls.log) == 2                  # not retried


def test_head(calls):
    calls.respond = (lambda method, url: FakeResponse(200, headers={"Content-Length": "123"}))
    assert fetch.head(URL) == (200, 123)
    assert calls.log[0][0] == "HEAD"


def test_a_refused_connection_is_said_in_one_sentence(tmp_path, calls):
    """PLAN_1_0 A6: the first line says what happened in words; the library's text is kept as details."""
    def refused(method, url):
        raise requests.exceptions.ConnectionError(
            "HTTPSConnectionPool(host='data.example.org', port=443): Max retries exceeded with url: /files/thing.gpkg "
            "(Caused by NewConnectionError('<urllib3.connection.HTTPSConnection object at 0x7f>: Failed to establish a "
            "new connection: [Errno 111] Connection refused'))")

    calls.respond = refused
    with pytest.raises(fetch.FetchError) as e:
        fetch.download(URL, tmp_path / "thing.gpkg")
    first, *rest = str(e.value).splitlines()
    assert first == "Anora could not reach data.example.org: no network, or a proxy blocks it."
    assert "urllib3" not in str(e.value) and "by hand" in rest[0]
    assert "Connection refused" in e.value.details and len(calls.log) == 1 + fetch.MAX_RETRIES

    def bad_cert(method, url):
        raise requests.exceptions.SSLError("[SSL: CERTIFICATE_VERIFY_FAILED] certificate verify failed")

    calls.respond = bad_cert
    with pytest.raises(fetch.FetchError) as e:
        fetch.get_json(URL)
    assert str(e.value).splitlines()[0] == ("Anora could not check the certificate of data.example.org: a proxy or "
                                            "security program may be in the way.")
    assert "CERTIFICATE_VERIFY_FAILED" in e.value.details and "CERTIFICATE_VERIFY_FAILED" not in str(e.value)


def test_anora_new_prints_the_sentence_and_details_only_when_verbose(tmp_path, calls, capsys, monkeypatch):
    from anora import cli
    from anora.frame import providers

    def refused(method, url):
        raise requests.exceptions.ConnectionError("urllib3 says: [Errno 111] Connection refused")

    calls.respond = refused
    monkeypatch.setattr(cli, "_list_providers", lambda *a, **k: None)
    monkeypatch.setattr(providers, "choose_provider", lambda *a, **k: fetch.get_json(URL))
    for verbose in (False, True):
        args = ["new", str(tmp_path / "p"), "--country", "XYZ"] + (["--verbose"] if verbose else [])
        assert cli.main(args) == 2
        err = capsys.readouterr().err.splitlines()
        assert err[0] == "anora: download failed: Anora could not reach data.example.org: no network, or a proxy blocks it."
        assert ("Details: urllib3 says: [Errno 111] Connection refused" in err) is verbose
        assert not any("urllib3" in x for x in err if not x.startswith("Details: "))
