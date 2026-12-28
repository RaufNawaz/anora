"""The support statement (docs/SUPPORT.md; PLAN_1_0 P6, "the support statement and public tracker").

SUPPORT.md is a draft until Rauf sets its terms. One line in it says which: `<!-- support-status: DRAFT -->`. While it
says DRAFT, the heading says so and each term keeps its "TO BE SET BY RAUF" placeholder; once Rauf has set them he
changes that line to FINAL, and this test then holds the file to having no placeholder and no DRAFT left. Every
relative link resolves to a file in the repository, and every version and runner the file names is read from the
repository (nothing invented)."""
from __future__ import annotations

import importlib.util
import re
import tomllib
from pathlib import Path

import yaml  # PyYAML, in the dev extra (pyproject.toml) for this test

REPO = Path(__file__).resolve().parents[2]
SUPPORT = REPO / "docs" / "SUPPORT.md"
PLACEHOLDER = "TO BE SET BY RAUF"
STATUS = re.compile(r"^<!-- support-status: (\w+) -->$", re.MULTILINE)
TERMS = ("acknowledged", "triaged", "Where reports go", "How long a version is supported")
LINK = re.compile(r"\]\(([^)\s]+)\)")
RUNNER = re.compile(r"`((?:ubuntu|macos|windows)-[\w.-]+)`")
WORKFLOWS = REPO / ".github" / "workflows"


def _text() -> str:
    return SUPPORT.read_text(encoding="utf-8")


def _slug(heading: str) -> str:
    """A heading's anchor as GitHub and MkDocs write it for plain words: lower case, punctuation dropped, spaces as -."""
    return re.sub(r"[^\w\- ]", "", heading.strip().lower()).replace(" ", "-")


def test_the_status_line_is_there_once_and_says_draft_or_final():
    assert STATUS.findall(_text()) in (["DRAFT"], ["FINAL"])


def _status_problems(text: str) -> list[str]:
    """What the status line's DRAFT or FINAL says is wrong with the text. FINAL reads the prose with HTML comments
    taken out and line breaks as spaces, so the instructions in the comment never count and a placeholder broken over
    two lines does."""
    status = STATUS.findall(text)[0]
    heading = text.splitlines()[0]
    rows = [line for line in text.splitlines() if line.startswith("| ")]
    if status == "DRAFT":
        problems = [] if heading.startswith("# ") and "DRAFT" in heading else ["the heading does not say DRAFT"]
        for term in TERMS:
            row = [r for r in rows if term in r.split("|")[1]]
            if not (row and PLACEHOLDER in row[0]):
                problems.append(f"no placeholder for {term}")
        return problems
    prose = " ".join(re.sub(r"<!--.*?-->", "", text, flags=re.DOTALL).split())
    return (["the heading says DRAFT"] if "DRAFT" in heading else []) + (
        ["a placeholder is left"] if PLACEHOLDER in prose else [])


def test_a_draft_says_so_and_keeps_a_placeholder_for_each_term_until_rauf_sets_them():
    assert _status_problems(_text()) == []


def test_the_flip_the_file_documents_passes_and_a_half_flip_does_not():
    text = _text()
    comments = " ".join(" ".join(c.split()) for c in re.findall(r"<!--.*?-->", text, flags=re.DOTALL))
    assert PLACEHOLDER not in comments, "the instructions name no placeholder"
    status = re.sub(r"(<!-- support-status: )\w+", r"\1FINAL", text, count=1)
    flipped = re.sub(r"\*\*TO BE SET BY\s+RAUF\.?\*\*", "**Set.**", status)
    flipped = "# Support\n" + flipped.split("\n", 1)[1]
    assert _status_problems(flipped) == []
    assert _status_problems("# Support\n" + status.split("\n", 1)[1]) == ["a placeholder is left"]
    assert _status_problems(flipped.replace("# Support\n", "# Support (DRAFT)\n", 1)) == ["the heading says DRAFT"]


def test_every_relative_link_resolves_to_a_file_in_the_repository_and_none_leaves_it():
    text = _text()
    assert not re.search(r"https?://", text), "SUPPORT.md names no outside address"
    links = LINK.findall(text)
    assert len(links) > 10
    for link in links:
        path, _, anchor = link.partition("#")
        target = (SUPPORT.parent / path).resolve() if path else SUPPORT
        assert target.is_file() and target.is_relative_to(REPO), link
        if anchor:
            heads = re.findall(r"^#+ (.+)$", target.read_text(encoding="utf-8"), re.MULTILINE)
            assert anchor in {_slug(h) for h in heads}, link


def test_the_versions_it_names_are_the_repositorys():
    text = _text()
    py = tomllib.loads((REPO / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    assert f'`requires-python = "{py["requires-python"]}"`' in text
    assert ("classifiers" in py) == ("declares no trove classifiers" not in text)
    flows = {p.name: p.read_text(encoding="utf-8") for p in WORKFLOWS.glob("*.yml")}
    assert "--python 3.12" in flows["ci.yml"] and "--python 3.12" in flows["nightly.yml"]
    bundled = re.search(r"^VERSION=(\S+)$", (REPO / "desktop/scripts/fetch_python.sh").read_text(encoding="utf-8"),
                        re.MULTILINE)
    assert f"CPython {bundled[1]}" in text
    assert re.search(r'r-version: "([\d.]+)"', flows["nightly.yml"])[1] in text


def test_every_runner_it_names_is_in_a_workflow_and_every_test_and_build_runner_is_named():
    text, named = _text(), set(RUNNER.findall(_text()))
    flows = {p.name: p.read_text(encoding="utf-8") for p in WORKFLOWS.glob("*.yml")}
    every = set().union(*(re.findall(r"\b(?:ubuntu|macos|windows)-[\w.-]+", f) for f in flows.values()))
    assert named and named <= every, named - every
    used = set(re.findall(r"runs-on: ((?:ubuntu|macos|windows)-[\w.-]+)", flows["ci.yml"] + flows["nightly.yml"]))
    used |= set(re.findall(r"os: \[([^\]]+)\]", flows["nightly.yml"])[0].replace(" ", "").split(","))
    used |= set(re.findall(r"os: ((?:ubuntu|macos|windows)-[\w.-]+),", flows["desktop.yml"]))
    assert used <= named, used - named
    assert "`v*` tag" in text and 'tags: ["v*"]' in flows["desktop.yml"]


# The issue forms (.github/ISSUE_TEMPLATE/), drafted for the public tracker that opens with the public repository
# (decision 9). GitHub's issue-form schema: name, description and body at the top; each body item a type of markdown,
# textarea, input, dropdown or checkboxes; every item but markdown with an id (letters, digits, - and _), unique in
# its form, and a label; markdown with a value and no id; a dropdown's and checkboxes' options.
TEMPLATES = REPO / ".github" / "ISSUE_TEMPLATE"
FORMS = ("bug_report.yml", "wrong_number.yml", "feature_request.yml")
TYPES = {"markdown", "textarea", "input", "dropdown", "checkboxes"}
ID = re.compile(r"^[A-Za-z0-9_-]+$")


def _yaml(name: str) -> dict:
    got = yaml.safe_load((TEMPLATES / name).read_text(encoding="utf-8"))
    assert isinstance(got, dict), name
    return got


def _ids(form: dict) -> list[str]:
    return [item["id"] for item in form["body"] if "id" in item]


def test_the_folder_holds_the_three_forms_and_the_config():
    assert sorted(p.name for p in TEMPLATES.iterdir()) == sorted((*FORMS, "config.yml"))


def test_each_form_has_the_keys_githubs_issue_form_schema_requires_and_unique_ids():
    for name in FORMS:
        form = _yaml(name)
        assert {"name", "description", "body"} <= set(form), name
        assert isinstance(form["name"], str) and form["name"] and isinstance(form["description"], str), name
        assert set(form) <= {"name", "description", "body", "title", "labels", "assignees", "projects", "type"}, name
        assert isinstance(form["body"], list) and any(i["type"] != "markdown" for i in form["body"]), name
        for item in form["body"]:
            assert item["type"] in TYPES, (name, item)
            attrs = item["attributes"]
            if item["type"] == "markdown":
                assert "id" not in item and isinstance(attrs["value"], str) and attrs["value"].strip(), name
                continue
            assert ID.match(item["id"]) and isinstance(attrs["label"], str) and attrs["label"], (name, item)
            assert set(item) <= {"type", "id", "attributes", "validations"}, (name, item)
            if item["type"] in ("dropdown", "checkboxes"):
                assert attrs["options"], (name, item)
            if item["type"] == "checkboxes":
                assert all(isinstance(o, dict) and o.get("label") for o in attrs["options"]), (name, item)
        ids = _ids(form)
        assert len(ids) == len(set(ids)), name


def test_the_bug_form_asks_for_what_the_problem_report_and_support_md_ask_for():
    form = _yaml("bug_report.yml")
    assert {"version", "door", "system", "expected", "happened", "report", "no-private-data"} <= set(_ids(form))
    items = {i["id"]: i for i in form["body"] if "id" in i}
    assert "Settings, About" in items["version"]["attributes"]["description"]
    assert "Save a problem report" in items["report"]["attributes"]["description"]
    assert "anora report" in items["report"]["attributes"]["description"]
    doors = " ".join(items["door"]["attributes"]["options"])
    assert "door A" in doors and "door B" in doors
    check = items["no-private-data"]["attributes"]["options"]
    assert all(o.get("required") for o in check)
    assert "boundary" in " ".join(o["label"] for o in check)
    for key in ("version", "door", "system", "expected", "happened"):
        assert items[key].get("validations", {}).get("required"), key
    # An install that failed leaves no Anora to make a report with; its output goes in "What happened" instead.
    assert not items["report"].get("validations", {}).get("required")
    assert "install" in items["report"]["attributes"]["description"]
    assert "install" in items["happened"]["attributes"]["description"]


def test_the_wrong_number_form_asks_for_the_test_the_reference_and_the_log_id():
    form = _yaml("wrong_number.yml")
    assert {"version", "log-id", "test", "reference-command", "reference-output", "anora-numbers", "report",
            "no-private-data"} <= set(_ids(form))
    text = (TEMPLATES / "wrong_number.yml").read_text(encoding="utf-8")
    assert "anora run" in text and "wrong number" in text.lower()


def test_blank_issues_are_off_and_every_contact_link_is_a_file_in_this_repository():
    cfg = _yaml("config.yml")
    assert cfg["blank_issues_enabled"] is False
    repo = tomllib.loads((REPO / "pyproject.toml").read_text(encoding="utf-8"))["project"]["urls"]["Repository"]
    assert cfg["contact_links"]
    for link in cfg["contact_links"]:
        assert set(link) == {"name", "url", "about"} and link["name"] and link["about"], link
        prefix = f"{repo}/blob/main/"
        assert link["url"].startswith(prefix), link
        path, _, anchor = link["url"].removeprefix(prefix).partition("#")
        assert (REPO / path).is_file(), link
        if anchor:
            heads = re.findall(r"^#+ (.+)$", (REPO / path).read_text(encoding="utf-8"), re.MULTILINE)
            assert anchor in {_slug(h) for h in heads}, link


def test_the_forms_name_no_outside_address():
    for p in TEMPLATES.iterdir():
        repo = tomllib.loads((REPO / "pyproject.toml").read_text(encoding="utf-8"))["project"]["urls"]["Repository"]
        assert not re.search(r"https?://", p.read_text(encoding="utf-8").replace(repo, "")), p.name


def test_the_readme_contributing_and_both_troubleshooting_pages_lead_to_it_and_roadmap_says_where_it_lives():
    def read(p: str) -> str:
        return (REPO / p).read_text(encoding="utf-8")
    assert "](docs/SUPPORT.md)" in read("README.md")
    assert "](docs/SUPPORT.md)" in read("CONTRIBUTING.md")
    assert "](SUPPORT.md)" in read("docs/TROUBLESHOOTING.md")
    # The manual is served from the app with no repository beside it, so it names the file rather than linking it.
    manual = read("manual/docs/troubleshooting.md")
    assert "`docs/SUPPORT.md`" in manual.split("## Reporting a problem", 1)[1]
    roadmap = read("docs/ROADMAP.md")
    where = roadmap.split("## Where things live", 1)[1].split("\n## ", 1)[0]
    assert "`docs/SUPPORT.md`" in where and "`.github/ISSUE_TEMPLATE/`" in where and "test_support_docs.py" in where


def test_the_public_tree_carries_the_support_files_and_everything_support_md_links():
    """tools/release/public_tree.py leaves out what it names restricted, and keeps the rest: the support statement, the
    issue forms and every file SUPPORT.md links must be kept, and none may hold one of its content markers, so that the
    clean tree a public repository starts from has its tracker's forms and a support page whose links resolve."""
    spec = importlib.util.spec_from_file_location("public_tree", REPO / "tools" / "release" / "public_tree.py")
    tree = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(tree)
    linked = {(SUPPORT.parent / link.partition("#")[0]).resolve() for link in LINK.findall(_text())
              if link.partition("#")[0]}
    for p in {SUPPORT, *TEMPLATES.iterdir(), *linked}:
        rel = p.relative_to(REPO).as_posix()
        assert tree.restricted(rel) is None, rel
        assert tree.markers(rel, p.read_bytes()) == [], rel
