"""tools/release/licences.py (PLAN_1_0 decision 9, LICPREP): every third-party component Anora ships, its licence
read from installed metadata, a lockfile or the registry (never guessed: what cannot be read is "unknown" and says
what was checked), classed permissive / weak copyleft / strong copyleft / unknown; THIRD_PARTY_NOTICES and a
CycloneDX SBOM written for the wheel and the desktop bundle; and the check CI runs: a lockfile entry missing from the
committed inventory, or a strong-copyleft or unknown one missing from the allowlist with a reason, is red."""
from __future__ import annotations

import importlib.util
import json
import shutil
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]


def _tool():
    spec = importlib.util.spec_from_file_location("licences", REPO / "tools" / "release" / "licences.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


L = _tool()


@pytest.mark.parametrize("expr, cls, chosen", [
    ("MIT", "permissive", "MIT"),
    ("MIT OR GPL-3.0-or-later", "permissive", "MIT"),
    ("(MPL-2.0 OR Apache-2.0)", "permissive", "Apache-2.0"),
    ("MIT AND LGPL-2.1-or-later", "weak", "MIT AND LGPL-2.1-or-later"),
    ("GPL-3.0-or-later WITH GCC-exception-3.1", "weak", "GPL-3.0-or-later WITH GCC-exception-3.1"),
    ("Apache-2.0 WITH LLVM-exception OR Apache-2.0 OR MIT", "permissive", "Apache-2.0 WITH LLVM-exception"),
    ("MIT/Apache-2.0", "permissive", "MIT"),
    ("Apache-2.0 / MIT", "permissive", "Apache-2.0"),
    ("MIT OR Apache-2.0 OR LGPL-2.1-or-later", "permissive", "MIT"),
    ("Sleepycat", "strong", "Sleepycat"),
    ("AGPL-3.0-only", "strong", "AGPL-3.0-only"),
    ("MPL-2.0", "weak", "MPL-2.0"),
    ("OFL-1.1", "weak", "OFL-1.1"),
    ("2-clause BSD", "permissive", "BSD-2-Clause"),
    ("Apache 2.0", "permissive", "Apache-2.0"),
    ("Foo-1.0", "unknown", "Foo-1.0"),
    ("MIT AND Foo-1.0", "unknown", "MIT AND Foo-1.0"),
    ("", "unknown", ""),
    (None, "unknown", ""),
    ("MIT AND (", "unknown", "MIT AND ("),
])
def test_classes(expr, cls, chosen):
    assert L.classify(expr) == (cls, chosen)


class Meta(dict):
    def get_all(self, key):
        v = self.get(key)
        return v if isinstance(v, list) else ([v] if v else None)


BSD3 = ("Copyright (c) 2001 Someone\n\nRedistribution and use in source and binary forms, with or without "
        "modification, are permitted provided that the following conditions are met: ... Neither the name of the "
        "copyright holder nor the names of its contributors may be used to endorse or promote products ...")
MIT = ("Copyright (c) 2020 Someone\n\nPermission is hereby granted, free of charge, to any person obtaining a copy of "
       "this software ... THE SOFTWARE IS PROVIDED \"AS IS\", WITHOUT WARRANTY OF ANY KIND")


def test_python_metadata_read_in_order_never_guessed():
    assert L.python_licence(Meta({"License-Expression": "MIT", "License": "GPL"}), []) == ("MIT", "License-Expression")
    assert L.python_licence(Meta({"License": "Apache-2.0"}), []) == ("Apache-2.0", "License field")
    assert L.python_licence(Meta({"License": BSD3}), []) == ("BSD-3-Clause", "License field (its text)")
    got = L.python_licence(Meta({"Classifier": ["License :: OSI Approved :: Apache Software License"]}), [])
    assert got == ("Apache-2.0", "classifier")
    # "BSD License" does not say which BSD; with no file to read, it is unknown, and says what was checked
    lic, src = L.python_licence(Meta({"Classifier": ["License :: OSI Approved :: BSD License"]}), [])
    assert lic is None and "classifier" in src and "licence file" in src
    assert L.python_licence(Meta({"Classifier": ["License :: OSI Approved :: BSD License"]}),
                            [("LICENSE.txt", BSD3)]) == ("BSD-3-Clause", "licence file LICENSE.txt")
    # a file that holds two families (a wheel's own licence followed by a bundled GPL library's) is not read as one
    lic, _ = L.python_licence(Meta({}), [("LICENSE", MIT + "\nGNU GENERAL PUBLIC LICENSE Version 3")])
    assert lic is None


UV_LOCK = '''version = 1
[[package]]
name = "anora"
source = { editable = "." }
dependencies = [{ name = "numpy" }]
[package.optional-dependencies]
geo = [{ name = "geopandas" }]
server = [{ name = "fastapi", extra = ["std"] }]
dev = [{ name = "pytest" }]
[package.dev-dependencies]
docs = [{ name = "mkdocs" }]
[[package]]
name = "numpy"
version = "2.0"
[[package]]
name = "geopandas"
version = "1.0"
dependencies = [{ name = "shapely", marker = "sys_platform == 'win32'" }]
[[package]]
name = "shapely"
version = "2.0"
[[package]]
name = "fastapi"
version = "0.1"
[package.optional-dependencies]
std = [{ name = "uvicorn" }]
all = [{ name = "jinja2" }]
[[package]]
name = "uvicorn"
version = "0.3"
[[package]]
name = "jinja2"
version = "3"
[[package]]
name = "pytest"
version = "8"
[[package]]
name = "mkdocs"
version = "1.6.1"
'''


def test_uv_lock_ships_the_base_and_the_geo_and_server_extras_on_every_platform(tmp_path):
    (tmp_path / "uv.lock").write_text(UV_LOCK)
    got = L.uv_packages(tmp_path / "uv.lock")
    assert {n for n, (_, ships) in got.items() if ships} == {"numpy", "geopandas", "shapely", "fastapi", "uvicorn"}
    assert {n for n, (_, ships) in got.items() if not ships} == {"jinja2", "pytest", "mkdocs"}
    assert got["numpy"][0] == ["2.0"]


def test_npm_production_entries_are_shipped_and_dev_ones_are_not(tmp_path):
    lock = {"lockfileVersion": 3, "packages": {
        "": {"name": "x"},
        "node_modules/react": {"version": "19.0.0", "license": "MIT"},
        "node_modules/a/node_modules/argparse": {"version": "2.0.1", "license": "PSF-2.0"},
        "node_modules/vite": {"version": "8.0.0", "license": "MIT", "dev": True},
        "node_modules/linked": {"link": True, "resolved": "../x"}}}
    (tmp_path / "package-lock.json").write_text(json.dumps(lock))
    got = L.npm_packages(tmp_path / "package-lock.json")
    assert got == {"react": (["19.0.0"], True, "MIT", ["node_modules/react"]),
                   "argparse": (["2.0.1"], True, "PSF-2.0", ["node_modules/a/node_modules/argparse"]),
                   "vite": (["8.0.0"], False, "MIT", ["node_modules/vite"])}


def _dist(site: Path, name: str, version: str, meta: str, files: dict[str, str]):
    d = site / f"{name}-{version}.dist-info"
    (d / "licenses").mkdir(parents=True)
    lines = ["Metadata-Version: 2.4", f"Name: {name}", f"Version: {version}", meta]
    for f, text in files.items():
        (d / "licenses" / f).write_text(text)
        lines.append(f"License-File: {f}")
    (d / "METADATA").write_text("\n".join(x for x in lines if x) + "\n")


def test_native_libraries_take_the_licence_their_wheel_states_and_unknown_otherwise(tmp_path):
    site = tmp_path / "site"
    block = ("\n\nName: GCC runtime library\nFiles: scipy.libs/libgfortran*.so\nDescription: x\n"
             "License: GPL-3.0-or-later WITH GCC-exception-3.1\n\nName: libquadmath\nFiles: scipy.libs/libquadmath*.so\n"
             "License: LGPL-2.1-or-later\n")
    _dist(site, "scipy", "1.0", "License-Expression: BSD-3-Clause", {"LICENSE.txt": BSD3 + block})
    (site / "scipy.libs").mkdir()
    for f in ("libgfortran-040039e1-0352e75f.so.5.0.0", "libquadmath-2284e583.so.0.0.0", "libmystery-1a2b3c4d.so.1"):
        (site / "scipy.libs" / f).write_bytes(b"")
    got = {c["name"]: c for c in L.native_components(site)}
    assert got["scipy/libgfortran"]["licence"] == "GPL-3.0-or-later WITH GCC-exception-3.1"
    assert got["scipy/libquadmath"]["licence"] == "LGPL-2.1-or-later"
    assert got["scipy/libmystery"]["licence"] is None and got["scipy/libmystery"]["class"] == "unknown"
    assert "scipy" in got["scipy/libmystery"]["source"]


def test_a_licence_file_named_after_the_library_states_its_licence(tmp_path):
    site = tmp_path / "site"
    mit_wrapped = MIT.replace("obtaining a copy", "obtaining a\n copy")      # line breaks do not hide the words
    _dist(site, "pyproj", "3.0", "License-Expression: MIT", {"LICENSE": MIT, "LICENSE_proj": mit_wrapped})
    (site / "pyproj.libs").mkdir()
    (site / "pyproj.libs" / "libproj-bde9a34c.so.25.9.8.1").write_bytes(b"")
    (site / "pyproj.libs" / "libcurl-27c1359b.so.4.8.0").write_bytes(b"")
    got = {c["name"]: c for c in L.native_components(site)}
    assert got["pyproj/libproj"]["licence"] == "MIT" and "LICENSE_proj" in got["pyproj/libproj"]["source"]
    assert got["pyproj/libcurl"]["licence"] is None


def test_the_registry_reads_the_wheels_own_licence_file_when_its_metadata_is_not_plain(monkeypatch):
    j = {"info": {"license": None, "classifiers": ["License :: OSI Approved :: BSD License"]},
         "urls": [{"packagetype": "sdist", "filename": "x-1.tar.gz", "url": "s"},
                  {"packagetype": "bdist_wheel", "filename": "x-1-cp312-cp312-win_amd64.whl", "url": "w1"},
                  {"packagetype": "bdist_wheel", "filename": "x-1-py3-none-any.whl", "url": "w2"}]}
    monkeypatch.setattr(L, "registry", lambda url: j)
    monkeypatch.setattr(L, "wheel_texts", lambda url: [("LICENSE", BSD3)] if url == "w2" else [])
    lic, src = L.pypi_registry("x", "1")
    assert lic == "BSD-3-Clause" and "x-1-py3-none-any.whl" in src and "classifiers" in src
    monkeypatch.setattr(L, "wheel_texts", lambda url: [])
    assert L.pypi_registry("x", "1")[0] is None


def _fixture(tmp_path: Path):
    """A small repository: a lock of each kind, an installed site and node_modules, and the inventory built from them."""
    root = tmp_path / "repo"
    (root / "web").mkdir(parents=True)
    (root / "uv.lock").write_text(UV_LOCK)
    lock = {"lockfileVersion": 3, "packages": {
        "": {"name": "x"},
        "node_modules/react": {"version": "19.0.0", "license": "MIT"},
        "node_modules/tslib": {"version": "2.0.0", "license": "0BSD"},
        "node_modules/vite": {"version": "8.0.0", "license": "MIT", "dev": True}}}
    (root / "web" / "package-lock.json").write_text(json.dumps(lock))
    for name, lic, text in (("react", "MIT", MIT), ("tslib", "0BSD", "Permission to use ... 0BSD"),
                            ("vite", "MIT", MIT)):
        d = root / "web" / "node_modules" / name
        d.mkdir(parents=True)
        (d / "package.json").write_text(json.dumps({"name": name, "license": lic}))
        (d / "LICENSE").write_text(text)
    site = tmp_path / "site"
    _dist(site, "numpy", "2.0", "License-Expression: BSD-3-Clause", {"LICENSE.txt": BSD3})
    _dist(site, "geopandas", "1.0", "License-Expression: BSD-3-Clause", {"LICENSE.txt": BSD3})
    _dist(site, "shapely", "2.0", "License-Expression: LGPL-2.1-only", {"LICENSE": "GNU LESSER ... 2.1"})
    _dist(site, "fastapi", "0.1", "License-Expression: MIT", {"LICENSE": MIT})
    _dist(site, "uvicorn", "0.3", "License-Expression: BSD-3-Clause", {"LICENSE.md": BSD3})
    _dist(site, "pytest", "8", "License-Expression: MIT", {"LICENSE": MIT})
    _dist(site, "jinja2", "3", "License: BSD-3-Clause", {"LICENSE.txt": BSD3})
    inv = L.inventory(root, site=site, network=False, cargo=False, pbs_json=[], old=None)
    return root, site, inv


def test_inventory_reads_every_lock_and_says_what_it_could_not_read(tmp_path):
    root, site, inv = _fixture(tmp_path)
    by = {(c["ecosystem"], c["name"]): c for c in inv["components"]}
    assert by[("pypi", "shapely")]["class"] == "weak" and by[("pypi", "shapely")]["ships"] == ["desktop"]
    assert by[("pypi", "pytest")]["ships"] == ["build"]
    assert by[("npm", "react")]["ships"] == ["desktop", "wheel"] and by[("npm", "vite")]["ships"] == ["build"]
    # mkdocs is in the lock but not installed here, and the registry was not asked: unknown, saying so
    mk = by[("pypi", "mkdocs")]
    assert mk["licence"] is None and mk["class"] == "unknown" and "not installed" in mk["source"]
    assert mk["source"].endswith("registry not consulted (--network not given)")
    assert inv == L.inventory(root, site=site, network=False, cargo=False, pbs_json=[], old=None)   # deterministic
    # what the registry told an earlier run, at the same version, is kept by a run without --network
    read = dict(mk, licence="BSD-2-Clause", **{"class": "permissive"}, source="pypi.org JSON for 1.6.1: classifier")
    old = {"components": [read]}
    again = L.inventory(root, site=site, network=False, cargo=False, pbs_json=[], old=old)
    assert next(c for c in again["components"] if c["name"] == "mkdocs") == read


def test_notices_and_sbom_for_the_wheel_and_the_desktop_bundle(tmp_path):
    root, site, inv = _fixture(tmp_path)
    out = tmp_path / "out"
    for target in ("wheel", "desktop"):
        L.write_outputs(root, inv, target, site=site, out=out / target, cargo_meta=None, pbs_licences=None,
                        version="0.1.0")
    wheel = (out / "wheel" / "THIRD_PARTY_NOTICES.txt").read_text()
    desk = (out / "desktop" / "THIRD_PARTY_NOTICES.txt").read_text()
    assert "react 19.0.0" in wheel and "Permission is hereby granted" in wheel
    assert "tslib 2.0.0" in wheel and "0BSD" in wheel           # listed; 0BSD asks for no text
    assert "numpy" not in wheel and "vite" not in wheel          # not inside the wheel; a build tool
    assert "numpy 2.0" in desk and "Redistribution and use" in desk and "shapely 2.0" in desk
    assert "pytest" not in desk and "vite" not in desk
    sbom = json.loads((out / "desktop" / "sbom.cdx.json").read_text())
    assert sbom["bomFormat"] == "CycloneDX" and sbom["specVersion"] == "1.5"
    assert sbom["metadata"]["component"]["name"] == "anora" and sbom["metadata"]["component"]["version"] == "0.1.0"
    purls = {c["purl"] for c in sbom["components"]}
    assert "pkg:pypi/numpy@2.0" in purls and "pkg:npm/react@19.0.0" in purls and "pkg:pypi/pytest@8" not in purls
    shapely = next(c for c in sbom["components"] if c["name"] == "shapely")
    assert shapely["licenses"] == [{"expression": "LGPL-2.1-only"}]
    assert {d["ref"] for d in sbom["dependencies"]} >= {sbom["metadata"]["component"]["bom-ref"]}
    wsbom = json.loads((out / "wheel" / "sbom.cdx.json").read_text())
    inside = {c["name"]: next(p["value"] for p in c["properties"] if p["name"] == "anora:inside")
              for c in wsbom["components"]}
    assert inside["react"] == "yes" and inside["numpy"] == "no"   # the wheel requires numpy; pip installs it
    # the same inputs give the same bytes (no timestamp; the serial number is derived from the content)
    again = tmp_path / "again"
    L.write_outputs(root, inv, "desktop", site=site, out=again, cargo_meta=None, pbs_licences=None, version="0.1.0")
    assert (again / "sbom.cdx.json").read_bytes() == (out / "desktop" / "sbom.cdx.json").read_bytes()
    assert (again / "THIRD_PARTY_NOTICES.txt").read_bytes() == (out / "desktop" / "THIRD_PARTY_NOTICES.txt").read_bytes()


def test_a_licence_that_changed_since_the_inventory_stops_the_notices(tmp_path):
    root, site, inv = _fixture(tmp_path)
    shutil.rmtree(site / "fastapi-0.1.dist-info")
    _dist(site, "fastapi", "0.1", "License-Expression: AGPL-3.0-only", {"LICENSE": "GNU AFFERO"})
    with pytest.raises(SystemExit, match="fastapi.*AGPL-3.0-only"):
        L.write_outputs(root, inv, "desktop", site=site, out=tmp_path / "o", cargo_meta=None, pbs_licences=None,
                        version="0.1.0")


def test_what_the_inventory_says_the_sidecar_leaves_out_the_sidecar_leaves_out(tmp_path):
    script = (REPO / "desktop" / "scripts" / "build_sidecar.sh").read_text()
    for ext in L.LEFT_OUT:
        assert f'-path "*lib-dynload*" -name "{ext}.*" -delete' in script
    pj = {"target_triple": "x86_64-unknown-linux-gnu", "python_version": "3.12.16", "licenses": ["Python-2.0"],
          "license_path": "licenses/LICENSE.cpython.txt",
          "build_info": {"extensions": {
              "_dbm": [{"variant": "default", "licenses": ["Sleepycat"], "links": [{"name": "db"}],
                        "license_paths": ["licenses/LICENSE.bdb.txt"]}],
              "_ssl": [{"variant": "default", "licenses": ["Apache-2.0"], "links": [{"name": "ssl"}]}],
              "math": [{"variant": "default", "links": [{"name": "m", "system": True}]}]}}}
    (tmp_path / "PYTHON.json").write_text(json.dumps(pj))
    got = {c["name"]: c for c in L.pbs_components(tmp_path / "PYTHON.json")}
    assert got["_dbm (x86_64-unknown-linux-gnu)"]["class"] == "strong"
    assert got["_dbm (x86_64-unknown-linux-gnu)"]["ships"] == ["none"]
    assert got["_ssl (x86_64-unknown-linux-gnu)"]["ships"] == ["desktop"]
    assert "math (x86_64-unknown-linux-gnu)" not in got          # CPython's own code, under CPython's licence


# ---- the check CI runs (LICPREP 3) ---------------------------------------------------------------------------------
def test_the_repository_passes_its_own_licence_check():
    problems, _ = L.check(REPO)
    assert problems == []


def _checked(tmp_path: Path, allow: str = "") -> tuple[Path, list[str]]:
    root, _site, inv = _fixture(tmp_path)
    (root / "tools" / "release").mkdir(parents=True)
    (root / L.INVENTORY).write_text(json.dumps(inv))
    (root / L.ALLOWLIST).write_text(allow)
    return root, L.check(root)[0]


def test_a_new_dependency_is_red_until_its_licence_is_read_and_a_strong_or_unknown_one_until_allowlisted(tmp_path):
    # the fixture's own unknowns (mkdocs, not installed; the vcruntime asset) need their reasons first
    reasons = ('[[allow]]\necosystem = "pypi"\nname = "mkdocs"\nreason = "build only"\n'
               '[[allow]]\necosystem = "pbs"\nname = "vcruntime140 (x86_64-pc-windows-msvc)"\nreason = "Microsoft"\n')
    root, problems = _checked(tmp_path, reasons)
    assert problems == []
    # a GPL package enters web's lock: not in the inventory, so red, whatever it is
    lock = json.loads((root / "web" / "package-lock.json").read_text())
    lock["packages"]["node_modules/gpl-thing"] = {"version": "1.0.0", "license": "GPL-3.0-only"}
    (root / "web" / "package-lock.json").write_text(json.dumps(lock))
    problems = L.check(root)[0]
    assert len(problems) == 1 and "npm gpl-thing 1.0.0: in a lockfile but not in" in problems[0]
    # read into the inventory: strong copyleft, so red until allowlisted with a reason
    inv = L.inventory(root, site=tmp_path / "site", network=False, cargo=False, pbs_json=[],
                      old=json.loads((root / L.INVENTORY).read_text()))
    (root / L.INVENTORY).write_text(json.dumps(inv))
    problems = L.check(root)[0]
    assert len(problems) == 1 and "npm gpl-thing: strong (GPL-3.0-only" in problems[0]
    (root / L.ALLOWLIST).write_text(reasons + '[[allow]]\necosystem = "npm"\nname = "gpl-thing"\nreason = ""\n')
    assert L.check(root)[0] == ["npm gpl-thing: allowlisted with no reason"]
    (root / L.ALLOWLIST).write_text(reasons + '[[allow]]\necosystem = "npm"\nname = "gpl-thing"\n'
                                    'reason = "a dev tool only; never shipped"\n')
    assert L.check(root)[0] == []
    # an allowlist entry for something no longer there is red too, so the list stays true
    del lock["packages"]["node_modules/gpl-thing"]
    (root / "web" / "package-lock.json").write_text(json.dumps(lock))
    inv["components"] = [c for c in inv["components"] if c["name"] != "gpl-thing"]
    (root / L.INVENTORY).write_text(json.dumps(inv))
    assert L.check(root)[0] == [f"npm gpl-thing: in {L.ALLOWLIST} but not in the inventory; remove the entry"]


REASONS = ('[[allow]]\necosystem = "pypi"\nname = "mkdocs"\nreason = "build only"\n'
           '[[allow]]\necosystem = "pbs"\nname = "vcruntime140 (x86_64-pc-windows-msvc)"\nreason = "Microsoft"\n')


def test_a_new_version_is_red_until_its_licence_is_read(tmp_path):
    # `notices` re-reads only the Python packages, so an npm or crate upgrade that turned GPL would otherwise ship
    root, problems = _checked(tmp_path, REASONS)
    assert problems == []
    pkg = root / "web" / "node_modules" / "react" / "package.json"
    pkg.write_text(json.dumps({"name": "react", "version": "19.0.0", "license": "MIT"}))   # node_modules not updated
    lock = json.loads((root / "web" / "package-lock.json").read_text())
    lock["packages"]["node_modules/react"] = {"version": "99.0.0", "license": "GPL-3.0-only"}
    (root / "web" / "package-lock.json").write_text(json.dumps(lock))
    problems = L.check(root)[0]
    assert len(problems) == 1 and problems[0].startswith(
        "npm react 99.0.0: in a lockfile, but the inventory read only 19.0.0 (the lock records GPL-3.0-only: strong)")
    # read again: the installed package.json is another version, so the lock's own licence is taken; red as strong
    inv = L.inventory(root, site=tmp_path / "site", network=False, cargo=False, pbs_json=[],
                      old=json.loads((root / L.INVENTORY).read_text()))
    (root / L.INVENTORY).write_text(json.dumps(inv))
    assert [x.split(" (")[0] for x in L.check(root)[0]] == ["npm react: strong"]
    # a Python package's new version is red too
    (root / "uv.lock").write_text(UV_LOCK.replace('name = "numpy"\nversion = "2.0"', 'name = "numpy"\nversion = "2.1"'))
    assert any(x.startswith("pypi numpy 2.1: in a lockfile, but the inventory read only 2.0") for x in L.check(root)[0])


def test_a_site_without_the_wheels_keeps_their_libraries_and_the_check_does_not_call_them_stale(tmp_path):
    root, site, _ = _fixture(tmp_path)
    (site / "shapely.libs").mkdir()
    (site / "shapely.libs" / "libmystery-1a2b3c4d.so.1").write_bytes(b"")
    inv = L.inventory(root, site=site, network=False, cargo=False, pbs_json=[], old=None)
    lib = next(c for c in inv["components"] if c["name"] == "shapely/libmystery")
    assert lib["class"] == "unknown"
    bare = tmp_path / "bare"
    bare.mkdir()
    again = L.inventory(root, site=bare, network=False, cargo=False, pbs_json=[], old=inv)
    assert lib in again["components"]                        # shapely is still locked and shipped: carried
    gone = UV_LOCK.replace('geo = [{ name = "geopandas" }]', "geo = []")
    (root / "uv.lock").write_text(gone)                      # shapely (via geopandas) no longer shipped: dropped
    assert lib not in L.inventory(root, site=bare, network=False, cargo=False, pbs_json=[], old=inv)["components"]
    (root / "uv.lock").write_text(UV_LOCK)
    # an inventory that lost them: red, but not "remove the entry" while shapely is in uv.lock
    (root / "tools" / "release").mkdir(parents=True)
    (root / L.INVENTORY).write_text(json.dumps({"components": [c for c in inv["components"]
                                                               if c["ecosystem"] != "native"]}))
    (root / L.ALLOWLIST).write_text(REASONS + '[[allow]]\necosystem = "native"\nname = "shapely/libmystery"\n'
                                    'reason = "to confirm"\n')
    problems = L.check(root)[0]
    assert len(problems) == 1 and "none of shapely's libraries while uv.lock still has shapely" in problems[0]
    assert "remove the entry" not in problems[0]


def test_a_package_in_both_npm_locks_takes_both_licences_whole(tmp_path):
    for folder, lic, v in (("web", "MIT OR GPL-2.0-only", "1.0.0"), ("desktop", "GPL-3.0-only", "2.0.0")):
        (tmp_path / folder).mkdir()
        (tmp_path / folder / "package-lock.json").write_text(json.dumps({"packages": {
            "": {}, "node_modules/x": {"version": v, "license": lic}}}))
    x = next(c for c in L.npm_components(tmp_path, network=False) if c["name"] == "x")
    assert x["versions"] == ["1.0.0", "2.0.0"] and x["class"] == "strong"
    assert x["licence"] == "(MIT OR GPL-2.0-only) AND GPL-3.0-only"
    (tmp_path / "desktop" / "package-lock.json").write_text(json.dumps({"packages": {
        "": {}, "node_modules/x": {"version": "2.0.0"}}}))   # one side not read: the whole is unknown
    x = next(c for c in L.npm_components(tmp_path, network=False) if c["name"] == "x")
    assert x["licence"] is None and x["class"] == "unknown"
    assert L.classify(L.all_of(["(MIT) OR GPL-2.0-only", "GPL-3.0-only"]))[0] == "strong"


GPL_TEXT = "GNU GENERAL PUBLIC LICENSE Version 3, 29 June 2007 ... " + "terms " * 2000


@pytest.mark.parametrize("pad", [0, 5900, 6100, 40000])
def test_a_second_licence_family_counts_wherever_it_starts_unless_it_is_a_bundled_librarys(pad):
    filler = "\n\n" + "Notes on the build. " * (pad // 20)
    assert L.text_licence(BSD3 + filler + "\n\n" + GPL_TEXT) is None
    block = ("\n\n\nName: GCC runtime library\nFiles: scipy.libs/libgfortran*.so\nDescription: x\n"
             "License: GPL-3.0-or-later WITH GCC-exception-3.1\n" + GPL_TEXT)
    assert L.text_licence(BSD3 + filler + block) == "BSD-3-Clause"
    indented = "\n".join(" " + line for line in (BSD3 + filler + block).split("\n"))   # a METADATA License field
    assert L.text_licence(indented) == "BSD-3-Clause"


def test_a_target_not_given_keeps_its_python_build_standalone_entries(tmp_path):
    root, site, inv = _fixture(tmp_path)
    pj = {"target_triple": "x86_64-apple-darwin", "python_version": "3.12.16", "licenses": ["Python-2.0"],
          "build_info": {"extensions": {"_ssl": [{"licenses": ["Apache-2.0"], "links": [{"name": "ssl"}]}]}}}
    (tmp_path / "PYTHON.json").write_text(json.dumps(pj))
    other = L.component("pbs", "_ssl (aarch64-apple-darwin)", ["3.12.16"], "Apache-2.0", "x", ["desktop"])
    old = dict(inv, components=inv["components"] + [other])
    got = L.inventory(root, site=site, network=False, cargo=False, pbs_json=[tmp_path / "PYTHON.json"], old=old)
    names = {c["name"] for c in got["components"] if c["ecosystem"] == "pbs"}
    assert {"_ssl (x86_64-apple-darwin)", "cpython (x86_64-apple-darwin)", "_ssl (aarch64-apple-darwin)"} <= names


def test_the_check_runs_from_the_command_line_offline(tmp_path):
    import subprocess
    import sys
    r = subprocess.run([sys.executable, "-I", str(REPO / "tools" / "release" / "licences.py"), "check"],
                       capture_output=True, text=True, check=False)
    assert r.returncode == 0, r.stderr
    assert "licence check: 0 problems" in r.stdout


# ---- the copyright stays whole until decision 9 opens the repository (LICPREP 4) -----------------------------------
def test_no_licence_is_chosen_and_outside_contributions_wait_for_an_agreement():
    """Rauf's ruling (27 December 2026): the licence is chosen when the repository opens. Until then no LICENSE file,
    no licence field or classifier, no licence line in CITATION.cff; CONTRIBUTING.md says a signed agreement comes
    first. When decision 9 picks a licence, this test is replaced by one that holds the tree to it."""
    import tomllib
    assert not [p.name for p in REPO.iterdir() if p.name.upper().startswith(("LICENSE", "LICENCE", "COPYING"))]
    project = tomllib.loads((REPO / "pyproject.toml").read_text())["project"]
    assert "license" not in project and "license-files" not in project
    assert not [c for c in project.get("classifiers", []) if c.startswith("License ::")]
    assert not [line for line in (REPO / "CITATION.cff").read_text().splitlines() if line.startswith("license")]
    text = (REPO / "CONTRIBUTING.md").read_text()
    assert "signed contributor agreement" in text and "relicense" in text


def test_cargo_metadata_decodes_cargo_output_as_utf8(monkeypatch, tmp_path):
    """text=True alone decodes with the locale's code page (cp1252 on a Windows runner), where a crate author's "Á"
    (C3 81) does not decode and the UnicodeDecodeError escapes cargo_metadata."""
    import subprocess
    manifest = tmp_path / "desktop" / "src-tauri" / "Cargo.toml"
    manifest.parent.mkdir(parents=True)
    manifest.write_text("", encoding="utf-8")
    out = json.dumps({"authors": ["Emilio Cobos \u00c1lvarez"]}, ensure_ascii=False).encode("utf-8")

    def run(cmd, **kw):
        enc = kw.get("encoding") or ("cp1252" if kw.get("text") else None)
        return subprocess.CompletedProcess(cmd, 0, out.decode(enc) if enc else out, "")

    monkeypatch.setattr(L.subprocess, "run", run)
    assert L.cargo_metadata(tmp_path) == {"authors": ["Emilio Cobos \u00c1lvarez"]}
