"""Downloads that continue where they stopped, and the limits that stop them (PLAN_1_0 RESUME): against the stand-in
host in tools/ci/standin.py on 127.0.0.1, never an outside host."""
from __future__ import annotations

import hashlib
import importlib.util
from datetime import UTC, datetime, timedelta
from email.utils import format_datetime
from pathlib import Path

import pytest

from anora import fetch, resume

ROOT = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location("standin", ROOT / "tools" / "ci" / "standin.py")
standin = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(standin)

DATA = bytes(range(256)) * 2000            # 512,000 bytes: eight of the stand-in's chunks
DIGEST = hashlib.sha256(DATA).hexdigest()


@pytest.fixture
def host():
    srv = standin.Standin({"/a.gpkg": DATA}).start()
    yield srv
    srv.close()


def parts(folder: Path) -> list[str]:
    return sorted(p.name for p in folder.iterdir() if ".part" in p.name)


def written(folder: Path) -> list[str]:
    return sorted(p.name for p in folder.iterdir() if p.name.startswith("a.gpkg"))


def test_a_whole_download_leaves_the_file_its_sidecar_and_no_part(tmp_path, host):
    got = fetch.download(host.url("/a.gpkg"), tmp_path / "a.gpkg")
    assert got.sha256 == DIGEST and (tmp_path / "a.gpkg").read_bytes() == DATA
    assert parts(tmp_path) == []


@pytest.mark.parametrize("cut", [0, 1, 65_536, 200_001, len(DATA) - 1])
def test_a_dropped_download_keeps_its_part_and_continues_by_range_to_the_same_bytes(tmp_path, host, cut):
    dest = tmp_path / "a.gpkg"
    host.drop(cut)
    with pytest.raises(fetch.Limited) as e:
        fetch.download(host.url("/a.gpkg"), dest)
    assert e.value.limit == {"why": "network", "wait": resume.NETWORK_WAIT_S, "status": None}
    assert "broke off" in str(e.value) and not dest.exists()
    kept = (tmp_path / "a.gpkg.part").stat().st_size        # what arrived, to the last whole read
    assert cut - fetch.READ_CHUNK < kept <= cut and DATA.startswith((tmp_path / "a.gpkg.part").read_bytes())
    got = fetch.download(host.url("/a.gpkg"), dest, expected_sha256=DIGEST)
    assert dest.read_bytes() == DATA and got.sha256 == DIGEST and got.size == len(DATA)
    assert fetch.read_sidecar(dest) == DIGEST and parts(tmp_path) == []
    last = host.requests[-1]
    assert last[2] == (f"bytes={kept}-" if kept else None) and last[3] == (206 if kept else 200)


def test_a_file_changed_on_the_server_starts_again_from_byte_zero(tmp_path, host):
    dest = tmp_path / "a.gpkg"
    host.drop(100_000)
    with pytest.raises(fetch.Limited):
        fetch.download(host.url("/a.gpkg"), dest)
    new = DATA[::-1]
    host.files["/a.gpkg"] = new                     # another ETag: If-Range fails, the server sends it whole
    got = fetch.download(host.url("/a.gpkg"), dest)
    assert dest.read_bytes() == new and got.sha256 == hashlib.sha256(new).hexdigest()
    assert host.requests[-1][2] == "bytes=65536-" and host.requests[-1][3] == 200


def test_a_resumed_file_whose_hash_is_not_the_pinned_one_is_refused_and_not_kept(tmp_path, host):
    dest = tmp_path / "a.gpkg"
    host.drop(100_000)
    with pytest.raises(fetch.Limited):
        fetch.download(host.url("/a.gpkg"), dest)
    with pytest.raises(fetch.FetchError) as e:
        fetch.download(host.url("/a.gpkg"), dest, expected_sha256="0" * 64)
    assert resume.limit_of(e.value) is None and not dest.exists() and parts(tmp_path) == []


@pytest.mark.parametrize(("header", "wait"), [(7, 7.0), (None, None)])
def test_a_429_is_a_limit_with_the_wait_it_names(tmp_path, host, header, wait):
    host.rate(1, retry_after=header)
    with pytest.raises(fetch.Limited) as e:
        fetch.download(host.url("/a.gpkg"), tmp_path / "a.gpkg")
    assert e.value.limit == {"why": "rate", "wait": wait, "status": 429} and e.value.status == 429
    assert "429" in str(e.value) and written(tmp_path) == []
    assert fetch.download(host.url("/a.gpkg"), tmp_path / "a.gpkg").sha256 == DIGEST


def test_a_refusal_is_not_a_limit_and_leaves_no_part(tmp_path, host):
    dest = tmp_path / "a.gpkg"
    host.drop(100_000)
    with pytest.raises(fetch.Limited):
        fetch.download(host.url("/a.gpkg"), dest)
    del host.files["/a.gpkg"]
    with pytest.raises(fetch.FetchError) as e:
        fetch.download(host.url("/a.gpkg"), dest)
    assert e.value.status == 404 and resume.limit_of(e.value) is None and parts(tmp_path) == []


def test_a_cancelled_download_removes_its_part(tmp_path, host):
    def stop(name, done, total):
        raise RuntimeError("cancelled")
    token = fetch.on_chunk.set(stop)
    try:
        with pytest.raises(RuntimeError):
            fetch.download(host.url("/a.gpkg"), tmp_path / "a.gpkg")
    finally:
        fetch.on_chunk.reset(token)
    assert written(tmp_path) == []


def test_a_server_that_cannot_be_asked_again_keeps_no_part(tmp_path, monkeypatch, host):
    real = fetch._http_request

    def no_validator(*a, **k):                      # neither ETag nor Last-Modified: a part could not be matched
        r = real(*a, **k)
        r.headers.pop("ETag", None)
        return r
    monkeypatch.setattr(fetch, "_http_request", no_validator)
    host.drop(100_000)
    with pytest.raises(fetch.Limited):
        fetch.download(host.url("/a.gpkg"), tmp_path / "a.gpkg")
    assert parts(tmp_path) == []


def test_retry_after_reads_seconds_and_an_http_date():
    assert resume.retry_after("12") == 12.0 and resume.retry_after(None) is None and resume.retry_after("soon") is None
    later = format_datetime(datetime.now(UTC) + timedelta(seconds=90), usegmt=True)
    assert 85 <= resume.retry_after(later) <= 90
    assert resume.waits({"wait": 30}) and not resume.waits({"wait": None})
    assert not resume.waits({"wait": resume.MAX_WAIT_S + 1})
