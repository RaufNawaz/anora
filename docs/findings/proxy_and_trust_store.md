# The OS proxy settings, PAC included, and the OS trust store (PLAN_1_0 0.3)

*Anora's own requests (`src/anora/fetch.py` through requests, the AI connector `src/anora/ai/providers.py` through
httpx) now take their proxy and their certificate store from the operating system, through
`src/anora/netsettings.py`. Every request, the PAC file's own fetch included, is still a line of the network ledger.
Everything below was run in the Linux sandbox on 26 December 2026; nothing was run on Windows or macOS.*

## The choices

**Trust store: `truststore` 0.10.5** (MIT, pure Python, no dependencies; maintained by Seth Larson, a CPython and
urllib3 core developer; it is what pip itself uses for `--use-feature=truststore` and uv's `--system-certs` does the
same in Rust). It checks a certificate with the OS's own verifier: CryptoAPI on Windows, the Security framework on
macOS, OpenSSL's default paths on Linux (`SSL_CERT_FILE`, `SSL_CERT_DIR`, else the distribution's bundle). So a
company's TLS-inspecting proxy, whose root IT puts in the Windows store, is trusted without Anora knowing it. It is
a core dependency (`dependencies` in `pyproject.toml`). It is not injected into `ssl` process-wide
(`truststore.inject_into_ssl()`): requests gets it through its own adapter (`netsettings.session()`, which also stops
requests adding certifi's bundle to the context), httpx through `verify=`. `REQUESTS_CA_BUNDLE` and `CURL_CA_BUNDLE`
are still read, now in addition to the OS store rather than in place of it.

**PAC: `pypac` 0.19.0** (Apache-2.0; release of 7 August 2026, so maintained). pypac is pure Python, but a PAC file is
JavaScript and needs a JavaScript engine: pypac uses `dukpy` 0.6.0 (MIT; a compiled extension, the QuickJS engine
since 0.6.0) with wheels for CPython 3.10 to 3.14 on Windows (win32, amd64), macOS (x86_64, arm64) and Linux
(manylinux and musllinux, x86_64 and aarch64), 2.5 to 4.3 MB each. No pure-Python JavaScript engine is usable:
`js2py`, the only one, has had no release since November 2022 (0.74), and in the sandbox its first evaluation under
Python 3.13 failed in its bytecode rewriting. Writing a minimal PAC evaluator was considered and refused: a PAC file
is arbitrary JavaScript (companies' files run to hundreds of lines with `shExpMatch`, `isInNet`, `dnsResolve`, nested
`if`s and helper functions), so "minimal" would mean writing a JavaScript interpreter, and a wrong answer silently
sends a request to the wrong place. pypac also reads the PAC address from the OS (Windows registry `AutoConfigURL`,
policies first; macOS `SCDynamicStoreCopyProxies` through `pyobjc-framework-SystemConfiguration`, its macOS-only
dependency). Only that part of pypac and its `PACFile` are used: its `PACSession` is not, because it fetches the PAC
file and searches WPAD with requests of its own that would not be ledger lines. pypac goes in the `geo` and `server`
extras (it needs requests, which `geo` holds).

`uv lock` added dukpy, publicsuffixlist, pypac, truststore and (macOS only) pyobjc-core, pyobjc-framework-cocoa and
pyobjc-framework-systemconfiguration; no locked package changed version.

## The order a proxy is chosen in

1. A host on this machine (localhost, 127.0.0.0/8, ::1) is direct (a model served locally, CI's fake AI).
2. `HTTP_PROXY`, `HTTPS_PROXY`, `ALL_PROXY` (either case). `NO_PROXY` excludes a host from any proxy, the OS's too.
3. The OS's automatic configuration script: fetched directly once and kept ten minutes (a failure too, so a PAC host
   that is down costs one ledger line, not one a request); a `file://` address or a path is read from disk. The first
   answer of `FindProxyForURL` Anora can use is taken: `DIRECT`, `PROXY h:p`, `HTTPS h:p`; `SOCKS` is passed over.
4. The OS's own proxy fields (Windows "Use a proxy server", macOS web proxies) as `urllib.request.getproxies()` reads
   them, with their exceptions. This is the order WinINet uses (script before manual proxy).

## What was checked (tests/unit/test_netsettings.py, 14 tests)

A forwarding proxy in the test maps every host to a local origin, so `*.example.test` resolves only through it; the
HTTPS origin's certificate is signed by a CA the test makes with `openssl`.

- `fetch.download` of `https://secure.example.test/...` with `HTTPS_PROXY` pointing at the proxy and the CA in an
  OpenSSL hashed store folder named by `SSL_CERT_DIR` (the path truststore reads the Linux system store by): the file
  arrives, the proxy saw `CONNECT secure.example.test:443`, one ledger line with the host, status and bytes.
- The same without the CA anywhere: refused with "could not check the certificate of secure.example.test", an
  `SSLError` ledger line; `SSL_CERT_FILE` and `REQUESTS_CA_BUNDLE` naming the CA each make it pass.
- A PAC file served on 127.0.0.1 (the OS lookup replaced by its address) selecting the proxy for `.example.test`: an
  HTTPS and a plain HTTP download both go through it; the ledger holds the PAC fetch, then both downloads.
- The PAC's answers in order (`HTTPS` proxy, `SOCKS` skipped for the next entry, `DIRECT`); a PAC on disk asks no host;
  a PAC host that does not answer is one ledger line, a warning, and direct requests after it.
- The AI connector (`providers.make(...).models()`) through the PAC's proxy, the CA trusted only through the store; and
  refused when the store does not hold it.
- A real request through the sandbox's own TLS-inspecting proxy (`HTTPS_PROXY` and its CA in `SSL_CERT_FILE`) to
  api.github.com: the TLS handshake succeeded through truststore (GitHub answered 403 to an unauthenticated lookup).

## Left (needs the Windows laptop or the Mac)

- The plan's check proper: on the Windows laptop, a fetch through a local proxy whose CA is imported into the
  Windows certificate store (certmgr, "Trusted Root Certification Authorities", current user) and nowhere else, once
  with "Use a proxy server" and once with "Use setup script" naming a PAC file (served locally and as a `C:\` path).
  The test above runs on Windows only if `openssl` is on PATH, and there it does not touch the Windows store.
- The same on the Mac, with the CA in the login keychain and "Automatic proxy configuration" set.
- Not handled, each a known gap: "Automatically detect settings" (WPAD; deliberately: it asks hosts derived from the
  network's name); a proxy that asks for NTLM or Kerberos (HTTP 407; only `user:pass@` in a proxy URL works);
  SOCKS answers; a Linux desktop's own proxy settings (GNOME, KDE); the PAC's `dnsResolve` and `isInNet` resolve names
  through the OS, which is DNS, not an HTTP request, and so not a ledger line; a redirect to another host keeps the
  proxy chosen for the first.
