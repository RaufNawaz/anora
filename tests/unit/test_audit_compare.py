"""tools/ci/audit_compare.cjs (PLAN_1_0 F9): `npm audit --json` read against the recorded triage
(docs/findings/npm_audit_2027-01.md); red when the high or critical count rises above the record, or a
high or critical package, or an advisory of one, is not named in it; green, with a note, when there are fewer."""
from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
TOOL = REPO / "tools" / "ci" / "audit_compare.cjs"
RECORD = REPO / "docs" / "findings" / "npm_audit_2027-01.md"

pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="node is not on PATH")


def audit(**vulns) -> str:
    """An `npm audit --json` body: package name -> severity, or (severity, [GHSA ids of its own advisories])."""
    vulns = {n: v if isinstance(v, tuple) else (v, []) for n, v in vulns.items()}
    counts = {s: 0 for s in ("info", "low", "moderate", "high", "critical")}
    for sev, _ in vulns.values():
        counts[sev] += 1
    via = lambda sev, ids: [{"url": f"https://github.com/advisories/{i}", "title": i, "severity": sev} for i in ids]
    return json.dumps({"vulnerabilities": {n.replace("_", "-"): {"name": n.replace("_", "-"), "severity": s,
                                                                 "via": via(s, ids)}
                                           for n, (s, ids) in vulns.items()},
                       "metadata": {"vulnerabilities": {**counts, "total": len(vulns)}}})


def run(stdin: str, record: Path) -> subprocess.CompletedProcess:
    return subprocess.run(["node", str(TOOL), str(record)], input=stdin, capture_output=True, text=True, check=False)


@pytest.fixture
def record(tmp_path):
    f = tmp_path / "record.md"
    f.write_text("# triage\n\n`left-pad` (GHSA-aaaa-bbbb-cccc): unreachable.\n`fflate`: unreachable.\n\n"
                 "```\naudit-baseline: critical=0 high=1 moderate=1\n```\n", encoding="utf-8")
    return f


def test_same_as_the_record_is_green(record):
    r = run(audit(left_pad="high", fflate="moderate"), record)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "high 1 (recorded 1)" in r.stdout


def test_more_highs_than_recorded_is_red(record):
    r = run(audit(left_pad="high", fflate="high"), record)
    assert r.returncode == 1
    assert "high 2 is above the recorded 1" in r.stdout


def test_a_critical_is_red(record):
    r = run(audit(left_pad="critical", fflate="moderate"), record)
    assert r.returncode == 1
    assert "critical 1 is above the recorded 0" in r.stdout


def test_an_unrecorded_high_package_is_red_even_at_the_same_count(record):
    r = run(audit(is_odd="high", fflate="moderate"), record)
    assert r.returncode == 1
    assert "is-odd (high) is not in the record" in r.stdout


def test_a_recorded_advisory_is_green(record):
    r = run(audit(left_pad=("high", ["GHSA-aaaa-bbbb-cccc"]), fflate="moderate"), record)
    assert r.returncode == 0, r.stdout + r.stderr


def test_a_new_advisory_on_a_recorded_package_is_red_even_at_the_same_count(record):
    r = run(audit(left_pad=("high", ["GHSA-aaaa-bbbb-cccc", "GHSA-xxxx-yyyy-zzzz"]), fflate="moderate"), record)
    assert r.returncode == 1
    assert "GHSA-xxxx-yyyy-zzzz (left-pad, high) is not in the record" in r.stdout


def test_fewer_than_recorded_is_green_with_a_note(record):
    r = run(audit(fflate="moderate"), record)
    assert r.returncode == 0
    assert "fewer than recorded" in r.stdout


def test_unreadable_input_is_exit_2(record, tmp_path):
    assert run("not json", record).returncode == 2
    (tmp_path / "bare.md").write_text("no baseline line\n", encoding="utf-8")
    assert run(audit(fflate="moderate"), tmp_path / "bare.md").returncode == 2


def test_the_committed_record_matches_the_committed_lock():
    """The record's baseline line parses and every high package it names is one the lock holds."""
    text = RECORD.read_text(encoding="utf-8")
    assert "audit-baseline: critical=0 high=9 moderate=4" in text
    lock = json.loads((REPO / "web" / "package-lock.json").read_text(encoding="utf-8"))["packages"]
    held = {k.rsplit("node_modules/", 1)[-1] for k in lock}
    for name in ("dompurify", "fflate", "image-size", "texture-compressor", "@loaders.gl/gltf", "monaco-editor"):
        assert f"`{name}`" in text and name in held, name
    for ghsa in ("GHSA-qm7q-q8h9-jg8q", "GHSA-hrxw-jjj6-2g2j", "GHSA-w3rx-r6r6-pgpr"):    # the high packages' own
        assert ghsa in text, ghsa
