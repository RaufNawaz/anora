"""Every desktop installer carries THIRD_PARTY_NOTICES.txt and sbom.cdx.json (PLAN_1_0 0.5, the licence task; decision
9): desktop/scripts/build_sidecar.sh runs `tools/release/licences.py notices desktop` on the staged sidecar's
site-packages once its packages are installed, into build/licences/desktop/; tauri.conf.json bundles both files at the
top of the app's resource folder, beside sidecar/; the sidecar tells the server where that folder is (ANORA_NOTICES),
so Settings, About shows the desktop app's own copy; desktop.yml fails a bundle without them before it is uploaded."""
from __future__ import annotations

import importlib.util
import json
import re
import subprocess
import sys
import sysconfig
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
DESKTOP = REPO / "desktop"
NAMES = ("THIRD_PARTY_NOTICES.txt", "sbom.cdx.json")


def _lines(path: Path) -> list[str]:
    return path.read_text(encoding="utf-8").splitlines()


def _at(lines: list[str], pattern: str) -> list[int]:
    return [i for i, line in enumerate(lines) if re.search(pattern, line) and not line.lstrip().startswith("#")]


def test_every_installer_carries_both_files_at_the_top_of_its_resource_folder():
    conf = json.loads((DESKTOP / "src-tauri" / "tauri.conf.json").read_text(encoding="utf-8"))
    res = conf["bundle"]["resources"]
    assert res.get("../build/sidecar/") == "sidecar/"                 # the sidecar, as before
    for name in NAMES:
        src = next((s for s, t in res.items() if t == name), None)
        assert src is not None, f"bundle.resources has no entry that puts {name} at the resource folder's top"
        # the source is where build_sidecar.sh writes it (paths in tauri.conf.json are relative to src-tauri/)
        assert (DESKTOP / "src-tauri" / src).resolve() == REPO / "build" / "licences" / "desktop" / name
    # every bundle the conf makes takes the same resources: no target carries its own list
    assert set(conf["bundle"]["targets"]) == {"deb", "appimage", "nsis", "app", "dmg"}
    assert not any("resources" in v for v in conf["bundle"].values() if isinstance(v, dict))


def test_the_sidecar_build_writes_the_desktop_notices_after_its_packages_are_installed():
    lines = _lines(DESKTOP / "scripts" / "build_sidecar.sh")
    installed = _at(lines, r'"\$\{pip\[@\]\}" --no-deps "\$wheel"')
    notices = _at(lines, r"tools/release/licences\.py\"? notices desktop")
    assert len(installed) == 1 and len(notices) == 1, (installed, notices)
    assert notices[0] > installed[0], "the notices are made before the sidecar's packages are installed"
    call = lines[notices[0]]
    while call.rstrip().endswith("\\"):                               # a call continued on the next line
        call = call.rstrip()[:-1] + lines[notices[0] + 1]
        notices[0] += 1
    assert '--site "$site"' in call                                   # the staged sidecar's site-packages
    assert '--out "$root/build/licences/desktop"' in call             # where tauri.conf.json takes them from
    # -I ignores PYTHONUTF8: without -X utf8 Windows decodes cargo metadata's UTF-8 (a crate author's Á) as cp1252
    assert '"$py" -I -X utf8 ' in call, call
    assert not lines[_at(lines, r"tools/release/licences\.py\"? notices desktop")[0]].startswith(" "), \
        "the call is inside a branch, so some builds would skip it"
    # each installer's build stages the sidecar (and so writes the notices) before Tauri bundles it
    build = _lines(DESKTOP / "scripts" / "build.sh")
    for system in ("linux", "windows", "macos"):
        start = _at(build, rf"^  {system}\)")[0]
        staged = next(i for i in range(start, len(build)) if "scripts/build_sidecar.sh" in build[i])
        bundled = next(i for i in range(start, len(build)) if "npx tauri build" in build[i])
        assert staged < bundled, system


def test_notices_desktop_runs_here_and_writes_both_files_with_the_desktop_components(tmp_path):
    """Run on this interpreter's site-packages (the sidecar's is not built here) and without Cargo, so the crates'
    licence texts are not read; what the release reads from python-build-standalone's full archive is not given."""
    site = Path(sysconfig.get_paths()["purelib"])
    out = tmp_path / "desktop"
    r = subprocess.run([sys.executable, "-I", str(REPO / "tools" / "release" / "licences.py"), "notices", "desktop",
                        "--site", str(site), "--out", str(out), "--no-cargo"],
                       check=False, capture_output=True, text=True, timeout=300)
    assert r.returncode == 0, r.stderr
    assert "THIRD_PARTY_NOTICES.txt and sbom.cdx.json written" in r.stdout
    text = (out / "THIRD_PARTY_NOTICES.txt").read_text(encoding="utf-8")
    assert text.startswith("Third-party software in Anora ") and "(desktop)" in text.splitlines()[0]
    sbom = json.loads((out / "sbom.cdx.json").read_text(encoding="utf-8"))
    assert sbom["bomFormat"] == "CycloneDX" and sbom["specVersion"] == "1.5"
    assert sbom["metadata"]["component"]["bom-ref"].startswith("pkg:generic/anora-desktop@")
    ecos = {c["purl"].split("/")[0] for c in sbom["components"]}
    assert {"pkg:pypi", "pkg:npm", "pkg:cargo", "pkg:generic"} <= ecos     # the sidecar, the map, the shell, the rest
    names = {c["name"] for c in sbom["components"]}
    assert {"numpy", "fastapi", "react", "tauri"} <= names
    assert any(n.startswith("cpython (") for n in names)                   # python-build-standalone itself
    assert not any(n.startswith("_dbm (") for n in names)                  # build_sidecar.sh deletes it
    assert "pytest" not in names and "vite" not in names                   # build and test tools are not shipped
    assert all(next(p["value"] for p in c["properties"] if p["name"] == "anora:inside") == "yes"
               for c in sbom["components"])
    assert "numpy " in text and "Redistribution and use" in text           # a licence text, read from the site


def test_the_sidecar_tells_the_server_where_the_app_keeps_its_notices(tmp_path, monkeypatch):
    """The sidecar sits at <resources>/sidecar/anora_sidecar.py, so the files tauri.conf.json bundles are one folder
    up: ANORA_NOTICES names that folder for anora.server.manual."""
    resources = tmp_path / "Anora" / "resources"
    (resources / "sidecar").mkdir(parents=True)
    entry = resources / "sidecar" / "anora_sidecar.py"
    entry.write_bytes((DESKTOP / "sidecar" / "anora_sidecar.py").read_bytes())
    spec = importlib.util.spec_from_file_location("anora_sidecar_copy", entry)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    seen = {}

    def fake_cli(argv):
        import os
        seen.update(argv=argv, notices=os.environ.get("ANORA_NOTICES"), desktop=os.environ.get("ANORA_DESKTOP"))
        return 0

    import anora.cli
    monkeypatch.setattr(anora.cli, "main", fake_cli)
    monkeypatch.setattr(sys, "stdin", None)                           # no watcher thread in a test
    monkeypatch.setenv("ANORA_NOTICES", "not yet")                   # setenv, so the test's end restores both
    monkeypatch.setenv("ANORA_DESKTOP", "0")
    assert mod.main([]) == 0
    assert seen["notices"] == str(resources.resolve()) and seen["desktop"] == "1"
    assert seen["argv"][:2] == ["start", "--no-browser"]


def _steps(workflow: str, job: str) -> list[str]:
    """The steps of one job, each as its block of text (the workflow is read as text: no YAML parser in the
    environment)."""
    text = (REPO / ".github" / "workflows" / workflow).read_text(encoding="utf-8")
    body = text.split(f"\n  {job}:\n", 1)[1]
    body = re.split(r"\n  [A-Za-z_-]+:\n", body, maxsplit=1)[0]
    steps = body.split("\n    steps:\n", 1)[1]
    return re.split(r"\n(?=      - )", steps)


def test_desktop_yml_fails_a_bundle_without_both_files_before_it_is_uploaded():
    steps = _steps("desktop.yml", "build")
    built = next(i for i, s in enumerate(steps) if "desktop/scripts/build.sh" in s)
    upload = next(i for i, s in enumerate(steps) if "actions/upload-artifact" in s)
    checks = [i for i, s in enumerate(steps) if re.search(r"run: desktop/scripts/check_notices\.sh", s)]
    assert len(checks) == 1 and built < checks[0] < upload, (built, checks, upload)
    assert ": " not in re.search(r"name: (.+)", steps[checks[0]]).group(1)       # actionlint's rule for a step name
    assert "if:" not in steps[checks[0]]                                         # on every system
    collect = next(s for s in steps if "Collect them" in s)
    assert "-not -path '*/appimage/tools/*'" in collect              # Tauri's linuxdeploy tools are not uploaded


def _bundle(tmp_path: Path, files: dict[str, str]) -> Path:
    root = tmp_path / "stage"
    for rel, text in files.items():
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_text(text, encoding="utf-8")
    return root


GOOD = {"sidecar/anora_sidecar.py": "x", "sidecar/python/bin/python3": "x", "THIRD_PARTY_NOTICES.txt": "n",
        "sbom.cdx.json": "{}"}


NSI = """SetCompressor /SOLID lzma
OutFile "Anora_0.1.0_x64-setup.exe"
InstallDir "$LOCALAPPDATA\\Anora"
RequestExecutionLevel user
Section
  SetOutPath "$INSTDIR\\sidecar"
  File /r "sidecar\\*"
  SetOutPath $INSTDIR
  File "THIRD_PARTY_NOTICES.txt"
  File "sbom.cdx.json"
SectionEnd
"""                   # as Tauri's installer.nsi lays out the resources: sidecar\ and the two files in $INSTDIR


def _check(target: Path) -> subprocess.CompletedProcess:
    return subprocess.run(["bash", str(DESKTOP / "scripts" / "check_notices.sh"), str(target)], check=False,
                          capture_output=True, text=True, timeout=120)


def test_check_notices_looks_into_each_installer(tmp_path):
    """A macOS .app (a folder), a .deb where dpkg-deb is installed and an NSIS .exe where makensis and 7-Zip are; the
    AppImage and the .dmg need their own systems' tools (desktop.yml runs those)."""
    import shutil
    target = tmp_path / "target"
    app = target / "release" / "bundle" / "macos" / "Anora.app" / "Contents" / "Resources"
    for rel, text in GOOD.items():
        (app / rel).parent.mkdir(parents=True, exist_ok=True)
        (app / rel).write_text(text, encoding="utf-8")
    made = ["Anora.app"]
    if shutil.which("dpkg-deb"):
        root = _bundle(tmp_path / "deb", {f"usr/lib/Anora/{k}": v for k, v in GOOD.items()})
        (root / "DEBIAN").mkdir()
        (root / "DEBIAN" / "control").write_text("Package: anora\nVersion: 0.1.0\nArchitecture: amd64\n"
                                                 "Maintainer: x\nDescription: x\n", encoding="utf-8")
        (target / "release" / "bundle" / "deb").mkdir(parents=True)
        subprocess.run(["dpkg-deb", "--root-owner-group", "-b", str(root),
                        str(target / "release" / "bundle" / "deb" / "Anora_0.1.0_amd64.deb")],
                       check=True, capture_output=True)
        made.append("Anora_0.1.0_amd64.deb")
    if shutil.which("makensis") and shutil.which("7z"):
        root = _bundle(tmp_path / "nsis", GOOD)
        (root / "t.nsi").write_text(NSI)
        subprocess.run(["makensis", "-V1", "t.nsi"], cwd=root, check=True, capture_output=True)
        nsis = target / "x86_64-pc-windows-gnu" / "release" / "bundle" / "nsis"
        nsis.mkdir(parents=True)
        shutil.move(root / "Anora_0.1.0_x64-setup.exe", nsis)
        made.append("Anora_0.1.0_x64-setup.exe")
    # Tauri leaves its own linuxdeploy AppImages in appimage/tools/: neither is an Anora installer, nor uploaded
    tools = target / "release" / "bundle" / "appimage" / "tools"
    tools.mkdir(parents=True)
    (tools / "linuxdeploy-plugin-appimage.AppImage").write_text("#!/bin/sh\nexit 1\n", encoding="utf-8")
    r = _check(target)
    assert r.returncode == 0, r.stderr
    assert "linuxdeploy" not in r.stdout + r.stderr
    for name in made:
        assert f"{name}: THIRD_PARTY_NOTICES.txt and sbom.cdx.json beside sidecar/" in r.stdout, (name, r.stdout)
    # every line says where: 7-Zip lists an NSIS installer's files at its top ($INSTDIR), which once printed "in "
    assert not re.search(r" in $", r.stdout, re.MULTILINE), r.stdout
    if "Anora_0.1.0_x64-setup.exe" in made:
        assert "Anora_0.1.0_x64-setup.exe: THIRD_PARTY_NOTICES.txt and sbom.cdx.json beside sidecar/ in the " \
               "installer's top folder" in r.stdout, r.stdout
    (app / "sbom.cdx.json").unlink()
    r = _check(target)
    assert r.returncode == 1 and "Anora.app: no sbom.cdx.json beside its sidecar/ folder" in r.stderr
    (app / "sbom.cdx.json").write_text("{}", encoding="utf-8")
    (app / "THIRD_PARTY_NOTICES.txt").rename(app / "sidecar" / "THIRD_PARTY_NOTICES.txt")   # in the wrong folder
    assert _check(target).returncode == 1


def test_check_notices_fails_when_there_is_no_installer(tmp_path):
    r = _check(tmp_path)
    assert r.returncode == 1 and "no installer found" in r.stderr
