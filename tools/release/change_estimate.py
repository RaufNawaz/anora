#!/usr/bin/env python3
"""The negative control of tools/check_wheel.sh (PLAN_1_0 A3): in a replication package's copy, one logged estimate
changed as a careful forger would change it, so that `anora verify` must FAIL it by running the test's script.

    python tools/release/change_estimate.py PACKAGE TEST_ID

PACKAGE is an unpacked package's folder (the one holding MANIFEST.sha256). The last term's b of test TEST_ID in
results/log.jsonl is multiplied by 1.01; that line and every line after it are sealed again (their hashes and "prev"
recomputed, anora.analysis.verify_log.seal), and MANIFEST.sha256 is written again, so the files and chain checks
still pass and only the rerun of the test's script can tell. Run it with the Python of the Anora being checked: it
uses that Anora's own seal and manifest writer. Writes into PACKAGE; never run it on a package you mean to keep.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

from anora.analysis.verify_log import seal
from anora.export.verify import write_manifest

FACTOR = 1.01


def main(argv: list[str] | None = None) -> str:
    folder, test_id = argv if argv is not None else sys.argv[1:]
    root = Path(folder)
    log = root / "results" / "log.jsonl"
    lines = log.read_text(encoding="utf-8").splitlines()
    objs = [json.loads(x) for x in lines]
    i = next((k for k, o in enumerate(objs) if o.get("id") == test_id and o.get("terms")), None)
    if i is None or i == 0:
        raise SystemExit(f"no test #{test_id} with estimates in {log}")
    term = objs[i]["terms"][-1]
    was = term["b"]
    term["b"] = was * FACTOR
    prev, out = objs[i - 1]["hash"], lines[:i]
    for o in objs[i:]:
        o.pop("hash", None)
        line = seal({**o, "prev": prev})
        prev = line[-66:-2]                         # a sealed line ends with "hash":"<64 hex>"}
        out.append(line)
    log.write_text("\n".join(out) + "\n", encoding="utf-8")
    write_manifest(root)
    said = (f"test #{test_id}: {term.get('key') or 'the last term'}'s b {was!r} times {FACTOR} = {term['b']!r} in "
            f"{log}; sealed again from line {i + 1}, MANIFEST.sha256 written again")
    print(said)
    return said


if __name__ == "__main__":
    main()
