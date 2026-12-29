"""tools/ci/canary.py, the weekly canary over every pinned URL (PLAN_1_0 P5): each answer is judged against a stub
HTTP server on 127.0.0.1 (never the network), and the list it collects is held to its sources of truth, so a pin
added in one of them cannot be left out of the canary."""
from __future__ import annotations

import hashlib
import importlib.util
import json
import re
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import ClassVar

import pytest

REPO = Path(__file__).resolve().parents[2]
BODY = b"the pinned file\n"
SHA = hashlib.sha256(BODY).hexdigest()


def _tool():
    spec = importlib.util.spec_from_file_location("canary", REPO / "tools" / "ci" / "canary.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules["canary"] = mod          # its dataclasses look their module up there
    spec.loader.exec_module(mod)
    return mod


canary = _tool()


class Stub(BaseHTTPRequestHandler):
    """Paths: /ok.bin, /other.bin (another file), /gone, /moved (301), /temp (302 to /ok.bin), /nohead.bin (HEAD 405),
    /slow (answers after 1 s), /slow-get (its GET does), /big.bin (100 bytes), /redirect-loop, /cut.bin (says 1000
    bytes, sends 10 and closes), /bad-location (302 to an address that does not parse). Every request is recorded."""

    seen: ClassVar[list] = []

    def log_message(self, *a):
        pass

    def _send(self, status, body=b"", headers=None):
        self.send_response(status)
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _answer(self):
        Stub.seen.append((self.command, self.path, dict(self.headers)))
        p = self.path.split("?")[0]
        if p.startswith("http://"):          # asked through it as a proxy
            p = "/" + p.split("/", 3)[3]
        if p == "/ok.bin":
            return self._send(200, BODY)
        if p == "/other.bin":
            return self._send(200, b"a file that is not the pinned one")
        if p == "/gone":
            return self._send(404, b"not found")
        if p == "/moved":
            return self._send(301, headers={"Location": "/ok.bin"})
        if p == "/temp":
            return self._send(302, headers={"Location": "/ok.bin"})
        if p == "/redirect-loop":
            return self._send(302, headers={"Location": "/redirect-loop"})
        if p == "/nohead.bin":
            if self.command == "HEAD":
                return self._send(405)
            return self._send(200, BODY)
        if p == "/slow":
            time.sleep(1.0)
            return self._send(200, BODY)
        if p == "/slow-get":
            if self.command == "GET":
                time.sleep(1.0)
            return self._send(200, BODY)
        if p == "/big.bin":
            return self._send(200, b"x" * 100)
        if p == "/cut.bin":
            self.send_response(200)
            self.send_header("Content-Length", "1000")
            self.end_headers()
            if self.command == "GET":
                self.wfile.write(b"x" * 10)
            self.close_connection = True
            return None
        if p == "/bad-location":
            return self._send(302, headers={"Location": "http://[::1"})
        return self._send(500)

    do_GET = _answer
    do_HEAD = _answer


@pytest.fixture
def stub(monkeypatch):
    monkeypatch.setenv("NO_PROXY", "127.0.0.1,localhost")
    monkeypatch.setenv("no_proxy", "127.0.0.1,localhost")
    Stub.seen = []
    srv = ThreadingHTTPServer(("127.0.0.1", 0), Stub)
    srv.daemon_threads = True
    t = threading.Thread(target=srv.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
    t.start()
    yield f"http://127.0.0.1:{srv.server_address[1]}"
    srv.shutdown()
    srv.server_close()


def entry(url, sha256=None, size=None):
    return canary.Entry(url=url, source="test", name=url.rsplit("/", 1)[-1], sha256=sha256, size=size)


def check(e, **kw):
    kw.setdefault("timeout", 2.0)
    kw.setdefault("max_bytes", 1 << 20)
    return canary.check(e, **kw)


def test_ok_with_its_sha256_and_size_checked(stub):
    r = check(entry(f"{stub}/ok.bin", SHA, len(BODY)))
    assert r.status == "ok", r
    assert r.sha256 == SHA and r.bytes == len(BODY)
    assert "SHA-256 and size match" in r.why


def test_ok_without_a_pin_asks_head_only(stub):
    r = check(entry(f"{stub}/ok.bin"))
    assert r.status == "ok" and r.sha256 is None
    assert [m for m, _, _ in Stub.seen] == ["HEAD"]


def test_404_is_gone(stub):
    r = check(entry(f"{stub}/gone", SHA))
    assert r.status == "gone" and r.http_status == 404


def test_a_permanent_redirect_is_moved_with_its_new_address(stub):
    r = check(entry(f"{stub}/moved", SHA))
    assert r.status == "moved" and r.http_status == 301
    assert r.location == f"{stub}/ok.bin"


def test_a_temporary_redirect_is_followed(stub):
    assert check(entry(f"{stub}/temp", SHA, len(BODY))).status == "ok"


def test_endless_redirects_fail(stub):
    r = check(entry(f"{stub}/redirect-loop"))
    assert r.status == "unreachable" and "redirect" in r.why


def test_another_file_is_changed(stub):
    r = check(entry(f"{stub}/other.bin", SHA))
    assert r.status == "changed"
    assert SHA in r.why and r.sha256 in r.why


def test_a_size_that_differs_is_changed_without_downloading(stub):
    r = check(entry(f"{stub}/big.bin", "0" * 64, 99), max_bytes=10)
    assert r.status == "changed" and "100 bytes" in r.why
    assert [m for m, _, _ in Stub.seen] == ["HEAD"]


def test_head_refused_falls_back_to_get(stub):
    r = check(entry(f"{stub}/nohead.bin"))
    assert r.status == "ok", r
    assert [m for m, _, _ in Stub.seen] == ["HEAD", "GET"]
    assert Stub.seen[1][2].get("Range") == "bytes=0-0"
    r = check(entry(f"{stub}/nohead.bin", SHA))
    assert r.status == "ok" and r.sha256 == SHA


def test_over_max_bytes_the_sha256_is_skipped_and_said_so(stub):
    r = check(entry(f"{stub}/big.bin", "0" * 64, 100), max_bytes=10)
    assert r.status == "skipped"
    assert "not checked" in r.why and "100 bytes" in r.why and "size matches" in r.why
    assert [m for m, _, _ in Stub.seen] == ["HEAD"]


def test_a_timeout_is_retried_twice_then_unreachable(stub):
    t0 = time.monotonic()
    r = check(entry(f"{stub}/slow"), timeout=0.2)
    assert r.status == "unreachable" and "timed out" in r.why.lower()
    assert len(Stub.seen) == 1 + canary.MAX_RETRIES == 3
    assert time.monotonic() - t0 < 3


def test_a_generic_user_agent_and_the_proxy_from_the_environment(stub, monkeypatch):
    monkeypatch.setenv("HTTP_PROXY", stub)
    monkeypatch.setenv("http_proxy", stub)
    monkeypatch.setenv("NO_PROXY", "")
    monkeypatch.setenv("no_proxy", "")
    r = check(entry("http://canary.invalid/ok.bin"))
    assert r.status == "ok", r
    _, path, headers = Stub.seen[0]
    assert path == "http://canary.invalid/ok.bin"          # asked of the proxy, by its whole address
    assert re.fullmatch(r"python-requests/[\d.]+", headers["User-Agent"])
    assert headers["Accept-Encoding"] == "identity"


def test_main_prints_a_line_each_writes_json_and_exits_1_on_a_failure(stub, tmp_path, capsys, monkeypatch):
    good = [entry(f"{stub}/ok.bin", SHA), entry(f"{stub}/big.bin", "0" * 64)]
    monkeypatch.setattr(canary, "collect", lambda: good)
    out = tmp_path / "canary.json"
    assert canary.main(["--json", str(out), "--max-bytes", "50", "--timeout", "2"]) == 0
    lines = capsys.readouterr().out.splitlines()
    assert lines[0].startswith("ok ") and lines[1].startswith("skipped ")
    rep = json.loads(out.read_text(encoding="utf-8"))
    assert rep["passed"] is True and rep["counts"] == {"ok": 1, "skipped": 1}
    assert [x["status"] for x in rep["results"]] == ["ok", "skipped"]

    monkeypatch.setattr(canary, "collect", lambda: [*good, entry(f"{stub}/gone")])
    assert canary.main(["--json", str(out), "--max-bytes", "50"]) == 1
    rep = json.loads(out.read_text(encoding="utf-8"))
    assert rep["passed"] is False and rep["counts"]["gone"] == 1


def test_list_asks_nothing(capsys, monkeypatch):
    monkeypatch.setattr(canary, "check", lambda *a, **k: pytest.fail("--list must not request"))
    assert canary.main(["--list"]) == 0
    assert len(capsys.readouterr().out.splitlines()) == len(canary.collect())


# ---- the list, held to its sources of truth ------------------------------------------------------------------------

def test_the_list_is_whole_and_has_no_duplicates():
    entries = canary.collect()
    urls = [e.url for e in entries]
    assert urls and len(urls) == len(set(urls))
    assert all(u.startswith("https://") for u in urls)
    by_url = {e.url: e for e in entries}

    # New study's boundary sources: the providers' own addresses, for the countries the findings measured
    from anora.frame.providers import gadm, ocha
    assert gadm.URL.format(iso3="PAK") in by_url and gadm.URL.format(iso3="IND") in by_url
    assert gadm.LICENCE_URL in by_url
    assert f"{ocha.API}?id={ocha.dataset_id('PAK')}" in by_url
    assert ocha.DATASET_PAGE.format(id=ocha.dataset_id("PAK")) in by_url
    assert any(e.source.startswith("src/anora/frame/providers/") for e in entries)

    # every row of the findings' table of measured files, with its SHA-256 and size
    table = (REPO / "docs" / "findings" / "boundary_sources.md").read_text(encoding="utf-8")
    rows = re.findall(r"^\| `[^`]+`[^|]*\| `(https://[^`]+)` \| ([\d,]+) \| `([0-9a-f]{64})` \|$", table, re.MULTILINE)
    assert len(rows) >= 3
    for url, size, sha in rows:
        assert by_url[url].sha256 == sha and by_url[url].size == int(size.replace(",", ""))

    # every Natural Earth file the basemap is built from
    spec = importlib.util.spec_from_file_location("bm", REPO / "tools" / "basemap" / "build_basemap.py")
    bm = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(bm)
    for name, (sha, _) in bm.SOURCES.items():
        assert by_url[bm.BASE + name].sha256 == sha

    # every python-build-standalone pin of the desktop build
    script = (REPO / "desktop" / "scripts" / "fetch_python.sh").read_text(encoding="utf-8")
    pins = re.findall(r"^\s+([\w-]+)\) echo ([0-9a-f]{64}) ;;$", script, re.MULTILINE)
    assert len(pins) == 8
    shas = {e.sha256: e for e in entries}
    for key, sha in pins:
        e = shas[sha]
        target = key.removesuffix("-stripped")
        flavor = "install_only_stripped" if key.endswith("-stripped") else "install_only"
        assert e.url.endswith(f"-{target}-{flavor}.tar.gz") and "%2B" in e.url
        assert e.url.startswith("https://github.com/astral-sh/python-build-standalone/releases/download/")


def test_a_findings_row_the_provider_would_not_ask_for_stops_the_list(tmp_path, monkeypatch):
    f = tmp_path / "boundary_sources.md"
    f.write_text("| `gadm41_PAK.gpkg` | `https://example.org/gadm41_PAK.gpkg` | 7,692,288 | `" + "a" * 64 + "` |\n",
                 encoding="utf-8")
    monkeypatch.setattr(canary, "FINDINGS", f)
    with pytest.raises(canary.Drift, match="not the address gadm.URL gives"):
        canary.collect()


def test_the_nightly_runs_it_weekly_and_keeps_its_report():
    wf = (REPO / ".github" / "workflows" / "nightly.yml").read_text(encoding="utf-8")
    on = wf.split("\non:\n", 1)[1].split("\npermissions:", 1)[0]
    assert "pull_request" not in on and "push" not in on and 'cron: "41 4 * * 1"' in on
    job = wf.split("\n  canary:\n", 1)[1]
    assert job.splitlines()[0].strip() == "if: github.ref == 'refs/heads/main' && github.event.schedule != '17 3 * * *'"
    assert 'tools/ci/canary.py --json "$RUNNER_TEMP/canary.json"' in job
    assert "actions/upload-artifact@v4" in job and "if: always()" in job
    for other in ("ci.yml", "release.yml", "wheel.yml"):
        f = REPO / ".github" / "workflows" / other
        assert not f.is_file() or "canary" not in f.read_text(encoding="utf-8")


def test_a_download_that_times_out_is_asked_three_times_at_most(stub):
    """HEAD answers at once; the GET of /slow-get waits past the timeout: one GET and two retries, no more."""
    r = check(entry(f"{stub}/slow-get", SHA), timeout=0.2)
    assert r.status == "unreachable" and "timed out" in r.why
    assert [m for m, _, _ in Stub.seen].count("GET") == 1 + canary.MAX_RETRIES


def test_a_download_cut_short_is_retried_then_unreachable_and_the_run_goes_on(stub, tmp_path, monkeypatch):
    """A body that ends before its Content-Length (requests' ChunkedEncodingError) is asked again within the retries,
    then reported, and the URLs after it are still checked and the report written."""
    r = check(entry(f"{stub}/cut.bin", "0" * 64))
    assert r.status == "unreachable" and "broke off" in r.why and "ChunkedEncodingError" in r.why, r
    assert [m for m, _, _ in Stub.seen].count("GET") == 1 + canary.MAX_RETRIES

    monkeypatch.setattr(canary, "collect", lambda: [entry(f"{stub}/cut.bin", "0" * 64), entry(f"{stub}/ok.bin", SHA)])
    out = tmp_path / "canary.json"
    assert canary.main(["--json", str(out), "--timeout", "2"]) == 1
    rep = json.loads(out.read_text(encoding="utf-8"))
    assert [x["status"] for x in rep["results"]] == ["unreachable", "ok"]


def test_a_location_that_does_not_parse_is_unreachable(stub):
    r = check(entry(f"{stub}/bad-location", SHA))
    assert r.status == "unreachable" and "ValueError" in r.why, r
