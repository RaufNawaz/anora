#!/usr/bin/env python3
"""Every third-party component Anora ships, and its licence (PLAN_1_0 decision 9, LICPREP; docs/findings/licences.md).

Decision 9 (Rauf, 27 December 2026): private now, open source on GitHub later, perhaps a paid edition after; the
licence is chosen when the repository opens, and no dependency may forbid either route. This reads what any route
needs, without choosing one:

  inventory   read every lockfile (uv.lock; web/package-lock.json; desktop/package-lock.json;
              desktop/src-tauri/Cargo.lock), the native libraries inside the installed wheels, python-build-standalone's
              PYTHON.json and the bundled data and fonts; take each one's licence from installed metadata, the lockfile
              or (with --network) the registry; class it; write tools/release/licences.json (committed).
  check       offline, for CI (tests/unit/test_licences.py runs it): every lockfile entry is in the inventory at
              each version it is locked at, and every strong-copyleft or unknown component is in
              tools/release/licence_allowlist.toml with a reason.
  notices     THIRD_PARTY_NOTICES.txt (each licence text the licence asks for) and a CycloneDX 1.5 SBOM
              (sbom.cdx.json) for the wheel or the desktop bundle, into build/licences/<target>/ (gitignored: a
              build artefact, made from exactly what goes into that installer).

A licence is never guessed: where the metadata is missing or ambiguous the component is "unknown" and its `source`
says what was checked. Standard library only, so CI runs `check` before anything is installed.
"""
from __future__ import annotations

import argparse
import fnmatch
import hashlib
import importlib.metadata
import json
import re
import subprocess
import sys
import tomllib
import urllib.request
import uuid
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
INVENTORY = Path("tools/release/licences.json")
ALLOWLIST = Path("tools/release/licence_allowlist.toml")
HAND_NOTICES = Path("THIRD_PARTY_NOTICES.md")       # the data and the manual's theme, written by hand
LOCKS = {"uv.lock": "pypi", "web/package-lock.json": "npm", "desktop/package-lock.json": "npm",
         "desktop/src-tauri/Cargo.lock": "cargo"}
SHIPPED_EXTRAS = ("geo", "server")                  # what the desktop sidecar and the release's constraints install
TARGETS = ("wheel", "desktop")
LEFT_OUT = {"_dbm": "desktop/scripts/build_sidecar.sh deletes it (Berkeley DB, Sleepycat)"}   # never in the sidecar
CLASSES = ("permissive", "weak", "strong", "unknown")    # weak: LGPL, MPL, EPL, OFL; strong: GPL, AGPL, Sleepycat

# ---- licences and their classes ------------------------------------------------------------------------------------
PERMISSIVE = {"MIT", "MIT-0", "BSD-2-Clause", "BSD-3-Clause", "BSD-3-Clause-Open-MPI", "0BSD", "ISC", "Apache-2.0",
              "Zlib", "Unlicense", "CC0-1.0", "PSF-2.0", "Python-2.0", "CNRI-Python", "Unicode-3.0",
              "Unicode-DFS-2016", "BSL-1.0", "X11", "TCL", "FTL", "bzip2-1.0.6", "curl", "libpng-2.0", "libtiff",
              "IJG", "CC-BY-3.0", "CC-BY-4.0", "blessing", "HPND", "BlueOak-1.0.0", "LicenseRef-public-domain"}
WEAK = {"LGPL-2.0-only", "LGPL-2.0-or-later", "LGPL-2.1-only", "LGPL-2.1-or-later", "LGPL-3.0-only",
        "LGPL-3.0-or-later", "LGPL-2.1", "LGPL-3.0", "LGPL-2.0+", "LGPL-2.1+", "LGPL-3.0+", "MPL-1.1", "MPL-2.0",
        "EPL-1.0", "EPL-2.0", "CDDL-1.0", "CDDL-1.1", "OFL-1.1", "OFL-1.1-RFN", "OFL-1.1-no-RFN",
        "LicenseRef-LGPL-version-not-stated"}
STRONG = {"GPL-2.0-only", "GPL-2.0-or-later", "GPL-3.0-only", "GPL-3.0-or-later", "GPL-2.0", "GPL-3.0", "GPL-2.0+",
          "GPL-3.0+", "AGPL-3.0-only", "AGPL-3.0-or-later", "AGPL-3.0", "Sleepycat", "EUPL-1.2", "OSL-3.0",
          "CC-BY-SA-4.0", "SSPL-1.0", "LicenseRef-GPL-version-not-stated"}
LINKING_EXCEPTIONS = {"GCC-exception-3.1", "Classpath-exception-2.0", "LLVM-exception", "Autoconf-exception-3.0",
                      "Bison-exception-2.2"}         # each lets code that only links or is compiled by it go free
NO_TEXT_NEEDED = {"0BSD", "MIT-0", "Unlicense", "CC0-1.0", "LicenseRef-public-domain", "blessing"}
CANON = {x.lower(): x for x in PERMISSIVE | WEAK | STRONG}
ALIASES = {   # exact strings seen in metadata, each naming one licence without doubt
    "apache 2.0": "Apache-2.0", "apache-2": "Apache-2.0", "apache license 2.0": "Apache-2.0",
    "apache license, version 2.0": "Apache-2.0", "apache software license": "Apache-2.0", "asl 2": "Apache-2.0",
    "mit license": "MIT", "the mit license": "MIT", "bsd-3": "BSD-3-Clause", "3-clause bsd": "BSD-3-Clause",
    "new bsd": "BSD-3-Clause", "new bsd license": "BSD-3-Clause", "bsd 3-clause": "BSD-3-Clause",
    "2-clause bsd": "BSD-2-Clause", "bsd-2": "BSD-2-Clause", "simplified bsd": "BSD-2-Clause",
    "bsd 2-clause": "BSD-2-Clause", "mpl 2.0": "MPL-2.0", "mozilla public license 2.0": "MPL-2.0",
    "isc license": "ISC", "psf": "PSF-2.0", "psf license": "PSF-2.0", "the unlicense": "Unlicense",
    "public domain": "LicenseRef-public-domain", "lgplv2.1": "LGPL-2.1", "lgplv3": "LGPL-3.0", "gplv2": "GPL-2.0",
    "gplv3": "GPL-3.0", "zlib/libpng": "Zlib"}
CLASSIFIERS = {
    "MIT License": "MIT", "Apache Software License": "Apache-2.0", "ISC License (ISCL)": "ISC",
    "Mozilla Public License 2.0 (MPL 2.0)": "MPL-2.0", "Python Software Foundation License": "PSF-2.0",
    "The Unlicense (Unlicense)": "Unlicense", "zlib/libpng License": "Zlib", "Public Domain": "LicenseRef-public-domain",
    "GNU General Public License v2 (GPLv2)": "GPL-2.0-only", "GNU General Public License v3 (GPLv3)": "GPL-3.0-only",
    "GNU General Public License v2 or later (GPLv2+)": "GPL-2.0-or-later",
    "GNU General Public License v3 or later (GPLv3+)": "GPL-3.0-or-later",
    "GNU General Public License (GPL)": "LicenseRef-GPL-version-not-stated",
    "GNU Lesser General Public License v2 (LGPLv2)": "LGPL-2.0-only",
    "GNU Lesser General Public License v2 or later (LGPLv2+)": "LGPL-2.0-or-later",
    "GNU Lesser General Public License v3 (LGPLv3)": "LGPL-3.0-only",
    "GNU Lesser General Public License v3 or later (LGPLv3+)": "LGPL-3.0-or-later",
    "GNU Library or Lesser General Public License (LGPL)": "LicenseRef-LGPL-version-not-stated",
    "GNU Affero General Public License v3": "AGPL-3.0-only",
    "GNU Affero General Public License v3 or later (AGPLv3+)": "AGPL-3.0-or-later"}
# A licence text is read only when one family's own words are in it and no other family's (a wheel's licence file often
# carries a bundled library's GPL text after its own BSD one: that file is not read as either).
TEXTS = [
    ("Apache-2.0", ("Apache License", "Version 2.0, January 2004")),
    ("MPL-2.0", ("Mozilla Public License Version 2.0",)),
    ("MPL-2.0", ("Mozilla Public License, version 2.0",)),
    ("AGPL-3.0", ("GNU AFFERO GENERAL PUBLIC LICENSE",)),
    ("LGPL", ("GNU LESSER GENERAL PUBLIC LICENSE",)),
    ("LGPL", ("GNU LIBRARY GENERAL PUBLIC LICENSE",)),
    ("GPL", ("GNU GENERAL PUBLIC LICENSE",)),
    ("ISC", ("Permission to use, copy, modify, and/or distribute this software for any purpose with or without fee",)),
    ("MIT", ("Permission is hereby granted, free of charge, to any person obtaining a copy",)),
    ("BSD", ("Redistribution and use in source and binary forms",)),
]


def _leaf(tok: str) -> str:
    return CANON.get(tok.lower(), ALIASES.get(tok.lower(), tok))


def _tokens(expr: str) -> list[str]:
    expr = re.sub(r"\s*/\s*", " OR ", expr)            # Cargo's old "MIT/Apache-2.0" means either
    return re.findall(r"\(|\)|[^\s()]+", expr)


def spdx(expr: str) -> str:
    """An expression in SPDX's own spelling: Cargo's "/" as OR, the aliases as their ids."""
    alias = ALIASES.get(expr.strip().lower())
    if alias:
        return alias
    out = " ".join(t if t in ("(", ")", "AND", "OR", "WITH") else _leaf(t) for t in _tokens(expr))
    return out.replace("( ", "(").replace(" )", ")")


def classify(expr: str | None) -> tuple[str, str]:
    """The class of an SPDX expression and the licence Anora would take under it: for A OR B the better choice, for
    A AND B both (the worse class). Unknown for anything not in the tables, or an expression that does not parse."""
    if not expr or not expr.strip():
        return "unknown", ""
    alias = ALIASES.get(expr.strip().lower())
    toks = [alias] if alias else _tokens(expr)
    pos = 0

    def peek():
        return toks[pos] if pos < len(toks) else None

    def take():
        nonlocal pos
        pos += 1
        return toks[pos - 1]

    def factor() -> tuple[int, str]:
        t = take() if peek() else None
        if t is None or t in (")", "AND", "OR", "WITH"):
            raise ValueError(expr)
        if t == "(":
            r = alt()
            if peek() != ")":
                raise ValueError(expr)
            take()
            return r
        lid = _leaf(t)
        rank = (0 if lid in PERMISSIVE else 1 if lid in WEAK else 2 if lid in STRONG else 3)
        if peek() == "WITH":
            take()
            exc = take() if peek() else ""
            if exc not in LINKING_EXCEPTIONS:
                return 3, f"{lid} WITH {exc}"
            rank = 1 if rank == 2 else rank
            return rank, f"{lid} WITH {exc}"
        return rank, lid

    def conj() -> tuple[int, str]:
        parts = [factor()]
        while peek() == "AND":
            take()
            parts.append(factor())
        return max(p[0] for p in parts), " AND ".join(p[1] if " OR " not in p[1] else f"({p[1]})" for p in parts)

    def alt() -> tuple[int, str]:
        parts = [conj()]
        while peek() == "OR":
            take()
            parts.append(conj())
        best = min(parts, key=lambda p: p[0])
        return best

    try:
        rank, chosen = alt()
        if pos != len(toks):
            raise ValueError(expr)
    except (ValueError, IndexError):
        return "unknown", expr.strip()
    return CLASSES[rank], chosen


def own_text(text: str) -> str:
    """A licence text without the "Name/Files/License" blocks of the libraries a wheel bundles (each block carries
    that library's licence text, which is the library's, not the package's)."""
    parts = re.split(r"\n\s*\n(?=Name: )", re.sub(r"(?m)^[ \t]+", "", text))     # a License field's lines are indented
    return "\n\n".join(p for p in parts if not native_chunks([("", p)]))


def text_licence(text: str) -> str | None:
    """The licence a text is, by the family's own words; None when no family or more than one is found anywhere in
    it, once the bundled libraries' blocks are left out."""
    flat = " ".join(own_text(text).split())         # a licence's words, whatever its line breaks
    fams = {fam for fam, needles in TEXTS if all(n.lower() in flat.lower() for n in needles)}
    head = flat[:6000]                              # which BSD: read from the licence's own opening
    if "LGPL" in fams or "AGPL-3.0" in fams:
        fams.discard("GPL")
    if len(fams) != 1:
        return None
    fam = fams.pop()
    if fam == "BSD":
        if "advertising materials" in head.lower():
            return None
        return "BSD-3-Clause" if re.search(r"endorse or promote", head, re.IGNORECASE) else "BSD-2-Clause"
    return None if fam in ("GPL", "LGPL") else fam        # a GPL text alone does not say which version or "or later"


def python_licence(meta, files: list[tuple[str, str]]) -> tuple[str | None, str]:
    """A distribution's licence from its metadata (License-Expression, the License field, the classifiers, then its
    licence files), and where it was read; (None, what was checked) when none says it plainly."""
    if meta.get("License-Expression"):
        return meta["License-Expression"].strip(), "License-Expression"
    field = (meta.get("License") or "").strip()
    if field and "\n" not in field and len(field) <= 100 and classify(field)[0] != "unknown":
        return classify(field)[1] if ALIASES.get(field.lower()) else field, "License field"
    if len(field) > 100 and (t := text_licence(field)):
        return t, "License field (its text)"
    found = [CLASSIFIERS.get(c.split(" :: ")[-1]) for c in (meta.get_all("Classifier") or [])
             if c.startswith("License :: ")]
    if found and all(found):
        return " AND ".join(sorted(set(found))), "classifier"
    for name, text in files:
        if t := text_licence(text):
            return t, f"licence file {name}"
    return None, "checked: License-Expression, License field, classifiers, licence files; none states it plainly"


# ---- reading the locks ---------------------------------------------------------------------------------------------
def norm(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def uv_packages(lock: Path) -> dict[str, tuple[list[str], bool]]:
    """Each package in uv.lock: (its versions, whether the desktop bundle ships it: the base, the geo and server
    extras and everything they bring, on every platform's markers)."""
    pkgs: dict[str, list[dict]] = {}
    for p in tomllib.loads(lock.read_text(encoding="utf-8")).get("package", []):
        pkgs.setdefault(norm(p["name"]), []).append(p)
    root = next(p for ps in pkgs.values() for p in ps if p.get("source", {}).get("editable") == ".")
    shipped: set[str] = set()
    todo = [(d["name"], tuple(d.get("extra", ()))) for d in root.get("dependencies", [])]
    for extra in SHIPPED_EXTRAS:
        todo += [(d["name"], tuple(d.get("extra", ()))) for d in root.get("optional-dependencies", {}).get(extra, [])]
    seen = set()
    while todo:
        name, extras = todo.pop()
        if (norm(name), extras) in seen:
            continue
        seen.add((norm(name), extras))
        shipped.add(norm(name))
        for p in pkgs.get(norm(name), []):
            deps = list(p.get("dependencies", []))
            for e in extras:
                deps += p.get("optional-dependencies", {}).get(e, [])
            todo += [(d["name"], tuple(d.get("extra", ()))) for d in deps]
    rootname = norm(root["name"])
    return {n: (sorted({p.get("version", "") for p in ps}), n in shipped)
            for n, ps in sorted(pkgs.items()) if n != rootname}


def npm_packages(lock: Path) -> dict[str, tuple[list[str], bool, str | None, list[str]]]:
    """Each package in an npm lockfile: (versions, shipped (not dev), the licence the lock records, its paths)."""
    out: dict[str, tuple[list[str], bool, str | None, list[str]]] = {}
    for path, v in json.loads(lock.read_text(encoding="utf-8")).get("packages", {}).items():
        if not path or v.get("link"):
            continue
        name = v.get("name") or path.rsplit("node_modules/", 1)[-1]
        lic = v.get("license") if isinstance(v.get("license"), str) else None
        vers, ships, old, paths = out.get(name, ([], False, None, []))
        both = sorted({x for x in (old, lic) if x})
        out[name] = (sorted(set(vers) | {v.get("version", "")}), ships or not v.get("dev"), all_of(both),
                     sorted(paths + [path]))
    return dict(sorted(out.items()))


def all_of(licences: list[str]) -> str | None:
    """Several versions of one package, each shipped: every licence among them applies."""
    if len(licences) <= 1:
        return licences[0] if licences else None
    return " AND ".join(x if not re.search(r" (OR|AND|WITH) ", x) or _wrapped(x) else f"({x})" for x in licences)


def _wrapped(expr: str) -> bool:
    """Whether one pair of parentheses holds the whole expression ("(A OR B)", not "(A) OR (B)")."""
    depth = 0
    for i, ch in enumerate(expr):
        depth += (ch == "(") - (ch == ")")
        if depth == 0:
            return i == len(expr) - 1 and expr.startswith("(")
    return False


def cargo_lock(lock: Path) -> dict[str, list[str]]:
    pkgs: dict[str, set[str]] = {}
    for p in tomllib.loads(lock.read_text(encoding="utf-8")).get("package", []):
        if "source" in p:                                  # the shell itself has no source
            pkgs.setdefault(p["name"], set()).add(p["version"])
    return {n: sorted(v) for n, v in sorted(pkgs.items())}


def lock_names(root: Path) -> dict[tuple[str, str], list[str]]:
    """Every (ecosystem, name) in the four lockfiles, with its versions."""
    out: dict[tuple[str, str], list[str]] = {}
    for rel, eco in LOCKS.items():
        f = root / rel
        if not f.exists():
            continue
        got = (uv_packages(f) if eco == "pypi" else npm_packages(f) if eco == "npm" else cargo_lock(f))
        for name, v in got.items():
            vers = v if eco == "cargo" else v[0]
            out[(eco, name)] = sorted(set(out.get((eco, name), [])) | set(vers))
    return out


# ---- licence texts and installed metadata ----------------------------------------------------------------------------
TEXT_NAMES = re.compile(r"^(licen[cs]e|copying|notice|copyright|unlicense|thirdpartynotices|third_party_notices)",
                        re.IGNORECASE)


def _read(p: Path) -> str:
    return p.read_text(encoding="utf-8", errors="replace")


def text_files(folder: Path) -> list[tuple[str, str]]:
    if not folder.is_dir():
        return []
    return [(p.name, _read(p)) for p in sorted(folder.iterdir()) if p.is_file() and TEXT_NAMES.match(p.name)]


def dists(site: Path | None) -> dict[str, importlib.metadata.Distribution]:
    if site is None:
        return {}
    return {norm(d.metadata["Name"]): d for d in importlib.metadata.distributions(path=[str(site)])
            if d.metadata["Name"]}


def dist_texts(d: importlib.metadata.Distribution) -> list[tuple[str, str]]:
    base = Path(str(d._path))                               # the .dist-info folder
    named = d.metadata.get_all("License-File") or []
    out = []
    for f in named:
        for cand in (base / "licenses" / f, base / f):
            if cand.is_file():
                out.append((f, _read(cand)))
                break
    return out or text_files(base)


def registry(url: str) -> dict | None:
    try:
        with urllib.request.urlopen(url, timeout=30) as r:
            return json.load(r)
    except (OSError, ValueError):
        return None


def pypi_registry(name: str, version: str) -> tuple[str | None, str]:
    j = registry(f"https://pypi.org/pypi/{name}/{version}/json")
    if j is None:
        return None, f"pypi.org gave nothing for {name} {version}"
    info = j.get("info", {})
    meta = PyPIMeta({"License-Expression": info.get("license_expression"), "License": info.get("license"),
                     "Classifier": info.get("classifiers") or []})
    lic, src = python_licence(meta, [])
    if lic is None:                                  # the metadata is not plain: read the wheel's own licence files
        wheels = sorted((u for u in j.get("urls", []) if u.get("packagetype") == "bdist_wheel"),
                        key=lambda u: (not u["filename"].endswith("-none-any.whl"), u["filename"]))
        if wheels:
            texts = wheel_texts(wheels[0]["url"])
            lic, wsrc = python_licence(PyPIMeta({}), texts)
            if lic:
                return lic, f"pypi.org {wheels[0]['filename']}: {wsrc} (the JSON's {src.removeprefix('checked: ')})"
    return lic, f"pypi.org JSON for {version}: {src}"


def wheel_texts(url: str) -> list[tuple[str, str]]:
    """The licence files in a wheel's .dist-info, downloaded once into memory."""
    import io
    import zipfile
    try:
        with urllib.request.urlopen(url, timeout=60) as r:
            z = zipfile.ZipFile(io.BytesIO(r.read()))
    except (OSError, zipfile.BadZipFile):
        return []
    names = [n for n in z.namelist() if ".dist-info/" in n and TEXT_NAMES.match(n.rsplit("/", 1)[-1])]
    return [(n.rsplit("/", 1)[-1], z.read(n).decode("utf-8", "replace")) for n in sorted(names)]


class PyPIMeta(dict):
    def get_all(self, key):
        v = self.get(key)
        return v if isinstance(v, list) else ([v] if v else None)


def component(eco: str, name: str, versions: list[str], licence: str | None, source: str, ships: list[str],
              **extra) -> dict:
    cls, _ = classify(licence)
    return {"ecosystem": eco, "name": name, "versions": versions, "licence": licence, "class": cls,
            "source": source, "ships": sorted(set(ships)), **extra}


def python_components(lock: Path, site: Path | None, network: bool) -> list[dict]:
    installed = dists(site)
    out = []
    for name, (versions, shipped) in uv_packages(lock).items():
        d = installed.get(name)
        ships = ["desktop"] if shipped else ["build"]
        if d is not None and d.version in versions:
            lic, src = python_licence(d.metadata, dist_texts(d))
            src = f"installed metadata: {src}"
        else:
            why = (f"installed {d.version}, the lock has {', '.join(versions)}" if d is not None
                   else "not installed here")
            if network:
                lic, src = pypi_registry(name, versions[-1])
                src = f"{why}; {src}"
            else:
                lic, src = None, f"{why}; registry not consulted (--network not given)"
        out.append(component("pypi", name, versions, lic, src, ships))
    return out


def npm_licence_of(pkg_json: Path, versions: list[str]) -> str | None:
    """An installed package.json's licence; None when it is another version than the lock's (node_modules not
    reinstalled after the lock changed)."""
    try:
        j = json.loads(pkg_json.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if j.get("version") and j["version"] not in versions:
        return None
    lic = j.get("license")
    if isinstance(lic, dict):
        lic = lic.get("type")
    if not lic and isinstance(j.get("licenses"), list):
        types = [x.get("type") for x in j["licenses"] if isinstance(x, dict) and x.get("type")]
        lic = " OR ".join(types) or None
    return lic if isinstance(lic, str) else None


def npm_components(root: Path, network: bool) -> list[dict]:
    merged: dict[str, dict] = {}
    for rel in ("web/package-lock.json", "desktop/package-lock.json"):
        lock = root / rel
        if not lock.exists():
            continue
        folder = lock.parent
        for name, (versions, shipped, locklic, paths) in npm_packages(lock).items():
            ships = (["desktop", "wheel"] if shipped and rel.startswith("web/") else ["build"])
            installed = [npm_licence_of(folder / p / "package.json", versions) for p in paths]
            if installed and all(installed):
                lic, src = all_of(sorted(set(installed))), f"installed package.json ({rel.split('/')[0]}/node_modules)"
            elif locklic:
                lic, src = locklic, f"{rel} (the registry's licence field, recorded by npm)"
            elif network:
                j = registry(f"https://registry.npmjs.org/{name}/{versions[-1]}") or {}
                lic = j.get("license") if isinstance(j.get("license"), str) else None
                src = f"registry.npmjs.org {versions[-1]}" if lic else "not in node_modules, the lock or the registry"
            else:
                lic, src = None, "not in node_modules or the lock; registry not consulted (--network not given)"
            old = merged.get(name)
            if old:
                ships = old["ships"] + ships
                versions = sorted(set(old["versions"]) | set(versions))
                if old["licence"] != lic:              # both apply; one not read makes the whole unknown
                    lic = all_of([old["licence"], lic]) if old["licence"] and lic else None
                    src = f"{old['source']}; {src}"
            merged[name] = component("npm", name, versions, lic, src, ships)
    return list(merged.values())


def cargo_metadata(root: Path) -> dict | None:
    manifest = root / "desktop" / "src-tauri" / "Cargo.toml"
    if not manifest.exists():
        return None
    try:
        r = subprocess.run(["cargo", "metadata", "--format-version", "1", "--locked", "--manifest-path",
                            str(manifest)], capture_output=True, encoding="utf-8", check=True, timeout=600)
    except (OSError, subprocess.SubprocessError):
        return None
    return json.loads(r.stdout)


def cargo_components(meta: dict) -> list[dict]:
    """Every crate in Cargo.lock; shipped when the shell reaches it through normal dependencies (build scripts and
    proc macros run at build time only), on any target."""
    pk = {p["id"]: p for p in meta["packages"]}
    nodes = {n["id"]: n for n in meta["resolve"]["nodes"]}
    root = meta["resolve"]["root"]
    shipped, todo = set(), [root]
    while todo:
        i = todo.pop()
        if i in shipped:
            continue
        shipped.add(i)
        for d in nodes[i]["deps"]:
            if any(k.get("kind") is None for k in d["dep_kinds"]) and pk[d["pkg"]]["targets"][0]["kind"] != [
                    "proc-macro"]:
                todo.append(d["pkg"])
    merged: dict[str, dict] = {}
    for i, p in pk.items():
        if i == root or p.get("source") is None:
            continue
        lic, src = p.get("license"), "cargo metadata (Cargo.toml's license)"
        if not lic and p.get("license_file"):
            f = Path(p["manifest_path"]).parent / p["license_file"]
            lic = text_licence(_read(f)) if f.is_file() else None
            src = f"cargo metadata: license_file {p['license_file']}" + ("" if lic else ", not read as one licence")
        ships = ["desktop"] if i in shipped else ["build"]
        old = merged.get(p["name"])
        if old:
            ships += old["ships"]
            if old["licence"] != lic:
                lic = all_of([old["licence"], lic]) if old["licence"] and lic else None
        versions = sorted(set(old["versions"] if old else []) | {p["version"]})
        merged[p["name"]] = component("cargo", p["name"], versions, lic, src, ships)
    return [merged[k] for k in sorted(merged)]


LIB = re.compile(r"(.+?)(?:-[0-9a-f]{8})*(?:\.so(?:\.\d+)*|(?:\.\d+)*\.dylib|\.dll|\.pyd)$")


def native_chunks(texts: list[tuple[str, str]]) -> list[str]:
    """The "Name: / Files: / License:" blocks, each with its licence text, that a wheel's licence files give for
    the libraries bundled in it."""
    return [chunk for _, text in texts for chunk in re.split(r"\n\s*\n(?=Name: )", text)
            if chunk.lstrip().startswith("Name: ") and re.search(r"^Files:", chunk, re.MULTILINE)
            and re.search(r"^License:", chunk, re.MULTILINE)]


def native_blocks(texts: list[tuple[str, str]]) -> list[tuple[list[str], str]]:
    """Each block as (its file patterns, its licence)."""
    blocks = []
    for chunk in native_chunks(texts):
        files = re.search(r"^Files:\s*(.+)$", chunk, re.MULTILINE).group(1)
        lic = re.search(r"^License:\s*(.+)$", chunk, re.MULTILINE).group(1)
        blocks.append(([Path(p.strip()).name for p in files.split(",") if p.strip()], lic.strip()))
    return blocks


def named_after(d, base: str) -> list[tuple[str, str]]:
    """A wheel's licence files named after one of its libraries: LICENSE_proj for libproj."""
    after = re.compile(rf"licen[cs]e[_.-]{re.escape(base.removeprefix('lib'))}(\.\w+)?", re.IGNORECASE)
    return [(n, t) for n, t in (dist_texts(d) if d else []) if after.fullmatch(n)]


def native_components(site: Path | None) -> list[dict]:
    """Each shared library a wheel bundles (auditwheel's <pkg>.libs, delocate's <pkg>/.dylibs, delvewheel's
    <pkg>.libs), with the licence its wheel's licence files state for it, or unknown."""
    if site is None or not site.is_dir():
        return []
    installed = dists(site)
    folders = sorted(site.glob("*.libs")) + sorted(site.glob("*/.dylibs"))
    out: dict[str, dict] = {}
    for folder in folders:
        owner = folder.name[:-5] if folder.name.endswith(".libs") else folder.parent.name
        d = installed.get(norm(owner))
        blocks = native_blocks(dist_texts(d)) if d else []
        for f in sorted(folder.iterdir()):
            m = LIB.match(f.name)
            if not m:
                continue
            base = m.group(1)
            stripped = re.sub(r"(\.\d+)+$", "", f.name)
            lics = sorted({lic for pats, lic in blocks
                           if any(fnmatch.fnmatch(f.name, p) or fnmatch.fnmatch(stripped, p) for p in pats)})
            lic = " AND ".join(lics) if len(lics) > 1 else (lics[0] if lics else None)
            norm_lic = {"LGPLv2.1": "LGPL-2.1"}.get(lic or "", lic)
            src = f"{owner}'s licence files: a block names {f.name}"
            named = named_after(d, base)
            if norm_lic is None and len(named) == 1 and (norm_lic := text_licence(named[0][1])):
                src = f"{owner}'s licence file {named[0][0]}, named after the library"
            elif norm_lic is None:
                src = f"{owner}'s licence files name no licence for {f.name}; the wheel's metadata does not state it"
            name = f"{owner}/{base}"
            files = sorted(set(out.get(name, {}).get("files", [])) | {f.name})
            out[name] = component("native", name, [d.version] if d else [], norm_lic, src, ["desktop"], files=files,
                                  platform=sys.platform)
    return [out[k] for k in sorted(out)]


def pbs_components(python_json: Path) -> list[dict]:
    """python-build-standalone's own licences (PYTHON.json in its "full" archive): CPython, and each extension
    module with the libraries linked into it."""
    j = json.loads(python_json.read_text(encoding="utf-8"))
    triple, ver = j["target_triple"], j["python_version"]
    src = f"PYTHON.json of python-build-standalone {ver} for {triple}"
    out = [component("pbs", f"cpython ({triple})", [ver], " AND ".join(j.get("licenses") or []) or None, src,
                     ["desktop"], license_paths=[j.get("license_path")])]
    for ext, entries in sorted(j["build_info"]["extensions"].items()):
        for e in entries:
            if e.get("variant", "default") != "default":
                continue
            links = sorted(lk["name"] for lk in e.get("links", []) if not lk.get("system") and not lk.get("framework"))
            lic = " AND ".join(e.get("licenses") or []) or (
                "LicenseRef-public-domain" if e.get("license_public_domain") else None)
            if not lic and not links:
                continue                                   # CPython's own code, under CPython's licence
            out.append(component("pbs", f"{ext} ({triple})", [ver], lic, f"{src}: links {', '.join(links) or '-'}",
                                 ["none"] if ext in LEFT_OUT else ["desktop"],
                                 license_paths=e.get("license_paths") or [],
                                 **({"left_out": LEFT_OUT[ext]} if ext in LEFT_OUT else {})))
    return out


# What no lockfile or package metadata records. Each line says where its licence is stated.
ASSETS = [
    ("natural-earth-basemap", "5.1.2", "LicenseRef-public-domain", ["desktop", "wheel"],
     "web/public/basemap/SOURCE.md and naturalearthdata.com/about/terms-of-use (THIRD_PARTY_NOTICES.md)"),
    ("mkdocs-theme", "1.6.1", "BSD-2-Clause", ["desktop", "wheel"],
     "MkDocs's built-in theme and search copied into manual/site by mkdocs build (THIRD_PARTY_NOTICES.md)"),
    ("bootstrap+bootswatch (manual)", "5.3.2", "MIT", ["desktop", "wheel"], "THIRD_PARTY_NOTICES.md, the files' headers"),
    ("font-awesome-free (manual)", "6.5.1", "CC-BY-4.0 AND OFL-1.1 AND MIT", ["desktop", "wheel"],
     "THIRD_PARTY_NOTICES.md: icons CC BY 4.0, fonts SIL OFL 1.1, code MIT"),
    ("lunr.js (manual)", "2.3.9", "MIT", ["desktop", "wheel"], "THIRD_PARTY_NOTICES.md, the file's header"),
    ("design-concept fonts (Geist, Geist Mono, Source Serif 4)", "", "OFL-1.1", ["repo"],
     "design/concept-1.0/README.md: embedded as base64 woff2 in design/concept-1.0/index.html; not in the app"),
    ("vcruntime140 (x86_64-pc-windows-msvc)", "", None, ["desktop"],
     ("the file list of python-build-standalone's Windows archive (vcruntime140.dll, vcruntime140_1.dll); "
      "PYTHON.json gives it no licence")),
]


def asset_components() -> list[dict]:
    return [component("asset" if "vcruntime" not in n else "pbs", n, [v] if v else [], lic, src, ships)
            for n, v, lic, ships, src in ASSETS]


def inventory(root: Path, *, site: Path | None, network: bool, cargo: bool, pbs_json: list[Path],
              old: dict | None) -> dict:
    """Every component, read afresh where its source is here; carried from the old inventory where it is not (the
    Cargo metadata without cargo, the PYTHON.json of a target not given, another platform's native libraries, and
    this platform's libraries of a shipped wheel that `site` does not hold, so a bare site never drops them)."""
    comps = python_components(root / "uv.lock", site, network) + npm_components(root, network)
    meta = cargo_metadata(root) if cargo else None
    keep = {"cargo"} if meta is None else set()
    comps += cargo_components(meta) if meta else []
    natives = native_components(site)
    comps += natives
    pbs = [c for p in pbs_json for c in pbs_components(p)]
    comps += pbs
    comps += asset_components()
    before = {(c["ecosystem"], c["name"]): c for c in (old or {}).get("components", [])}
    for i, c in enumerate(comps):            # what only the registry could tell, read before at the same version
        was = before.get((c["ecosystem"], c["name"]))
        if ("registry not consulted" in c["source"] and was and "registry not consulted" not in was["source"]
                and was["versions"] == c["versions"]):
            comps[i] = dict(was, ships=c["ships"])     # where it ships is the lock's, read now
    have = {(c["ecosystem"], c["name"]) for c in comps}
    triples = {_triple(c["name"]) for c in pbs}
    owners = {c["name"].split("/")[0] for c in natives}
    shipped = {c["name"] for c in comps if c["ecosystem"] == "pypi" and "desktop" in c["ships"]}
    for c in (old or {}).get("components", []):
        owner = c["name"].split("/")[0]
        carry = (c["ecosystem"] in keep or (c["ecosystem"] == "pbs" and _triple(c["name"]) not in triples)
                 or (c["ecosystem"] == "native" and (c.get("platform") != sys.platform
                                                     or (owner not in owners and norm(owner) in shipped))))
        if carry and (c["ecosystem"], c["name"]) not in have:
            comps.append(c)
    comps.sort(key=lambda c: (c["ecosystem"], c["name"]))
    return {"about": "Generated by tools/release/licences.py inventory; do not edit (reasons go in "
                     "tools/release/licence_allowlist.toml). docs/findings/licences.md reads it.",
            "components": comps}


def _triple(name: str) -> str:
    return name.rsplit(" (", 1)[-1].rstrip(")") if name.endswith(")") else ""


# ---- the check -----------------------------------------------------------------------------------------------------
def allowlist(root: Path) -> dict[tuple[str, str], str]:
    f = root / ALLOWLIST
    if not f.exists():
        return {}
    return {(a.get("ecosystem", ""), a.get("name", "")): (a.get("reason") or "").strip()
            for a in tomllib.loads(f.read_text(encoding="utf-8")).get("allow", [])}


def check(root: Path) -> tuple[list[str], list[str]]:
    """(problems, notes). Red: a lockfile entry, or a version of one, not in the inventory (its licence was never
    read: `notices` re-reads only the Python packages, so an npm or crate upgrade would otherwise ship unread); a
    strong-copyleft or unknown component not allowlisted, or allowlisted with no reason; an allowlist entry for
    nothing."""
    inv = json.loads((root / INVENTORY).read_text(encoding="utf-8"))
    by = {(c["ecosystem"], c["name"]): c for c in inv["components"]}
    allow = allowlist(root)
    problems, notes = [], []
    locked = lock_names(root)
    npm_lic = {n: v[2] for rel, eco in LOCKS.items() if eco == "npm" and (root / rel).exists()
               for n, v in npm_packages(root / rel).items()}
    for key, versions in sorted(locked.items()):
        c = by.get(key)
        if c is None:
            problems.append(f"{key[0]} {key[1]} {', '.join(versions)}: in a lockfile but not in {INVENTORY}; run "
                            f"`python tools/release/licences.py inventory --network` and read what it found")
        elif new := sorted(set(versions) - set(c["versions"])):
            says = (f" (the lock records {npm_lic.get(key[1]) or 'no licence'}: "
                    f"{classify(npm_lic.get(key[1]))[0]})" if key[0] == "npm" else "")
            problems.append(f"{key[0]} {key[1]} {', '.join(new)}: in a lockfile, but the inventory read only "
                            f"{', '.join(c['versions']) or 'no version'}{says}; the new version's licence was never "
                            f"read: run `python tools/release/licences.py inventory --network` and read what it found")
    for key, c in sorted(by.items()):
        if key[0] in ("pypi", "npm", "cargo") and key not in locked:
            notes.append(f"{key[0]} {key[1]}: in the inventory but in no lockfile now")
        if c["class"] in ("strong", "unknown"):
            if key not in allow:
                problems.append(f"{key[0]} {key[1]}: {c['class']} ({c['licence'] or 'no licence found'}; "
                                f"{c['source']}) and not in {ALLOWLIST}: allowlist it with a reason, or drop it")
            elif not allow[key]:
                problems.append(f"{key[0]} {key[1]}: allowlisted with no reason")
    read_owners = {k[1].split("/")[0] for k in by if k[0] == "native"}
    for key in sorted(set(allow) - set(by)):
        owner = key[1].split("/")[0]
        if key[0] == "native" and owner not in read_owners and ("pypi", norm(owner)) in locked:
            problems.append(f"native {key[1]}: in {ALLOWLIST}, and the inventory holds none of {owner}'s libraries "
                            f"while uv.lock still has {owner}; run `inventory` with --site at a site-packages where "
                            f"the locked wheels are installed (the entry is not stale)")
        else:
            problems.append(f"{key[0]} {key[1]}: in {ALLOWLIST} but not in the inventory; remove the entry")
    for key in sorted(k for k in set(allow) & set(by) if by[k]["class"] not in ("strong", "unknown")):
        notes.append(f"{key[0]} {key[1]}: allowlisted but now {by[key]['class']}; the entry can go")
    return problems, notes


# ---- notices and SBOM ----------------------------------------------------------------------------------------------
def purl(c: dict) -> str:
    v = c["versions"][-1] if c["versions"] else ""
    at = f"@{v}" if v else ""
    if c["ecosystem"] == "npm":
        return f"pkg:npm/{c['name'].replace('@', '%40')}{at}"
    if c["ecosystem"] in ("pypi", "cargo"):
        return f"pkg:{c['ecosystem']}/{c['name']}{at}"
    return f"pkg:generic/{re.sub(r'[^A-Za-z0-9.+_-]+', '-', c['name']).strip('-')}{at}"


def texts_for(c: dict, root: Path, installed: dict, cargo_dirs: dict, pbs_licences: Path | None) -> list[tuple[str, str]]:
    eco = c["ecosystem"]
    if eco == "pypi" and c["name"] in installed:
        d = installed[c["name"]]
        texts = dist_texts(d)
        field = (d.metadata.get("License") or "").strip()
        return texts or ([("License field", field)] if len(field) > 100 else [])
    if eco == "npm":
        lock = json.loads((root / "web" / "package-lock.json").read_text(encoding="utf-8"))
        paths = [p for p, v in lock.get("packages", {}).items()
                 if p and (v.get("name") or p.rsplit("node_modules/", 1)[-1]) == c["name"]]
        return [t for p in sorted(paths) for t in text_files(root / "web" / p)][:6]
    if eco == "cargo":
        return [t for d in cargo_dirs.get(c["name"], []) for t in text_files(d)]
    if eco == "native" and (d := installed.get(norm(c["name"].split("/")[0]))):
        pats = c.get("files", [])
        chunks = [(f"{d.metadata['Name']}'s licence file", chunk) for chunk in native_chunks(dist_texts(d))
                  if any(fnmatch.fnmatch(f, p) or fnmatch.fnmatch(re.sub(r"(\.\d+)+$", "", f), p)
                         for f in pats for p in native_blocks([("", chunk)])[0][0])]
        return chunks or named_after(d, c["name"].split("/", 1)[1])
    if eco == "pbs" and pbs_licences is not None:
        return [(Path(p).name, _read(pbs_licences / Path(p).name)) for p in c.get("license_paths") or []
                if p and (pbs_licences / Path(p).name).is_file()]
    return []                                       # the assets' texts: THIRD_PARTY_NOTICES.md, at the file's head


def write_outputs(root: Path, inv: dict, target: str, *, site: Path | None, out: Path, cargo_meta: dict | None,
                  pbs_licences: Path | None, version: str) -> list[str]:
    """THIRD_PARTY_NOTICES.txt and sbom.cdx.json for one target. Each Python package is read again from `site` (in a
    release, the staged sidecar's site-packages); a class worse than the inventory's that is not allowlisted stops
    it. Returns the components whose licence asks for its text and none was found."""
    allow = allowlist(root)
    installed = dists(site)
    inside = [c for c in inv["components"] if target in c["ships"]]
    required = ([c for c in inv["components"] if c["ecosystem"] == "pypi" and "desktop" in c["ships"]]
                if target == "wheel" else [])
    changed = []
    for c in inside + required:
        if c["ecosystem"] == "pypi" and c["name"] in installed:
            d = installed[c["name"]]
            lic, _ = python_licence(d.metadata, dist_texts(d))
            cls = classify(lic)[0]
            if (cls != c["class"] and cls in ("strong", "unknown") and (c["ecosystem"], c["name"]) not in allow):
                changed.append(f"{c['name']} {d.version}: now {lic or 'no licence found'} ({cls}); the inventory "
                               f"read {c['licence']} ({c['class']})")
    if changed:
        raise SystemExit("licences changed since the inventory:\n  " + "\n  ".join(changed))
    cargo_dirs: dict[str, list[Path]] = {}
    for p in (cargo_meta or {}).get("packages", []):
        cargo_dirs.setdefault(p["name"], []).append(Path(p["manifest_path"]).parent)
    out.mkdir(parents=True, exist_ok=True)
    lines = [f"Third-party software in Anora {version} ({target})", "",
             ("Generated by tools/release/licences.py from tools/release/licences.json; each component's licence and "
              "where it was read are in the SBOM beside this file (sbom.cdx.json)."), ""]
    hand = root / HAND_NOTICES
    if hand.exists():
        lines += [_read(hand).rstrip(), ""]
    missing, seen_text = [], {}
    for c in sorted(inside, key=lambda c: (c["ecosystem"], c["name"].lower())):
        cls, chosen = classify(c["licence"])
        v = ", ".join(c["versions"])
        lines += ["=" * 78, f"{c['name']} {v}".rstrip() + f"  [{c['ecosystem']}]",
                  f"Licence: {c['licence'] or 'not stated (see the allowlist)'}" +
                  (f"; taken as {chosen}" if chosen and chosen != c["licence"] else "")]
        if (c["ecosystem"], c["name"]) in allow:
            lines.append(f"Note: {allow[(c['ecosystem'], c['name'])]}")
        texts = texts_for(c, root, installed, cargo_dirs, pbs_licences)
        needs = bool(chosen) and not set(re.findall(r"[\w.+-]+", chosen)) <= NO_TEXT_NEEDED
        for name, text in texts:
            h = hashlib.sha256(text.encode()).hexdigest()
            if h in seen_text:
                lines.append(f"({name}: the same text as {seen_text[h]}'s, above)")
                continue
            seen_text[h] = c["name"]
            lines += [f"--- {name} ---", text.rstrip()]
        if needs and not texts and c["ecosystem"] != "asset":
            missing.append(f"{c['ecosystem']} {c['name']}")
            lines.append("(Its licence text was not found on the machine that made this file.)")
        lines.append("")
    if missing:
        lines += ["=" * 78, "Licence texts not found here (to be supplied before a release):"] + \
                 [f"  {m}" for m in missing] + [""]
    (out / "THIRD_PARTY_NOTICES.txt").write_text("\n".join(lines), encoding="utf-8")
    (out / "sbom.cdx.json").write_text(json.dumps(sbom(inside, required, target, version), indent=1,
                                                  ensure_ascii=False) + "\n", encoding="utf-8")
    return missing


def sbom(inside: list[dict], required: list[dict], target: str, version: str) -> dict:
    def comp(c: dict, here: bool) -> dict:
        cls, _ = classify(c["licence"])
        lic = c["licence"]
        entry = {"type": "library", "bom-ref": purl(c), "name": c["name"], "purl": purl(c)}
        if c["versions"]:
            entry["version"] = c["versions"][-1]
        if lic:
            entry["licenses"] = [{"expression": spdx(lic)}] if cls != "unknown" else [{"license": {"name": lic}}]
        entry["scope"] = "required"
        entry["properties"] = [{"name": "anora:class", "value": cls},
                               {"name": "anora:licence-source", "value": c["source"]},
                               {"name": "anora:inside", "value": "yes" if here else "no"}]
        return entry

    comps = [comp(c, True) for c in sorted(inside, key=lambda c: (c["ecosystem"], c["name"]))]
    comps += [comp(c, False) for c in sorted(required, key=lambda c: c["name"])]
    seen, uniq = set(), []
    for c in comps:
        if c["bom-ref"] not in seen:
            seen.add(c["bom-ref"])
            uniq.append(c)
    me = f"pkg:pypi/anora@{version}" if target == "wheel" else f"pkg:generic/anora-desktop@{version}"
    body = {"bomFormat": "CycloneDX", "specVersion": "1.5", "version": 1,
            "metadata": {"tools": {"components": [{"type": "application", "name": "tools/release/licences.py"}]},
                         "component": {"type": "application", "bom-ref": me, "name": "anora", "version": version,
                                       "description": f"Anora's {target}"}},
            "components": uniq,
            "dependencies": [{"ref": me, "dependsOn": [c["bom-ref"] for c in uniq]}]}
    serial = uuid.uuid5(uuid.NAMESPACE_URL, hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest())
    return {"bomFormat": body.pop("bomFormat"), "specVersion": body.pop("specVersion"),
            "serialNumber": f"urn:uuid:{serial}", **body}


# ---- command line --------------------------------------------------------------------------------------------------
def _version(root: Path) -> str:
    m = re.search(r'^__version__ = "(.+)"$', _read(root / "src" / "anora" / "__init__.py"), re.MULTILINE)
    return m.group(1) if m else "0"


def _site() -> Path:
    import sysconfig
    return Path(sysconfig.get_paths()["purelib"])


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("inventory", help="read every licence afresh and write tools/release/licences.json")
    a.add_argument("--site", type=Path, help="site-packages to read (default: this interpreter's)")
    a.add_argument("--network", action="store_true", help="ask pypi.org and registry.npmjs.org for what is missing")
    a.add_argument("--no-cargo", action="store_true", help="carry the Cargo crates from the old inventory")
    a.add_argument("--pbs-json", type=Path, action="append", default=[],
                   help="python-build-standalone's PYTHON.json (its full archive), once per target; a target "
                        "not given keeps its old entries")
    sub.add_parser("check", help="offline: the locks against the inventory and the allowlist (CI)")
    n = sub.add_parser("notices", help="THIRD_PARTY_NOTICES.txt and sbom.cdx.json for one target")
    n.add_argument("target", choices=TARGETS)
    n.add_argument("--site", type=Path, help="the site-packages the target ships (default: this interpreter's)")
    n.add_argument("--out", type=Path, help="default: build/licences/<target>")
    n.add_argument("--pbs-licences", type=Path, help="python/licenses from python-build-standalone's full archive")
    n.add_argument("--no-cargo", action="store_true")
    n.add_argument("--strict", action="store_true", help="fail when a licence text that is required is missing")
    args = ap.parse_args(argv)
    root = REPO
    if args.cmd == "inventory":
        f = root / INVENTORY
        old = json.loads(f.read_text(encoding="utf-8")) if f.exists() else None
        inv = inventory(root, site=args.site or _site(), network=args.network, cargo=not args.no_cargo,
                        pbs_json=args.pbs_json, old=old)
        f.write_text(json.dumps(inv, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
        counts = {k: sum(c["class"] == k for c in inv["components"]) for k in CLASSES}
        print(f"{len(inv['components'])} components in {INVENTORY}: " +
              ", ".join(f"{v} {k}" for k, v in counts.items()))
        return 0
    if args.cmd == "check":
        problems, notes = check(root)
        for x in notes:
            print(f"note: {x}")
        for x in problems:
            print(f"LICENCE: {x}", file=sys.stderr)
        print(f"licence check: {len(problems)} problems, {len(notes)} notes")
        return 1 if problems else 0
    inv = json.loads((root / INVENTORY).read_text(encoding="utf-8"))
    out = args.out or root / "build" / "licences" / args.target
    meta = None if args.no_cargo or args.target == "wheel" else cargo_metadata(root)
    missing = write_outputs(root, inv, args.target, site=args.site or _site(), out=out, cargo_meta=meta,
                            pbs_licences=args.pbs_licences, version=_version(root))
    print(f"{out}/THIRD_PARTY_NOTICES.txt and sbom.cdx.json written; {len(missing)} required texts not found")
    return 1 if (args.strict and missing) else 0


if __name__ == "__main__":
    sys.exit(main())
