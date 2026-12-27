"""Compares a folder of re-recorded goldens with the recorded ones, file by file, and says how each differs
(docs/PLAN_1_0.md A14's check of make_goldens.cjs; docs/findings/synthetic_goldens_2026-12.md).

For every file the manifest lists (sha256sum's format, as tests/parity/pakistan/GOLDEN.sha256): whether the
re-recorded file has the manifest's SHA-256 (byte for byte); if not, whether its JSON text is the same (a .gz file
holds the same text in other bytes: the gzip header names the operating system and zlib builds deflate differently);
if not, the leaves that differ: how many, the largest relative difference among numbers, and every leaf that differs
by more than --last-bit (default relative 1e-11, well above a last-bit move) or is not a number. Nothing is judged
here: a difference is reported, never fixed. Standard library only.

Usage, from the repository root:
    python tools/goldens/compare_goldens.py tests/parity/pakistan/GOLDEN.sha256 OUT
"""
from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import sys
from pathlib import Path


def _text(p: Path) -> bytes:
    b = p.read_bytes()
    return gzip.decompress(b) if p.suffix == ".gz" else b.replace(b"\r\n", b"\n")


def leaves(a, b, path: str = "", out: list | None = None) -> list[tuple[str, object, object]]:
    """Every (path, recorded, re-recorded) leaf that differs."""
    out = [] if out is None else out
    if isinstance(a, dict) and isinstance(b, dict):
        for k in sorted(set(a) | set(b)):
            if k not in a or k not in b:
                out.append((f"{path}.{k}", a.get(k, "<absent>"), b.get(k, "<absent>")))
            else:
                leaves(a[k], b[k], f"{path}.{k}", out)
    elif isinstance(a, list) and isinstance(b, list) and len(a) == len(b):
        for i, (x, y) in enumerate(zip(a, b)):
            leaves(x, y, f"{path}[{i}]", out)
    elif a != b or type(a) is not type(b):
        out.append((path, a, b))
    return out


def rel(a, b) -> float | None:
    """The relative difference of two numbers, or None when either is not a number."""
    num = (int, float)
    if isinstance(a, bool) or isinstance(b, bool) or not isinstance(a, num) or not isinstance(b, num):
        return None
    m = max(abs(a), abs(b))
    return abs(a - b) / m if m else 0.0


def _short(v, n: int = 100) -> str:
    r = repr(v)
    return r if len(r) <= n else r[:n] + f"... ({len(r)} characters)"


def compare(manifest: Path, out: Path, last_bit: float = 1e-11) -> tuple[dict[str, int], list[str]]:
    """({status: count}, report lines) for the files the manifest lists, recorded beside it under golden/."""
    golden = manifest.parent / "golden"
    rows = (x.split("  ", 1) for x in manifest.read_text(encoding="utf-8").splitlines() if x.strip())
    counts: dict[str, int] = {}
    lines = []
    for want, name in rows:
        p = out / name
        if not p.is_file():
            status, detail = "missing", []
        elif hashlib.sha256(p.read_bytes()).hexdigest() == want:
            status, detail = "byte for byte", []
        elif _text(p) == _text(golden / name):
            status, detail = "same JSON text, other bytes", []
        else:
            diff = leaves(json.loads(_text(golden / name)), json.loads(_text(p)))
            rs = [r for _, a, b in diff if (r := rel(a, b)) is not None]
            big = [(k, a, b) for k, a, b in diff if (r := rel(a, b)) is None or r > last_bit]
            status = "last-bit differences only" if not big else "differs"
            detail = [(f"    {len(diff)} leaves differ; largest relative difference among numbers "
                      f"{max(rs) if rs else 0:.3g}; {len(big)} beyond relative {last_bit:g} or not numbers")]
            detail += [f"      {k}: {_short(a)} recorded, {_short(b)} now" for k, a, b in big[:20]]
            if len(big) > 20:
                detail.append(f"      ... and {len(big) - 20} more")
        counts[status] = counts.get(status, 0) + 1
        lines += [f"{name}: {status}", *detail]
    return counts, lines


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("manifest", type=Path, help="a GOLDEN.sha256, beside the golden/ folder it lists")
    ap.add_argument("out", type=Path, help="the folder make_goldens.cjs wrote (its OUT)")
    ap.add_argument("--last-bit", type=float, default=1e-11)
    a = ap.parse_args(argv)
    counts, lines = compare(a.manifest, a.out, a.last_bit)
    print("\n".join(lines))
    print("compare goldens: " + ", ".join(f"{n} {s}" for s, n in sorted(counts.items(), key=lambda x: -x[1])))
    return 0 if set(counts) == {"byte for byte"} else 1


if __name__ == "__main__":
    sys.exit(main())
