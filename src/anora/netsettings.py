"""The OS proxy settings, PAC included, and the OS trust store, for the requests Anora's own process makes (PLAN_1_0
0.3): anora.fetch (requests) and the AI connector (anora.ai.providers, httpx). docs/findings/proxy_and_trust_store.md
says why these libraries and what is left for the Windows laptop.

Which proxy a request goes through (`proxy_for`), first answer wins:

1. A host on this machine (localhost, 127.0.0.0/8, ::1) goes direct: a model served on this machine is not reached
   through a proxy, whatever a PAC file says.
2. HTTP_PROXY, HTTPS_PROXY and ALL_PROXY (lower case too): set by hand, they override the OS (host:port is read as
   http://host:port). A host NO_PROXY names, or an address in a range it names (10.0.0.0/8), goes direct, whether the
   proxy would come from these variables or from the OS.
3. The OS's automatic configuration script (a PAC file): on Windows the "Use setup script" address in the registry
   (AutoConfigURL), on macOS the "Automatic proxy configuration" URL, both read by pypac. The file is fetched once
   (a ledger line; a file:// address or a path is read from disk and asks no host) and kept ten minutes; its
   FindProxyForURL runs in pypac's JavaScript engine (dukpy), and its first answer Anora can use is taken: DIRECT, or
   PROXY / HTTPS host:port. A SOCKS answer is passed over (neither client here speaks SOCKS without an extra package).
   A PAC file that cannot be fetched or read is a warning in the app log, and the request goes on to 4.
4. The OS's own proxy fields (Windows' "Use a proxy server", macOS' web proxies), as Python's urllib reads them, with
   their exceptions.

Not done: the "Automatically detect settings" search (WPAD) asks hosts derived from the network's domain for a PAC
file, so it is left out; a Linux desktop's proxy settings (GNOME, KDE) are not read, only the variables of 2.

The trust store (`ssl_context`): truststore's SSLContext, which checks a certificate with the OS's own verifier
(Windows' CryptoAPI, macOS' Security framework, OpenSSL's default paths on Linux, where SSL_CERT_FILE and SSL_CERT_DIR
name them), so a certificate a company's TLS-inspecting proxy presents is trusted when the OS trusts its root. A CA
file named in REQUESTS_CA_BUNDLE or CURL_CA_BUNDLE is trusted as well, as requests trusted it before. Without
truststore installed, Python's default context.
"""
from __future__ import annotations

import ipaddress
import logging
import os
import ssl
import sys
import threading
import time
import urllib.request
from pathlib import Path
from urllib.parse import urlsplit

from anora import ledger

log = logging.getLogger(__name__)

PAC_KEEP_S = 600               # a PAC file (or the failure to get one) is kept this long
PAC_MAX_BYTES = 1 << 20
PAC_TIMEOUT_S = (5, 15)
PAC_ACTION = "the proxy settings: the PAC file (anora.netsettings)"

_pac_cache: dict[str, tuple[float, object | None]] = {}
_pac_lock = threading.Lock()   # dukpy's interpreter is used by one thread at a time


def ssl_context() -> ssl.SSLContext:
    """A client context that trusts the OS's certificate store (truststore), and the CA files named in
    REQUESTS_CA_BUNDLE or CURL_CA_BUNDLE."""
    try:
        import truststore
        ctx = truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    except ImportError:
        log.debug("truststore is not installed; Python's default certificate store is used")
        ctx = ssl.create_default_context()
    for var in ("REQUESTS_CA_BUNDLE", "CURL_CA_BUNDLE"):
        extra = os.environ.get(var)
        if extra and Path(extra).is_file():
            ctx.load_verify_locations(cafile=extra)
        elif extra and Path(extra).is_dir():
            ctx.load_verify_locations(capath=extra)
    return ctx


def _on_this_machine(host: str) -> bool:
    """True for localhost and a loopback address."""
    if host == "localhost" or host.endswith(".localhost"):
        return True
    try:
        return ipaddress.ip_address(host.strip("[]")).is_loopback
    except ValueError:
        return False


def _in_ranges(host: str, no_proxy: str) -> bool:
    """True when host is an IP address inside a range NO_PROXY names (10.0.0.0/8), as requests matched it before;
    urllib's own test reads names only."""
    try:
        ip = ipaddress.ip_address(host.strip("[]"))
    except ValueError:
        return False
    for entry in no_proxy.replace(" ", "").split(","):
        try:
            if "/" in entry and ip in ipaddress.ip_network(entry, strict=False):
                return True
        except ValueError:
            continue
    return False


def os_pac_url() -> str | None:
    """The PAC file's address in the OS's settings (Windows registry, macOS preferences), or None."""
    try:
        from pypac import os_settings
        if sys.platform == "win32":
            return os_settings.autoconfig_url_from_registry() or None
        if sys.platform == "darwin":
            return os_settings.autoconfig_url_from_preferences() or None
    except Exception as e:          # noqa: BLE001 (pypac missing, a registry or preferences read failing)
        log.warning("could not read the OS's proxy settings for a PAC file: %s", type(e).__name__)
    return None


def os_proxies() -> tuple[dict[str, str], object]:
    """The OS's own proxy fields ({scheme: proxy URL}) and a test for the hosts they exclude; none on Linux, where
    they are the variables proxy_for has already read."""
    if sys.platform not in ("win32", "darwin"):
        return {}, lambda host: False
    try:
        return urllib.request.getproxies(), urllib.request.proxy_bypass
    except Exception as e:          # noqa: BLE001
        log.warning("could not read the OS's proxy settings: %s", type(e).__name__)
        return {}, lambda host: False


def _pac_text(url: str) -> str:
    """The PAC file's JavaScript: read from disk for a file:// address or a path, else fetched directly (a ledger
    line); OSError or a requests error when it cannot be had."""
    if url.lower().startswith("file:") or "://" not in url:
        if url.lower().startswith("file:"):
            from pypac.os_settings import file_url_to_local_path
            url = file_url_to_local_path(url) if sys.platform == "win32" else urllib.request.url2pathname(
                urlsplit(url).path)
        return Path(url).read_text(encoding="utf-8", errors="replace")[:PAC_MAX_BYTES]
    import requests
    with session() as s:
        try:
            r = s.get(url, timeout=PAC_TIMEOUT_S, proxies={"http": None, "https": None}, allow_redirects=True)
        except requests.exceptions.RequestException as e:
            ledger.request("GET", url, PAC_ACTION, error=type(e).__name__)
            raise
        ledger.request("GET", url, PAC_ACTION, status=r.status_code, sent=0, received=len(r.content))
        r.raise_for_status()
        return r.content[:PAC_MAX_BYTES].decode("utf-8", errors="replace")


def _pac() -> object | None:
    """The OS's PAC file as pypac's PACFile, kept PAC_KEEP_S seconds; None when there is none or it cannot be had."""
    url = os_pac_url()
    if not url:
        return None
    hit = _pac_cache.get(url)
    if hit is not None and time.monotonic() - hit[0] < PAC_KEEP_S:
        return hit[1]
    pac = None
    try:
        from pypac.parser import PACFile
        with _pac_lock:
            pac = PACFile(_pac_text(url))
    except ImportError:
        log.warning("the OS names a PAC file, but pypac is not installed: requests go without it")
    except Exception as e:          # noqa: BLE001 (no answer, an error status, JavaScript that does not run)
        log.warning("could not use the PAC file the OS names (host %s): %s; requests go without it",
                    ledger.host_of(url) or "on disk", type(e).__name__)
    _pac_cache[url] = (time.monotonic(), pac)
    return pac


def _from_pac(pac, url: str, host: str) -> tuple[bool, str | None]:
    """(answered, proxy): the first answer of FindProxyForURL Anora can use; (False, None) when none is usable."""
    from pypac.parser import parse_pac_value
    try:
        with _pac_lock:
            value = pac.find_proxy_for_url(url, host)
    except Exception as e:          # noqa: BLE001
        log.warning("the PAC file's FindProxyForURL failed: %s", type(e).__name__)
        return False, None
    for entry in parse_pac_value(str(value or "")):
        if entry == "DIRECT":
            return True, None
        if entry.startswith(("http://", "https://")):
            return True, entry
    return False, None


def proxy_for(url: str) -> str | None:
    """The proxy URL a request to url goes through, or None for direct (see the module's docstring)."""
    parts = urlsplit(url)
    host, scheme = (parts.hostname or "").lower(), parts.scheme.lower()
    if not host or _on_this_machine(host):
        return None
    env = urllib.request.getproxies_environment()
    if env.get("no") and (urllib.request.proxy_bypass_environment(host, env) or _in_ranges(host, env["no"])):
        return None
    if env.get(scheme) or env.get("all"):
        chosen = env.get(scheme) or env.get("all")
        return chosen if "://" in chosen else f"http://{chosen}"     # host:port is http://, as requests and httpx read it
    pac = _pac()
    if pac is not None:
        answered, proxy = _from_pac(pac, url, host)
        if answered:
            return proxy
    fields, bypass = os_proxies()
    if fields.get(scheme) and not bypass(host):
        return fields[scheme]
    return None


def session():
    """A requests Session whose HTTPS connections, a proxy's included, are checked by ssl_context() alone, and which
    reads no variable itself (the caller passes proxy_for's answer)."""
    import requests
    from requests.adapters import HTTPAdapter

    ctx = ssl_context()

    class Adapter(HTTPAdapter):
        def init_poolmanager(self, *args, **kwargs):
            kwargs["ssl_context"] = ctx
            return super().init_poolmanager(*args, **kwargs)

        def proxy_manager_for(self, proxy, **kwargs):
            kwargs["ssl_context"] = ctx
            kwargs.setdefault("proxy_ssl_context", ctx)
            return super().proxy_manager_for(proxy, **kwargs)

        def cert_verify(self, conn, url, verify, cert):
            """Require a certificate, checked by ctx: no CA file of requests' own (certifi) is added to it."""
            super().cert_verify(conn, url, verify, cert)
            conn.ca_certs = conn.ca_cert_dir = None

    s = requests.Session()
    s.trust_env = False
    s.mount("https://", Adapter())
    s.mount("http://", Adapter())
    return s
