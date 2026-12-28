"""The support statement (docs/SUPPORT.md; PLAN_1_0 P6, "the support statement and public tracker").

SUPPORT.md is a draft until Rauf sets its terms. One line in it says which: `<!-- support-status: DRAFT -->`. While it
says DRAFT, the heading says so and each term keeps its "TO BE SET BY RAUF" placeholder; once Rauf has set them he
changes that line to FINAL, and this test then holds the file to having no placeholder and no DRAFT left. Every
relative link resolves to a file in the repository, and every version and runner the file names is read from the
repository (nothing invented)."""
from __future__ import annotations

import re
import tomllib
from pathlib import Path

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


def test_a_draft_says_so_and_keeps_a_placeholder_for_each_term_until_rauf_sets_them():
    text = _text()
    status = STATUS.findall(text)[0]
    heading = text.splitlines()[0]
    rows = [line for line in text.splitlines() if line.startswith("| ")]
    if status == "DRAFT":
        assert heading.startswith("# ") and "DRAFT" in heading
        for term in TERMS:
            row = [r for r in rows if term in r.split("|")[1]]
            assert row and PLACEHOLDER in row[0], term
    else:
        assert "DRAFT" not in heading
        assert PLACEHOLDER not in text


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
