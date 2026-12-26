"""The OS proxy settings, PAC included, and the OS trust store for Anora's own requests (PLAN_1_0 0.3).

A local forwarding proxy (below) maps every host it is asked for to a local origin server, so a request to
*.example.test can only succeed through it: a direct request would not resolve. The HTTPS origin's certificate is
signed by a CA made here, which no store trusts until a test puts it where the trust store reads (on Linux,
truststore reads OpenSSL's default paths: SSL_CERT_DIR and SSL_CERT_FILE).
"""
from __future__ import annotations

import http.client
import json
import select
import shutil
import socket
import ssl
import subprocess
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

import pytest

pytest.importorskip("requests")
from anora import fetch, ledger, netsettings

BODY = b"unit,value\nA,1\nB,2\n"
MODELS = json.dumps({"data": [{"id": "model-a"}, {"id": "model-b"}]}).encode()
PROXY_VARS = ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "NO_PROXY", "http_proxy", "https_proxy", "all_proxy",
              "no_proxy", "REQUESTS_CA_BUNDLE", "CURL_CA_BUNDLE", "SSL_CERT_FILE", "SSL_CERT_DIR")


# ---------------------------------------------------------------- servers

class _Origin(BaseHTTPRequestHandler):
    def do_GET(self):
        body = MODELS if self.path.endswith("/models") else BODY
        self.send_response(200)
        self.send_header("Content-Type", "application/json" if body is MODELS else "text/csv")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *a):
        pass


def _serve(server: ThreadingHTTPServer) -> ThreadingHTTPServer:
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


def _stop(server: ThreadingHTTPServer) -> None:
    server.shutdown()
    server.server_close()


class _Proxy(ThreadingHTTPServer):
    """A forwarding proxy: CONNECT to any host reaches the TLS origin, a plain GET of any host the HTTP origin; each
    request's target is recorded in `seen`."""

    def __init__(self, http_port: int, tls_port: int):
        self.http_port, self.tls_port, self.seen = http_port, tls_port, []

        class Handler(BaseHTTPRequestHandler):
            def do_CONNECT(self):
                self.server.seen.append(f"CONNECT {self.path}")
                up = socket.create_connection(("127.0.0.1", self.server.tls_port))
                self.send_response(200, "Connection established")
                self.end_headers()
                socks = [self.connection, up]
                try:
                    while True:
                        ready, _, _ = select.select(socks, [], [], 5)
                        if not ready:
                            break
                        for s in ready:
                            data = s.recv(65536)
                            if not data:
                                return
                            (up if s is self.connection else self.connection).sendall(data)
                except OSError:
                    pass                     # the client gave up (a certificate it refused)
                finally:
                    up.close()

            def do_GET(self):
                self.server.seen.append(f"GET {urlsplit(self.path).hostname}")
                conn = http.client.HTTPConnection("127.0.0.1", self.server.http_port, timeout=5)
                conn.request("GET", urlsplit(self.path).path)
                r = conn.getresponse()
                body = r.read()
                conn.close()
                self.send_response(r.status)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *a):
                pass

        super().__init__(("127.0.0.1", 0), Handler)


def _openssl(*args: str, cwd: Path) -> None:
    subprocess.run(["openssl", *args], cwd=cwd, check=True, capture_output=True)


@pytest.fixture(scope="module")
def ca(tmp_path_factory):
    """A CA of its own and a certificate for *.example.test it signed: (folder, CA file, cert file, key file)."""
    if shutil.which("openssl") is None:
        pytest.skip("needs the openssl command to make a test CA")
    d = tmp_path_factory.mktemp("ca")
    _openssl("req", "-x509", "-newkey", "rsa:2048", "-nodes", "-keyout", "ca.key", "-out", "ca.pem", "-days", "2",
             "-subj", "/CN=Anora test CA", cwd=d)
    (d / "ext.cnf").write_text("basicConstraints=CA:FALSE\nsubjectAltName=DNS:*.example.test,DNS:example.test\n"
                               "extendedKeyUsage=serverAuth\n")
    _openssl("req", "-newkey", "rsa:2048", "-nodes", "-keyout", "site.key", "-out", "site.csr",
             "-subj", "/CN=secure.example.test", cwd=d)
    _openssl("x509", "-req", "-in", "site.csr", "-CA", "ca.pem", "-CAkey", "ca.key", "-CAcreateserial",
             "-out", "site.pem", "-days", "2", "-extfile", "ext.cnf", cwd=d)
    store = d / "store"            # an OpenSSL hashed directory: what SSL_CERT_DIR names
    store.mkdir()
    digest = subprocess.run(["openssl", "x509", "-hash", "-noout", "-in", "ca.pem"], cwd=d, check=True,
                            capture_output=True, text=True).stdout.strip()
    shutil.copy(d / "ca.pem", store / f"{digest}.0")
    return d, d / "ca.pem", d / "site.pem", d / "site.key"


@pytest.fixture(scope="module")
def net(ca):
    """The HTTP origin, the TLS origin and the forwarding proxy, running for the module."""
    _, _, cert, key = ca
    plain = _serve(ThreadingHTTPServer(("127.0.0.1", 0), _Origin))
    tls = ThreadingHTTPServer(("127.0.0.1", 0), _Origin)
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.load_cert_chain(cert, key)
    tls.socket = ctx.wrap_socket(tls.socket, server_side=True)
    _serve(tls)
    proxy = _serve(_Proxy(plain.server_address[1], tls.server_address[1]))
    yield proxy
    for s in (plain, tls, proxy):
        _stop(s)


@pytest.fixture(autouse=True)
def _no_os_settings(monkeypatch):
    """No proxy or CA variable from the machine running the tests, no PAC from its OS settings, a fresh PAC cache."""
    for v in PROXY_VARS:
        monkeypatch.delenv(v, raising=False)
    monkeypatch.setattr(netsettings, "os_pac_url", lambda: None)
    monkeypatch.setattr(netsettings, "os_proxies", lambda: ({}, lambda host: False))
    netsettings._pac_cache.clear()


@pytest.fixture
def proxy(net):
    net.seen.clear()
    return net


def _pac_server(text: str) -> ThreadingHTTPServer:
    class Pac(BaseHTTPRequestHandler):
        def do_GET(self):
            body = text.encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/x-ns-proxy-autoconfig")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *a):
            pass

    return _serve(ThreadingHTTPServer(("127.0.0.1", 0), Pac))


def _pac_selecting(proxy) -> str:
    port = proxy.server_address[1]
    return ('function FindProxyForURL(url, host) {\n'
            f'  if (dnsDomainIs(host, ".example.test")) return "PROXY 127.0.0.1:{port}; DIRECT";\n'
            '  return "DIRECT";\n}\n')


def _requests() -> list[dict]:
    return [line for line in ledger.read() if line["kind"] == "request"]


# ---------------------------------------------------------------- the decision

def test_environment_proxy_wins_and_no_proxy_is_kept(monkeypatch):
    monkeypatch.setenv("HTTPS_PROXY", "http://proxy.corp:3128")
    monkeypatch.setenv("NO_PROXY", "internal.corp")
    assert netsettings.proxy_for("https://data.humdata.org/x") == "http://proxy.corp:3128"
    assert netsettings.proxy_for("https://files.internal.corp/x") is None
    assert netsettings.proxy_for("http://data.humdata.org/x") is None         # no HTTP_PROXY: an http URL goes direct


def test_a_proxy_without_a_scheme_is_http_and_cidr_no_proxy_is_kept(monkeypatch):
    # HTTPS_PROXY=host:port is read as http://host:port, as requests and httpx read it; a NO_PROXY range is honoured.
    monkeypatch.setenv("HTTPS_PROXY", "proxy.corp:8080")
    monkeypatch.setenv("HTTP_PROXY", "http://proxy.corp:3128")
    monkeypatch.setenv("NO_PROXY", "10.0.0.0/8, fd00::/8,.corp.example")
    assert netsettings.proxy_for("https://data.humdata.org/x") == "http://proxy.corp:8080"
    for url in ("http://10.1.2.3/data.csv", "https://[fd00::5]/x", "https://files.corp.example/x"):
        assert netsettings.proxy_for(url) is None, url
    assert netsettings.proxy_for("http://11.1.2.3/data.csv") == "http://proxy.corp:3128"


def test_this_machine_is_always_direct(monkeypatch):
    monkeypatch.setenv("HTTP_PROXY", "http://proxy.corp:3128")
    monkeypatch.setattr(netsettings, "os_pac_url", lambda: "http://wpad.corp/proxy.pac")
    for url in ("http://127.0.0.1:11434/v1/models", "http://localhost:8000/x", "http://[::1]:9/x"):
        assert netsettings.proxy_for(url) is None


def test_os_static_proxy_is_used_after_the_pac(monkeypatch):
    monkeypatch.setattr(netsettings, "os_proxies",
                        lambda: ({"https": "http://registry-proxy:8080"}, lambda host: host.endswith(".lan")))
    assert netsettings.proxy_for("https://geodata.ucdavis.edu/x") == "http://registry-proxy:8080"
    assert netsettings.proxy_for("https://nas.lan/x") is None


def test_pac_answer_is_read_in_order(proxy, monkeypatch):
    pytest.importorskip("pypac")
    pac = _pac_server('function FindProxyForURL(url, host) {\n'
                      '  if (host == "socks.example.test") return "SOCKS 10.0.0.1:1080; PROXY 10.0.0.2:80";\n'
                      '  if (shExpMatch(host, "*.example.test")) return "HTTPS gate.corp:443; DIRECT";\n'
                      '  return "DIRECT";\n}\n')
    url = f"http://127.0.0.1:{pac.server_address[1]}/proxy.pac"
    monkeypatch.setattr(netsettings, "os_pac_url", lambda: url)
    try:
        assert netsettings.proxy_for("https://a.example.test/x") == "https://gate.corp:443"
        assert netsettings.proxy_for("https://socks.example.test/x") == "http://10.0.0.2:80"   # SOCKS skipped
        assert netsettings.proxy_for("https://data.humdata.org/x") is None
    finally:
        _stop(pac)
    pac_lines = [r for r in _requests() if r["host"] == "127.0.0.1"]
    assert len(pac_lines) == 1, "the PAC file is fetched once, and that fetch is a ledger line"
    assert pac_lines[0]["status"] == 200 and pac_lines[0]["action"].startswith("the proxy settings")


def test_a_pac_file_on_disk_is_read_without_a_request(tmp_path, monkeypatch):
    pytest.importorskip("pypac")
    f = tmp_path / "proxy.pac"
    f.write_text('function FindProxyForURL(url, host) { return "PROXY gate.corp:8080"; }\n')
    monkeypatch.setattr(netsettings, "os_pac_url", lambda: f.as_uri())
    assert netsettings.proxy_for("https://data.humdata.org/x") == "http://gate.corp:8080"
    assert _requests() == []
    monkeypatch.setenv("NO_PROXY", "humdata.org")           # NO_PROXY alone still excludes a host from the OS's proxy
    assert netsettings.proxy_for("https://data.humdata.org/x") is None
    assert netsettings.proxy_for("https://geodata.ucdavis.edu/x") == "http://gate.corp:8080"


def test_a_pac_that_cannot_be_had_falls_back_to_direct(monkeypatch, caplog):
    pytest.importorskip("pypac")
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()                                            # nothing listens there
    monkeypatch.setattr(netsettings, "os_pac_url", lambda: f"http://127.0.0.1:{port}/proxy.pac")
    assert netsettings.proxy_for("https://data.humdata.org/x") is None
    assert netsettings.proxy_for("https://data.humdata.org/y") is None
    assert [r.get("error") for r in _requests()] == ["ConnectionError"], "one attempt, kept for a while"
    assert "PAC" in caplog.text


# ---------------------------------------------------------------- the trust store

def test_the_context_is_the_os_trust_store():
    truststore = pytest.importorskip("truststore")
    assert isinstance(netsettings.ssl_context(), truststore.SSLContext)


# ---------------------------------------------------------------- fetch through a proxy

def test_download_through_https_proxy_with_the_ca_in_the_os_store(proxy, ca, tmp_path, monkeypatch):
    pytest.importorskip("truststore")
    monkeypatch.setenv("SSL_CERT_DIR", str(ca[0] / "store"))       # OpenSSL's store folder, as the OS keeps it
    monkeypatch.setenv("HTTPS_PROXY", f"http://127.0.0.1:{proxy.server_address[1]}")
    got = fetch.download("https://secure.example.test/units.csv", tmp_path / "units.csv")
    assert got.path.read_bytes() == BODY
    assert proxy.seen == ["CONNECT secure.example.test:443"]
    (line,) = _requests()
    assert line["host"] == "secure.example.test" and line["status"] == 200 and line["received"] == len(BODY)


def test_a_ca_the_store_does_not_hold_is_refused(proxy, tmp_path, monkeypatch):
    monkeypatch.setenv("HTTPS_PROXY", f"http://127.0.0.1:{proxy.server_address[1]}")
    with pytest.raises(fetch.FetchError, match="could not check the certificate of secure.example.test"):
        fetch.download("https://secure.example.test/units.csv", tmp_path / "units.csv")
    assert [r.get("error") for r in _requests()] == ["SSLError"]


def test_ssl_cert_file_and_requests_ca_bundle_are_still_read(proxy, ca, tmp_path, monkeypatch):
    monkeypatch.setenv("HTTPS_PROXY", f"http://127.0.0.1:{proxy.server_address[1]}")
    monkeypatch.setenv("SSL_CERT_FILE", str(ca[1]))
    assert fetch.get_json("https://secure.example.test/v1/models")["data"][0]["id"] == "model-a"
    monkeypatch.delenv("SSL_CERT_FILE")
    monkeypatch.setenv("REQUESTS_CA_BUNDLE", str(ca[1]))
    assert fetch.get_json("https://secure.example.test/v1/models")["data"][1]["id"] == "model-b"


def test_download_through_the_proxy_a_pac_file_selects(proxy, ca, tmp_path, monkeypatch):
    pytest.importorskip("pypac")
    monkeypatch.setenv("SSL_CERT_DIR", str(ca[0] / "store"))
    pac = _pac_server(_pac_selecting(proxy))
    monkeypatch.setattr(netsettings, "os_pac_url", lambda: f"http://127.0.0.1:{pac.server_address[1]}/p.pac")
    try:
        fetch.download("https://secure.example.test/a.csv", tmp_path / "a.csv")
        fetch.download("http://data.example.test/b.csv", tmp_path / "b.csv")
    finally:
        _stop(pac)
    assert (tmp_path / "a.csv").read_bytes() == BODY == (tmp_path / "b.csv").read_bytes()
    assert proxy.seen == ["CONNECT secure.example.test:443", "GET data.example.test"]
    hosts = [(r["host"], r["status"]) for r in reversed(_requests())]
    assert hosts == [("127.0.0.1", 200), ("secure.example.test", 200), ("data.example.test", 200)]


def test_http_proxy_variable_for_a_plain_address(proxy, tmp_path, monkeypatch):
    monkeypatch.setenv("HTTP_PROXY", f"http://127.0.0.1:{proxy.server_address[1]}")
    fetch.download("http://data.example.test/c.csv", tmp_path / "c.csv")
    assert proxy.seen == ["GET data.example.test"]


# ---------------------------------------------------------------- the AI connector

def test_ai_connector_goes_through_the_pac_proxy_and_trusts_the_os_store(proxy, ca, monkeypatch):
    pytest.importorskip("pypac")
    pytest.importorskip("httpx")
    from anora.ai import providers
    monkeypatch.setenv("SSL_CERT_DIR", str(ca[0] / "store"))
    pac = _pac_server(_pac_selecting(proxy))
    monkeypatch.setattr(netsettings, "os_pac_url", lambda: f"http://127.0.0.1:{pac.server_address[1]}/p.pac")
    try:
        p = providers.make({"provider": "openai", "base_url": "https://llm.example.test/v1", "model": "m",
                            "key": "sk-test"})
        assert p.models() == ["model-a", "model-b"]
    finally:
        _stop(pac)
    assert proxy.seen == ["CONNECT llm.example.test:443"]
    line = _requests()[0]
    assert line["host"] == "llm.example.test" and line["status"] == 200 and line["action"] == "AI: the list of models"


def test_ai_connector_takes_a_proxy_written_without_a_scheme(proxy, ca, monkeypatch):
    pytest.importorskip("truststore")
    pytest.importorskip("httpx")
    from anora.ai import providers
    monkeypatch.setenv("SSL_CERT_DIR", str(ca[0] / "store"))
    monkeypatch.setenv("HTTPS_PROXY", f"127.0.0.1:{proxy.server_address[1]}")
    p = providers.make({"provider": "openai", "base_url": "https://llm.example.test/v1", "model": "m", "key": None})
    assert p.models() == ["model-a", "model-b"]
    assert proxy.seen == ["CONNECT llm.example.test:443"]
    monkeypatch.setenv("HTTPS_PROXY", "ftp://127.0.0.1:1")      # a scheme httpx cannot use: a ProviderError, no crash
    with pytest.raises(providers.ProviderError, match="could not reach"):
        p.models()


def test_ai_connector_refuses_a_ca_the_store_does_not_hold(proxy, monkeypatch):
    pytest.importorskip("httpx")
    from anora.ai import providers
    monkeypatch.setenv("HTTPS_PROXY", f"http://127.0.0.1:{proxy.server_address[1]}")
    p = providers.make({"provider": "openai", "base_url": "https://llm.example.test/v1", "model": "m", "key": None})
    with pytest.raises(providers.ProviderError, match="could not reach"):
        p.models()
    assert proxy.seen == ["CONNECT llm.example.test:443"]
