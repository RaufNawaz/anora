"""The problem report (anora.report, `anora report`, POST /api/report; PLAN_1_0 0.5): a plain text a person reads in
full and then attaches to an issue themselves. On `anora demo`'s sample no name of the project is left in it (no
dataset key, variable, unit name or id, file name, label or test id), not even inside traceback lines and paths of
Anora's own log; the home folder is ~ and the project folder <project>; Windows paths and CRLF are handled; the AI
key and anything else the page might send but should not never reaches it; the same inputs give the same text."""
from __future__ import annotations

import csv
import json
import re
import shutil
import tomllib
from pathlib import Path

import pandas as pd
import pytest
from fastapi.testclient import TestClient

from anora import applog, cli, ledger, report, sample
from anora.server.app import create_app

BASE = "http://127.0.0.1:8750"
NOW = "2027-09-01T10:00:00Z"


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    folder = tmp_path_factory.mktemp("report") / "sample"
    sample.build(folder, say=lambda m: None)
    return folder


def sample_names(folder: Path) -> set[str]:
    """Every name of the sample, read here on its own (not through anora.report): unit names and ids, every dataset
    key, column and key column, label and source file (with its stem), the raw keys of the match tables, the
    boundary files, the test ids of the log and the plan."""
    out: set[str] = set()
    units = pd.read_parquet(folder / "build" / "frame" / "units.parquet")
    for col in ("unit_id", "name", "name_alt", "parent_id"):
        out |= {str(v) for v in units[col].dropna()}
    for r in (folder / "recipes").glob("*.toml"):
        t = tomllib.loads(r.read_text(encoding="utf-8"))
        out.add(r.stem)
        f = t["source"]["file"]
        out |= {f, Path(f).stem}
        out |= {v for k, v in t.get("match", {}).items() if k.endswith("column") and v}
        out |= {v for k, v in t.get("points", {}).items() if k.endswith("column") and v}
        for c in t.get("columns", []):
            out |= {c["name"], c["label"]}
    for m in (folder / "matches").glob("*.tsv"):
        with m.open(encoding="utf-8") as fh:
            for row in csv.DictReader(fh, delimiter="\t"):
                out |= {row["source_key"], row["source_parent"], row["unit_name"], row["unit_id"]}
    for f in (folder / "made_up").rglob("*"):
        if f.is_file() and f.name != "README.md":
            out |= {f.name, f.stem}
    for line in (folder / "analyses" / "log.jsonl").read_text(encoding="utf-8").splitlines():
        e = json.loads(line)
        if e.get("type") == "test":
            out.add(str(e["id"]))
    out |= {t["id"] for t in tomllib.loads((folder / "analyses" / "plan.toml").read_text(encoding="utf-8"))["test"]}
    return {n for n in out if n}


def leaked(text: str, names: set[str]) -> list[str]:
    low = text.casefold()
    return sorted(n for n in names if n.casefold() in low)


def write_app_log(folder: Path, crlf: bool = False) -> None:
    """Anora's own log, as a person's might read after a failure: names inside a traceback, a path, a route."""
    nl = "\r\n" if crlf else "\n"
    p = applog.path()
    p.parent.mkdir(parents=True, exist_ok=True)
    lines = [
        "2027-09-01 09:59:00,001 INFO anora.applog: started: Anora 0.1.0; Python 3.13.1 (CPython); Linux 6.1 x86_64",
        ("2027-09-01 09:59:01,002 ERROR anora.applog: POST /api/datasets/district_survey/match failed: KeyError; "
         "its message is not written, as it may hold data"),
        "  anora/ingest/match.py:120 in match",
        f'  File "{folder}/build/layers/districts.parquet", line 3, in <module>',
        f'  File "{folder / "made_up" / "data" / "clinics.csv"}", line 1',
        (f"2027-09-01 09:59:02,003 WARNING anora.ingest: could not read {folder}/recipes/provinces.toml: welfare, "
         "clinics_per_10k, n_clinics; Banoda (XSM304) in Stuma; test sample-3 (p2)"),
        f"2027-09-01 09:59:03,004 WARNING anora.x: {Path.home()}/elsewhere/notes.txt",
        "2027-09-01 09:59:04,005 ERROR anora.applog: job test failed: ValueError",
        "  <project>/analyses/runs/sample-1_python.json:1 in load",
    ]
    p.write_bytes((nl.join(lines) + nl).encode("utf-8"))


def write_ledger() -> None:
    ledger.record("request", "anora new: boundaries", host="geodata.example.org", method="GET", status=200,
                  received=10)
    ledger.record("request", "anora new: boundaries", host="geodata.example.org", method="GET", status=200)
    ledger.record("page", "the basemap", host="tiles.openfreemap.org", n=12)
    ledger.record("may", "a rerun in R")


PAGE = {"renderer": "ANGLE (SwiftShader) welfare", "theme": "dark", "basemap": "bundled", "hexagons": "auto",
        "browser": "Mozilla/5.0 Chrome/131", "ai_key": "sk-secret-123", "apiKey": "sk-secret-456",
        "css": "body { background: url(https://evil.invalid/Banoda) }"}


def test_no_name_of_the_sample_is_in_its_report(built):
    write_app_log(built)
    write_ledger()
    names = sample_names(built)
    assert {"welfare", "districts", "district_survey", "Banoda", "XSM304", "sample-1", "clinics.csv"} <= names
    text = report.build(built, page=report.page_fields(PAGE), now=NOW)
    assert leaked(text, names) == [], text
    assert str(built) not in text and str(Path.home()) not in text
    assert "~/elsewhere/notes.txt" in text
    assert "<project>/build/layers/<dataset " in text            # a path in the project keeps its shape
    assert "/api/datasets/<dataset " in text                     # so does a route
    assert re.search(r"<variable \d+>, <variable \d+>, <variable \d+>", text)
    assert re.search(r"<unit \d+> \(<unit \d+>\)", text)
    assert "<test " in text and "_python.json" in text
    # The page's settings, and nothing else of what it sent.
    assert "theme: dark" in text and "basemap: bundled" in text and "hexagons: auto" in text
    assert "ANGLE (SwiftShader) <variable " in text
    assert "sk-secret" not in text and "background" not in text and "evil.invalid" not in text
    # The project's counts, no names.
    assert "format_version: 1" in text
    assert "datasets: 4" in text and "tests: 6" in text and "chain: verifies" in text
    # The network ledger: hosts and counts.
    assert "geodata.example.org: request 2" in text and "tiles.openfreemap.org: page 1 (12 requests)" in text
    assert "may use the network on their own: 1" in text
    assert "Stata:" in text and "R:" in text
    assert f"Made at {NOW}" in text


def test_the_same_inputs_give_the_same_report(built):
    write_app_log(built)
    a = report.build(built, page=report.page_fields(PAGE), now=NOW)
    b = report.build(built, page=report.page_fields(PAGE), now=NOW)
    assert a == b
    c = report.build(built, page=report.page_fields(PAGE))       # only the "made at" line differs
    diff = [(x, y) for x, y in zip(a.splitlines(), c.splitlines(), strict=True) if x != y]
    assert len(diff) <= 1 and all(x.startswith("Made at ") for x, _ in diff)


def test_crlf_in_the_log_is_read_as_lines(built):
    write_app_log(built, crlf=True)
    text = report.build(built, now=NOW)
    assert "\r" not in text
    assert leaked(text, sample_names(built)) == []
    assert "  anora/ingest/match.py:120 in match\n" in text


def test_windows_paths_and_a_users_name():
    r = report.Redactor(home=r"C:\Users\Müller", project=r"C:\Users\Müller\Documents\Studie Süd",
                        names={"dataset": ["districts"], "variable": ["welfare"], "unit": ["Banoda"]})
    text = ("Traceback (most recent call last):\r\n"
            '  File "C:\\Users\\Müller\\Documents\\Studie Süd\\build\\layers\\districts.parquet", line 3\r\n'
            "  c:/users/müller/documents/studie süd/recipes/districts.toml\r\n"
            "  'C:\\\\Users\\\\Müller\\\\AppData\\\\Roaming\\\\anora\\\\logs'\r\n"
            r"  C:\Users\MÜLLER\Desktop\welfare_by_Banoda.xlsx" "\r\n"
            r"  ~\Documents\Studie Süd\paper" "\r\n"
            "  the files of Müller\r\n"
            r"  C:\Users\Müllerin\other" "\r\n")
    got = r(text)
    assert "Müller".casefold() not in got.casefold().replace("müllerin", ""), got
    assert "Studie" not in got and "districts" not in got and "welfare" not in got and "Banoda" not in got
    assert "\r" not in got
    lines = got.split("\n")
    assert lines[1] == r'  File "<project>\build\layers\<dataset 1>.parquet", line 3'
    assert lines[2] == "  <project>/recipes/<dataset 1>.toml"
    assert lines[3] == r"  '~\\AppData\\Roaming\\anora\\logs'"
    assert lines[4] == r"  ~\Desktop\<variable 1>_by_<unit 1>.xlsx"
    assert lines[5] == r"  <project>\paper"
    assert lines[6] == "  the files of <user>"
    assert lines[7] == r"  C:\Users\Müllerin\other"           # another user's folder is not this home


def test_numbering_is_by_kind_and_sorted():
    r = report.Redactor(home="/home/u", project="/home/u/p", names={"variable": ["b", "a"], "dataset": ["a"]})
    assert r("a b") == "<dataset 1> <variable 1>"      # a name of two kinds takes the first kind's placeholder


def test_page_fields_keep_only_the_settings_named():
    got = report.page_fields({"theme": "dark\x00\n<script>", "renderer": "x" * 1000, "ai_key": "sk", "safe": True,
                              "hexagons": 3, "basemap": {"nested": "no"}})
    assert set(got) == {"theme", "renderer", "safe", "hexagons"}
    assert "\x00" not in got["theme"] and "\n" not in got["theme"]
    assert len(got["renderer"]) <= report.MAX_FIELD
    assert got["safe"] == "true"


def test_cli_prints_the_report_or_writes_it(built, tmp_path, capsys):
    write_app_log(built)
    assert cli.main(["report", "--project", str(built)]) == cli.EXIT_OK
    printed = capsys.readouterr().out
    assert printed.startswith("Anora problem report") and "chain: verifies" in printed
    assert leaked(printed, sample_names(built)) == []
    out = tmp_path / "report.txt"
    assert cli.main(["report", "--project", str(built), "--out", str(out)]) == cli.EXIT_OK
    said = capsys.readouterr().out
    saved = out.read_bytes().decode("utf-8")
    assert "\r" not in saved and "chain: verifies" in saved
    assert "report.txt" in said and "Nothing was sent" in said


def test_cli_outside_a_project(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    assert cli.main(["report"]) == cli.EXIT_OK
    assert "project: none" in capsys.readouterr().out


def test_the_route_returns_the_text_and_writes_nothing(built, tmp_path):
    write_app_log(built)
    before = sorted(p.relative_to(built) for p in built.rglob("*") if "build" not in p.parts)
    with TestClient(create_app(built, web_dist=tmp_path), base_url=BASE) as c:
        assert c.post("/api/report", json=PAGE).status_code == 403            # the write guard, as every POST
        r = c.post("/api/report", json=PAGE, headers={"X-Anora": "1"})
        assert r.status_code == 200, r.text
        text = r.json()["text"]
    assert text.startswith("Anora problem report") and "theme: dark" in text
    assert "sk-secret" not in text and leaked(text, sample_names(built)) == []
    assert sorted(p.relative_to(built) for p in built.rglob("*") if "build" not in p.parts) == before


def test_the_report_never_holds_the_launchs_token(built, tmp_path, monkeypatch):
    from anora.server import token as launch
    tok = "zqtoken" + "Q" * 40                     # the launch's secret, which its cookie carries
    monkeypatch.setattr(launch, "new", lambda: tok)
    with TestClient(create_app(built, web_dist=tmp_path), base_url=BASE) as c:
        r = c.post("/api/report", json={**PAGE, "token": tok, "X-Anora": tok},
                   headers={"X-Anora": "1", "Cookie": f"anora_8750={tok}"})
    assert r.status_code == 200, r.text
    assert tok not in r.json()["text"] and "zqtoken" not in r.json()["text"]


def test_the_report_never_holds_the_ai_key_in_the_file_or_the_keychain(built):
    from anora.ai import settings as st
    st.save("openai", "m", "http://localhost:9/v1", "sk-zqkeyfile")           # no keychain here: ai.json holds it
    assert "zqkeyfile" in (st.folder() / st.FILE).read_text(encoding="utf-8")
    text = report.build(built)
    assert "zqkeyfile" not in text
    pytest.importorskip("keyring")
    from test_ai_keychain import Memory, use
    use(Memory())
    st.save("openai", "m", "http://localhost:9/v1", "sk-zqkeychain")
    assert st.load()["key_from"] == "keychain"
    text = report.build(built)
    assert "zqkeychain" not in text and "zqkeyfile" not in text


def test_a_project_a_newer_anora_saved_answers_the_route(built, tmp_path):
    root = tmp_path / "newer"
    shutil.copytree(built, root, ignore=shutil.ignore_patterns("package"))
    toml = root / "anora.toml"
    toml.write_text(toml.read_text(encoding="utf-8").replace("format_version = 1", "format_version = 99"),
                    encoding="utf-8")
    with TestClient(create_app(root, web_dist=tmp_path), base_url=BASE) as c:
        assert c.post("/api/conjectures", json={}, headers={"X-Anora": "1"}).status_code == 409     # read-only
        r = c.post("/api/report", json={}, headers={"X-Anora": "1"})
    assert r.status_code == 200 and "format_version: 99" in r.json()["text"]


def write_raw_log(lines: list[str]) -> None:
    p = applog.path()
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text("\n".join(lines) + "\n", encoding="utf-8")


def log_part(text: str) -> str:
    return text[text.index("## Anora's log"):]


OTHER_PROJECT = [
    ("2027-09-01 09:59:01,002 ERROR anora.applog: POST /api/datasets/hiv_clinics_2023/match failed: KeyError; "
     "its message is not written, as it may hold data"),
    "  anora/ingest/match.py:120 in match",
    "  <project>/analyses/code/RN-7_python.py:3 in <module>",
    "  <project>/build/layers/hiv_prevalence_kenya.parquet:1 in load",
    "2027-09-01 09:59:02,002 ERROR anora.applog: GET /api/analyses/RN-7/units failed: ValueError",
    "2027-09-01 09:59:03,002 ERROR anora.applog: GET /api/layers/hiv_clinics_2023/stunting_rate failed: OSError",
    "2027-09-01 09:59:04,002 ERROR anora.applog: POST /api/datasets/kenya_wells/add failed: KeyError",
]


@pytest.mark.parametrize("project", ["built", None])
def test_names_of_another_project_in_anoras_log_are_masked(built, project):
    """Anora's log is one per machine: its routes and project paths are masked by position, whatever the project."""
    write_raw_log(OTHER_PROJECT)
    tail = log_part(report.build(built if project else None, now=NOW))
    for name in ("hiv", "clinics_2023", "RN-7", "kenya", "stunting"):
        assert name.casefold() not in tail.casefold(), tail
    assert "POST /api/datasets/<other dataset 1>/match failed: KeyError" in tail
    assert "  <project>/analyses/code/<other test 1>_python.py:3 in <module>" in tail
    assert "  <project>/build/layers/<other dataset 2>.parquet:1 in load" in tail
    assert "GET /api/analyses/<other test 1>/units failed" in tail
    assert "GET /api/layers/<other dataset 1>/<other variable 1> failed" in tail
    assert "POST /api/datasets/<other dataset 3>/add failed" in tail
    assert "  anora/ingest/match.py:120 in match" in tail


def test_a_known_name_in_a_route_takes_its_own_placeholder(built):
    write_raw_log(["2027-09-01 09:59:01,002 ERROR anora.applog: POST /api/datasets/districts/match failed: KeyError",
                   "2027-09-01 09:59:01,003 ERROR anora.applog: GET /api/datasets/health failed: KeyError"])
    tail = log_part(report.build(built, now=NOW))
    assert re.search(r"POST /api/datasets/<dataset \d+>/match failed", tail) and "districts" not in tail
    assert "GET /api/datasets/health failed" in tail             # a route of Anora's own words stays


def test_every_route_of_the_app_is_masked_by_position(built, tmp_path):
    """Each route's parameters are masked and its own words kept: a new route without a template here fails."""
    from fastapi.routing import APIRoute
    red = report.Redactor(None, None, {})
    keep = {"lang": "python", "fmt": "csv", "level": "1", "job_id": "ab12cd", "run_id": "ab12cd", "rid": "ab12cd"}
    for route in create_app(built, web_dist=tmp_path).routes:
        if not isinstance(route, APIRoute) or not route.path.startswith("/api"):
            continue
        filled = re.sub(r"\{(\w+)\}", lambda m: keep.get(m.group(1), "zq_secret_" + m.group(1)), route.path)
        want = re.sub(r"\{(\w+)\}", lambda m: keep.get(m.group(1), "<other"), route.path)
        got = red.log([f"2027-09-01 09:59:01,002 ERROR anora.applog: GET {filled} failed: KeyError"])[0]
        assert "zq_secret" not in got, (route.path, got)
        got_route = got.split("GET ", 1)[1].split(" failed", 1)[0]
        assert re.sub(r"<other \w+ \d+>", "<other", got_route) == want, (route.path, got_route)


def test_names_of_a_discarded_import_are_read(built, tmp_path):
    root = tmp_path / "proj"
    shutil.copytree(built, root, ignore=shutil.ignore_patterns("package"))
    gone = root / "build" / "discarded" / "2027-08-01" / "wells_secret"
    (gone / "recipes").mkdir(parents=True)
    (gone / "matches").mkdir()
    recipe = next((root / "recipes").glob("*.toml")).read_text(encoding="utf-8")
    (gone / "recipes" / "wells_secret.toml").write_text(recipe, encoding="utf-8")
    (gone / "matches" / "wells_secret.tsv").write_text(
        "source_key\tsource_parent\tunit_id\tunit_name\nZembla Hollow\t\tQQ1\tZembla Hollow\n", encoding="utf-8")
    names, problems = report.project_names(root)
    assert problems == [] and "wells_secret" in names["dataset"] and "Zembla Hollow" in names["unit"]
    write_raw_log(["2027-09-01 09:59:01,002 WARNING anora.ingest: wells_secret in Zembla Hollow"])
    tail = log_part(report.build(root, now=NOW))
    assert "wells_secret" not in tail and "Zembla" not in tail


def test_a_dotted_capital_i_is_matched():
    r = report.Redactor("/home/İlker", "/home/İlker/Çalışma", {"unit": ["İstanbul", "Kadıköy", "İzmir"]})
    got = r("/home/İlker/Çalışma/build/layers/x.parquet ; /home/İlker/other ; İstanbul ; KADIKÖY ; İzmir ; İlker")
    assert "İ" not in got and "Kad" not in got and "Çalışma" not in got, got
    assert got.startswith("<project>/build/layers/x.parquet ; ~/other ; <unit ")
    assert got.endswith(" ; <user>")
    assert r("C:\\Users\\İlker\\x") == "C:\\Users\\<user>\\x"


def test_anoras_own_words_are_left_in_the_log():
    """Short names (a person's app.R, log.txt, a column "code", unit ids of four digits) do not eat Anora's module
    paths, route words, line numbers, logger names or the timestamp."""
    r = report.Redactor("/home/u", "/home/u/p", {"file": ["app", "app.R", "log", "log.txt", "match", "api", "server"],
                                                  "variable": ["code", "label"], "unit": ["2027", "1204", "612"],
                                                  "dataset": ["wells"]})
    lines = ["2027-01-01 10:00:00,000 ERROR anora.applog: POST /api/datasets/wells/match failed: KeyError",
             "  anora/workbench/code.py:1204 in run_code",
             "  anora/server/app.py:612 in import_",
             "  <python>/lib/python3.13/asyncio/runners.py:118 in run",
             "  fastapi/routing.py:2027 in app",
             "2027-01-02 10:00:00,000 WARNING anora.server: GET /api/units/1204 failed: KeyError"]
    got = r.log(lines)
    assert got[0] == "2027-01-01 10:00:00,000 ERROR anora.applog: POST /api/datasets/<dataset 1>/match failed: KeyError"
    assert got[1:5] == lines[1:5]
    assert got[5] == "2027-01-02 10:00:00,000 WARNING anora.server: GET /api/units/<unit 1> failed: KeyError"
    assert r.folder("/home/u/.config/anora/logs/anora.log") == "~/.config/anora/logs/anora.log"


def test_environment_folders_are_not_walked(tmp_path):
    for d in (".venv/lib/site-packages/x", "venv/lib", "renv/library", "env2/lib", "mine"):
        (tmp_path / d).mkdir(parents=True)
    (tmp_path / "env2" / "pyvenv.cfg").write_text("", encoding="utf-8")
    for f in (".venv/lib/site-packages/x/applog.py", "venv/lib/ingest.py", "renv/library/server.R",
              "env2/lib/match.py", "mine/notes_secret.txt"):
        (tmp_path / f).write_text("", encoding="utf-8")
    names, _ = report.project_names(tmp_path)
    assert set(names["file"]) == {"notes_secret.txt", "notes_secret"}
