"""A folder of hand-in zips for web/scripts/verify_course_lecturer.cjs (tools/ci/browser_checks.sh runs this):

    python tools/ci/course_zips.py LAB ZIPS

LAB is the forking-paths lab's project (`anora course lab LAB`); it is only read. ZIPS (new) gets three zips, each
handed in (anora.course.hand_in, verified first) from a student's project packed from LAB/course:
  ann.zip  welfare on clinics_per_10k (sample-1's specification, so a task made from sample-1 is met) and two tries
           at civic_index;
  ben.zip  one try at civic_index;
  cat.zip  ben's zip with one number in a log line changed after it was chained: not verified, not read.
"""
from __future__ import annotations

import json
import sys
import tempfile
import zipfile
from pathlib import Path

from anora import course as cs
from anora.api import Project
from anora.author import fixed

TRIES = {
    "ann": [("More clinics, higher welfare.", "welfare", "clinics_per_10k", "+"),
            ("More people, more civic participation.", "civic_index", "population", "+"),
            ("More clinics, more civic participation.", "civic_index", "n_clinics", "+")],
    "ben": [("More clinics, more civic participation.", "civic_index", "clinics_per_10k", "+")],
}


def edited(log: bytes) -> bytes:
    """The log with its first test's explanatory coefficient changed by 1 (its line's hash left as it was)."""
    lines = log.decode("utf-8").split("\n")
    i = next(k for k, x in enumerate(lines) if '"type":"test"' in x)
    o = json.loads(lines[i])
    next(t for t in o["terms"] if t["role"] == "x")["b"] += 1
    lines[i] = json.dumps(o, separators=(",", ":"), ensure_ascii=False)
    return "\n".join(lines).encode("utf-8")


def main(lab: Path, zips: Path) -> None:
    zips.mkdir(parents=True)
    with tempfile.TemporaryDirectory(prefix="anora-course-zips-") as tmp:
        for who, tries in TRIES.items():
            folder = Path(tmp) / who
            cs.pack(lab / cs.FOLDER, lab, folder)
            with fixed(who):
                for statement, y, x, sign in tries:
                    e = Project(folder).test(statement, y, x, sign)
                    assert not e.get("error"), e
            (zips / f"{who}.zip").write_bytes(cs.hand_in(folder)["zip"].read_bytes())
    with zipfile.ZipFile(zips / "ben.zip") as z, zipfile.ZipFile(zips / "cat.zip", "w", zipfile.ZIP_DEFLATED) as w:
        for m in z.infolist():
            data = z.read(m)
            if m.filename.endswith("results/log.jsonl"):
                data = edited(data)
            w.writestr(m, data)
    print(f"Written: {', '.join(sorted(p.name for p in zips.iterdir()))} in {zips}")


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__.split("\n\n")[1])
    main(Path(sys.argv[1]), Path(sys.argv[2]))
