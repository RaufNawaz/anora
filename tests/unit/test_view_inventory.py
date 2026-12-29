"""web/scripts/views.json, the inventory of views and the browser checks that open them (PLAN_1_0, the 0.2-0.3 gate:
"every view checked"): every web/src/*.tsx is a view mapped to at least one check or exempt with a reason; every rail
section, tab and phone bar item of App.tsx is mapped; every mapped script runs in tools/ci/browser_checks.sh (its
CHECKS, the scripts it runs; NO_PLAN only picks the base of scripts in CHECKS), and the mapped selector occurs in that
script outside its comments."""
from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
WEB = REPO / "web"
INVENTORY = WEB / "scripts" / "views.json"
HARNESS = REPO / "tools" / "ci" / "browser_checks.sh"


def inventory() -> dict:
    return json.loads(INVENTORY.read_text(encoding="utf-8"))


def harness_list(var: str) -> set[str]:
    """One of browser_checks.sh's quoted lists of script names (CHECKS or NO_PLAN)."""
    m = re.search(rf'^{var}="([^"]*)"', HARNESS.read_text(encoding="utf-8"), re.MULTILINE)
    assert m, f"browser_checks.sh has no {var}"
    return set(m.group(1).split())


def harness_scripts() -> set[str]:
    """The scripts browser_checks.sh runs: its CHECKS (SCRIPTS=${*:-$CHECKS}). NO_PLAN only chooses the base and
    fixture of a script in CHECKS, so a script only in NO_PLAN is never run and does not count."""
    return harness_list("CHECKS")


def code_of(script: str) -> str:
    """A check script without its comment lines (// and the lines of a /* */ block), so a selector named only in a
    header comment does not count."""
    text = re.sub(r"/\*.*?\*/", "", (WEB / "scripts" / script).read_text(encoding="utf-8"), flags=re.DOTALL)
    return "\n".join(line for line in text.splitlines() if not line.lstrip().startswith("//"))


TOKEN = re.compile(r'\bid:\s*"([\w-]+)"|"(?:[^"\\\n]|\\.)*"|[{}]')


def section_ids(block: str) -> list[tuple[int, str]]:
    """Each `id: "..."` of a SECTIONS block with its depth in braces: 1 for a section's object, 2 for a tab's (inside
    the section's tabs). Strings are skipped whole, so a brace or an id in a hint is not counted; an object written on
    one line or across several, with or without a hint, is read the same."""
    found, depth = [], 0
    for m in TOKEN.finditer(block):
        tok = m.group(0)
        if tok == "{":
            depth += 1
        elif tok == "}":
            depth -= 1
        elif m.group(1):
            found.append((depth, m.group(1)))
    assert depth == 0, "SECTIONS' braces do not balance"
    return found


def rail_items(app: str | None = None) -> set[str]:
    """App.tsx's SECTIONS (each section and section/tab) and READER (phone/item)."""
    app = app if app is not None else (WEB / "src" / "App.tsx").read_text(encoding="utf-8")
    block = re.search(r"^const SECTIONS\b.*?^\];", app, re.MULTILINE | re.DOTALL)
    reader = re.search(r"^const READER\b.*?^\];", app, re.MULTILINE | re.DOTALL)
    assert block and reader, "App.tsx's SECTIONS or READER not found"
    body = block.group(0)[block.group(0).index("= ["):]        # the array, not the type in the declaration
    ids = section_ids(body)
    assert len(ids) == len(re.findall(r'\bid:\s*"', body)), "an id in SECTIONS the parser did not read"
    items: set[str] = set()
    section = None
    for depth, id_ in ids:
        assert depth in (1, 2), f"an id at brace depth {depth} in SECTIONS: {id_}"
        if depth == 1:
            section = id_
            items.add(section)
        else:
            assert section, f"a tab before any section: {id_}"
            items.add(f"{section}/{id_}")
    items |= {f"phone/{i}" for i in re.findall(r'\{\s*id:\s*"([\w-]+)"', reader.group(0))}
    return items


def checks() -> list[tuple[str, dict]]:
    """Every (what, check) pair of the inventory: sections and each view's checks."""
    inv = inventory()
    out = [(f"section {k}", c) for k, c in inv["sections"].items()]
    for view, cs in inv["views"].items():
        assert isinstance(cs, list) and cs, f"{view} maps to no check"
        out += [(view, c) for c in cs]
    return out


def test_every_tsx_is_a_mapped_view_or_exempt_with_a_reason():
    inv = inventory()
    files = {p.name for p in (WEB / "src").glob("*.tsx")}
    views, exempt = set(inv["views"]), set(inv["exempt"])
    assert not views & exempt, f"both a view and exempt: {sorted(views & exempt)}"
    missing, gone = files - views - exempt, (views | exempt) - files
    assert not missing, f"in web/src but not in web/scripts/views.json: {sorted(missing)}"
    assert not gone, f"in web/scripts/views.json but not in web/src: {sorted(gone)}"
    assert all(isinstance(r, str) and r.strip() for r in inv["exempt"].values()), "an exempt module without a reason"


def test_every_rail_section_tab_and_phone_item_is_mapped():
    items, mapped = rail_items(), set(inventory()["sections"])
    assert {"data", "data/home", "test/log", "paper/rounds", "settings", "phone/map"} <= items   # the parser reads it
    assert not items - mapped, f"rail items not in web/scripts/views.json: {sorted(items - mapped)}"
    assert not mapped - items, f"web/scripts/views.json names rail items App.tsx lacks: {sorted(mapped - items)}"


@pytest.mark.parametrize("what,check", checks(), ids=lambda x: x if isinstance(x, str) else x.get("selector", ""))
def test_each_check_runs_in_the_harness_and_its_selector_is_in_its_script(what, check):
    assert set(check) == {"script", "selector", "step"}, f"{what}: {check}"
    script, selector = check["script"], check["selector"]
    assert script in harness_scripts(), f"{what}: {script} is not in browser_checks.sh's CHECKS"
    assert selector.strip() and check["step"].strip(), f"{what}: an empty selector or step"
    assert selector in code_of(script), f"{what}: {selector!r} does not occur in {script} outside its comments"


def test_the_checks_catch_a_missing_entry_and_a_comment_only_selector():
    """The test's own control: an inventory with one view left out is refused, and a string only in a script's header
    comment is not taken as a selector in its code."""
    inv = inventory()
    del inv["views"]["ResultCard.tsx"]
    files = {p.name for p in (WEB / "src").glob("*.tsx")}
    assert "ResultCard.tsx" in files - set(inv["views"]) - set(inv["exempt"])
    header = "Never point it at"
    assert header in (WEB / "scripts" / "verify_data.cjs").read_text(encoding="utf-8")
    assert header not in code_of("verify_data.cjs")
    assert "verify_nothing.cjs" not in harness_scripts()


def test_no_plan_names_only_scripts_the_harness_runs():
    """NO_PLAN gives a script in CHECKS another base; a name only there would never run."""
    assert harness_list("NO_PLAN") <= harness_list("CHECKS"), sorted(harness_list("NO_PLAN") - harness_list("CHECKS"))


def test_the_rail_parser_reads_a_tab_without_a_hint_and_one_split_across_lines():
    """A tab with no hint (hint is optional in Rail.tsx), one written across lines, and a section whose icon is not
    right after its label are each read; braces and ids inside strings are not."""
    app = (WEB / "src" / "App.tsx").read_text(encoding="utf-8")
    added = app.replace('      { id: "log", label: "Analysis log",',
                        '      { id: "maps", label: "Maps" },\n'
                        '      {\n        id: "split",\n        label: "Split",\n      },\n'
                        '      { id: "log", label: "Analysis log",', 1)
    added = added.replace('  { id: "code", label: "Code", icon: CodeXml,',
                          '  { id: "late", label: "Late", hint: "a { brace and id: \\"fake\\"", icon: CodeXml },\n'
                          '  { id: "code", label: "Code", icon: CodeXml,', 1)
    assert added.count("\n") == app.count("\n") + 6
    assert rail_items(added) - rail_items() == {"test/maps", "test/split", "late"}
