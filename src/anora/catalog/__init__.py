"""Public sub-national tables known to link to a project's units (datasets.toml, tracked).

Each `[[dataset]]` names a file at a stable URL, the boundary provider whose unit codes (or names) its
key column holds, the level, one key value in the file (`example`), whether the licence lets a project
pass the file on (`redistributable`), and how it was verified: fetched on `verified.date` and imported
into the frame `verified.frame`, with `verified.matched` keys matched. `entries(country, provider,
unit_ids)` is what a project can add with one click (`anora data catalog`, the Add data form's
"Public datasets").
"""
from __future__ import annotations

import re
import tomllib
from pathlib import Path

from anora.ingest.table import FORMATS, KEY_RE

PATH = Path(__file__).with_name("datasets.toml")

FIELDS = {"id": str, "title": str, "publisher": str, "licence": str, "licence_url": str, "redistributable": bool,
          "url": str, "page": str, "countries": list, "provider": str, "level": int, "key": str, "by": str,
          "example": str, "description": str, "verified": dict}
VERIFIED = ("date", "frame", "matched")
ISO3_RE = re.compile(r"^[A-Z]{3}$")


def problems(entries: list) -> list[str]:
    """Every way the entries break the schema above, one line each ([] when they do not)."""
    out, seen = [], set()
    for i, e in enumerate(entries):
        where = f"dataset {i + 1} ({e.get('id', '?')})" if isinstance(e, dict) else f"dataset {i + 1}"
        if not isinstance(e, dict):
            out.append(f"{where}: not a table")
            continue
        n = len(out)
        for name, kind in FIELDS.items():
            v = e.get(name)
            # bool is an int to isinstance; a level of true is a mistake, not a level.
            if not isinstance(v, kind) or (kind is int and isinstance(v, bool)) or v in ("", [], {}):
                out.append(f"{where}: {name} must be a non-empty {kind.__name__}")
        out += [f"{where}: unknown field {k!r}" for k in e if k not in FIELDS]
        if len(out) > n:              # the checks below need every field present and of its type
            continue
        if not KEY_RE.match(e["id"]):
            out.append(f"{where}: id must be a dataset key (lower-case letters, digits, '_' or '-')")
        if e["id"] in seen:
            out.append(f"{where}: id used twice")
        seen.add(e["id"])
        if not e["url"].startswith("https://") or Path(e["url"].split("?")[0]).suffix.lower() not in FORMATS:
            out.append(f"{where}: url must be https and end in {', '.join(FORMATS)}")
        if not all(isinstance(c, str) and ISO3_RE.match(c) for c in e["countries"]):
            out.append(f"{where}: countries must be ISO3 codes such as PAK")
        if e["by"] not in ("code", "name"):
            out.append(f"{where}: by must be code or name")
        if e["level"] < 0:
            out.append(f"{where}: level must be 0 or more")
        if any(not e["verified"].get(k) for k in VERIFIED):
            out.append(f"{where}: verified needs {', '.join(VERIFIED)}")
    return out


def load(path: Path = PATH) -> list[dict]:
    """Every entry of the catalog; ValueError listing the problems when it breaks the schema."""
    with Path(path).open("rb") as f:
        entries = tomllib.load(f).get("dataset", [])
    bad = problems(entries)
    if bad:
        raise ValueError(f"{path}: " + "; ".join(bad))
    return entries


def entries(country: str, provider: str, unit_ids: dict[int, set[str]] | None = None,
            path: Path = PATH) -> list[dict]:
    """The entries whose keys hold this country's units as this boundary provider codes or names them.

    `unit_ids` ({level: ids}, the project's frame): a by-code entry is kept only when its `example`
    key is a unit at its level, because a provider can recode its units between versions (OCHA's
    December 2026 COD-AB gave Nepal NPL.001.001 where it had NP0101)."""
    return [e for e in load(path) if country.upper() in e["countries"] and e["provider"] == provider
            and (unit_ids is None or e["by"] != "code" or e["example"] in unit_ids.get(e["level"], set()))]


def provenance(url: str, publisher: str | None = None, licence: str | None = None) -> dict:
    """fetch_url's publisher, licence and licence_url for a URL: as given, else its catalog entry's, else blank."""
    known = next((e for e in load() if e["url"] == url), {})
    return {"publisher": publisher or known.get("publisher", ""), "licence": licence or known.get("licence", ""),
            "licence_url": "" if licence else known.get("licence_url", "")}


def for_project(project) -> list[dict]:
    """`entries` for a project, checked against its built frame's unit ids (unchecked when none is built)."""
    import pandas as pd

    from anora.frame.io import FILES
    path = project.frame_dir / FILES["units"]
    ids = None
    if path.is_file():
        units = pd.read_parquet(path, columns=["unit_id", "level"])
        ids = {int(lv): set(map(str, g["unit_id"])) for lv, g in units.groupby("level")}
    return entries(project.country, project.provider, ids)
