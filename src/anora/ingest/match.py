"""Matching a dataset's keys to the units of one level.

Each source row is identified by its key and, when a parent-name column is given, that column's
text (the same name can be a unit under two parents). Its match, in this order:

    confirmed / rejected   a person's saved verdict (matches/<key>.tsv), replayed as it is
    exact_code             by code: the key equals a unit_id (after trimming spaces)
    exact_name             by name: the normalised key equals the normalised name or one of the
                           alternative names (name_alt, "|"-separated) of exactly one unit; when
                           several units carry it, the parent column picks the one whose parent's
                           name matches, and only then
    ambiguous              the name belongs to several units and nothing tells them apart
    unmatched              no exact match. Up to three suggestions (difflib ratio >= 0.6) are listed
                           for a person to confirm; a suggestion is never accepted automatically

A unique exact name whose parent contradicts the parent column is not accepted either: it is
unmatched, with that unit as a suggestion. A person can map a parent value the frame spells
differently ("West" for Westprovinz) for the rows of one file (anora.ingest.recipe.map_parent): for
those rows the parent column then stands for that unit, and the exact-name rule above is applied as
it is; a fuzzy name stays a suggestion. Normalising: Unicode NFKD, accents removed, case folded,
every run of punctuation or spaces made one space.
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from difflib import SequenceMatcher

import pandas as pd

from anora import project as proj

HOW = ("exact_code", "exact_name", "confirmed", "rejected", "unmatched", "ambiguous")
MATCHED = ("exact_code", "exact_name", "confirmed")
VERDICTS = ("confirmed", "rejected")
SUGGESTIONS = 3
SUGGEST_CUTOFF = 0.6


def normalise(text) -> str:
    """A name for comparing: NFKD, accents stripped, case-folded, punctuation and spaces one space."""
    t = unicodedata.normalize("NFKD", str(text))
    t = "".join(c for c in t if not unicodedata.combining(c)).casefold()
    return " ".join(re.sub(r"[\W_]+", " ", t).split())


def alt_names(value) -> list[str]:
    """name_alt as the frame stores it: None, or names separated by "|"."""
    if value is None or (isinstance(value, float) and pd.isna(value)) or value is pd.NA:
        return []
    return [x.strip() for x in str(value).split("|") if x.strip() and x.strip() != "NA"]


@dataclass
class LevelUnits:
    """The units of one level, indexed for matching."""
    level: int
    names: dict[str, str]                      # unit_id -> name
    parent_names: dict[str, str]               # unit_id -> its parent's name ("" at level 0)
    by_name: dict[str, list[str]] = field(default_factory=dict)      # normalised name -> unit_ids
    parent_norms: dict[str, set[str]] = field(default_factory=dict)  # unit_id -> parent's names, normalised
    name_choices: list[tuple[str, str]] = field(default_factory=list)  # (normalised name, unit_id)
    parent_ids: dict[str, str] = field(default_factory=dict)     # unit_id -> its parent's unit_id
    parent_units: dict[str, str] = field(default_factory=dict)   # the level above: unit_id -> name
    parent_by_name: set[str] = field(default_factory=set)        # the level above's names, normalised

    @property
    def ids(self) -> list[str]:
        """The level's unit ids, in the frame's order."""
        return list(self.names)


def level_units(units: pd.DataFrame, level: int) -> LevelUnits:
    """Index the units table (unit_id, level, name, name_alt, parent_id) at `level`."""
    u = units[units["level"] == level]
    if u.empty:
        levels = ", ".join(str(int(x)) for x in sorted(units["level"].unique()))
        raise proj.ProjectError(f"the frame has no level {level}; its levels are {levels}")
    up = units[units["level"] == level - 1]
    parent_rows = {str(i): (n, a) for i, n, a in zip(up["unit_id"], up["name"], up["name_alt"], strict=True)}
    lu = LevelUnits(level=level, names={}, parent_names={})
    for pid, (pname, palt) in parent_rows.items():
        lu.parent_units[pid] = "" if pname is None else str(pname)
        lu.parent_by_name |= {normalise(x) for x in [pname or "", *alt_names(palt)] if x}
    for uid, name, alt, pid in zip(u["unit_id"], u["name"], u["name_alt"], u["parent_id"], strict=True):
        uid = str(uid)
        lu.names.setdefault(uid, "" if name is None else str(name))
        pname, palt = parent_rows.get(str(pid), ("", None)) if pid is not None else ("", None)
        lu.parent_names[uid] = "" if pname is None else str(pname)
        lu.parent_ids[uid] = "" if pid is None else str(pid)
        lu.parent_norms[uid] = {normalise(x) for x in [pname or "", *alt_names(palt)] if x}
        for n in {normalise(x) for x in [name or "", *alt_names(alt)] if x}:
            if n and uid not in lu.by_name.setdefault(n, []):
                lu.by_name[n].append(uid)
                lu.name_choices.append((n, uid))
    return lu


def read_level_units(project: proj.Project, level: int) -> LevelUnits:
    """`level_units` on the project's built frame; ProjectError when none is built."""
    from anora.frame.io import FILES
    path = project.frame_dir / FILES["units"]
    if not path.is_file():
        raise proj.ProjectError(f"no frame has been built in {project.frame_dir}; run `anora frame build` first")
    units = pd.read_parquet(path, columns=["unit_id", "level", "name", "name_alt", "parent_id"])
    units = units.astype(object).where(units.notna(), None)   # NaN -> None, as level_units expects
    return level_units(units, level)


def _brief(lu: LevelUnits, uid: str, ratio: float) -> dict:
    """One suggestion as a match row lists it: the unit, its parent's name and the difflib ratio."""
    return {"unit_id": uid, "name": lu.names.get(uid, ""), "parent_name": lu.parent_names.get(uid, ""),
            "ratio": round(ratio, 3)}


def suggest(lu: LevelUnits, key: str, by: str, n: int = SUGGESTIONS, cutoff: float = SUGGEST_CUTOFF) -> list[dict]:
    """Up to `n` units whose code (by code) or name (by name) is closest to `key`, each with its
    difflib ratio, best first. Never a match: a person confirms one or none."""
    target = key.strip().casefold() if by == "code" else normalise(key)
    choices = [(uid.casefold(), uid) for uid in lu.names] if by == "code" else lu.name_choices
    best: dict[str, float] = {}
    s = SequenceMatcher()
    s.set_seq2(target)          # SequenceMatcher caches its second sequence
    for text, uid in choices:
        s.set_seq1(text)
        # The two quick ratios are upper bounds of ratio(): cheap filters before the full comparison.
        if s.real_quick_ratio() >= cutoff and s.quick_ratio() >= cutoff:
            r = s.ratio()
            if r >= cutoff and r > best.get(uid, 0.0):
                best[uid] = r
    ranked = sorted(best.items(), key=lambda kv: (-kv[1], kv[0]))[:n]
    return [_brief(lu, uid, r) for uid, r in ranked]


def known_parent(lu: LevelUnits, parent: str) -> bool:
    """True when the parent column's text is the name (or an alternative name) of a unit one level up."""
    return normalise(parent) in lu.parent_by_name


def match_one(lu: LevelUnits, key: str, parent: str, by: str, verdict: dict | None = None,
              mapped: str | None = None) -> dict:
    """One source row's match (see the module's docstring). `verdict`: a saved row of
    matches/<key>.tsv, used when its `how` is confirmed or rejected. `mapped`: the unit one level up
    that a person mapped this row's parent value to, or None."""
    row = {"source_key": key, "source_parent": parent, "how": "unmatched", "unit_id": "", "unit_name": "",
           "parent_name": "", "suggestions": [], "note": "", "decided": "", "by": ""}

    def landed(how: str, uid: str, note: str = "") -> dict:
        """The row matched to unit `uid` by `how`."""
        return {**row, "how": how, "unit_id": uid, "unit_name": lu.names.get(uid, ""),
                "parent_name": lu.parent_names.get(uid, ""), "note": note}

    if verdict is not None and verdict.get("how") in VERDICTS:
        decided = {"decided": verdict.get("decided", ""), "by": verdict.get("by", "")}
        if verdict["how"] == "rejected":
            return {**row, "how": "rejected", **decided}
        uid = verdict.get("unit_id", "")
        if uid in lu.names:
            return {**landed("confirmed", uid), **decided}
        row["note"] = f"confirmed as {uid!r}, which is not a unit at level {lu.level}"
    if by == "code":
        if key.strip() in lu.names:
            return landed("exact_code", key.strip())
        return {**row, "suggestions": suggest(lu, key, by)}
    cands = lu.by_name.get(normalise(key), [])
    if parent and mapped:
        fits = [u for u in cands if lu.parent_ids.get(u) == mapped]
        if len(fits) == 1:
            return {**landed("exact_name", fits[0], f"the parent {parent!r} mapped to "
                                                    f"{lu.parent_units.get(mapped, mapped)!r} by a person"),
                    "parent_map": mapped}
    if parent:
        pn = normalise(parent)
        fits = [u for u in cands if pn in lu.parent_norms.get(u, set())]
        if len(fits) == 1:
            return landed("exact_name", fits[0], "resolved by the parent column" if len(cands) > 1 else "")
        if len(cands) == 1:
            return {**row, "note": f"the name is {lu.names[cands[0]]!r} under {lu.parent_names[cands[0]]!r}, "
                                   f"not under {parent!r}",
                    "suggestions": [_brief(lu, cands[0], 1.0)]}
        if len(fits) > 1:
            cands = fits
    if len(cands) == 1:
        return landed("exact_name", cands[0])
    if len(cands) > 1:
        return {**row, "how": "ambiguous", "suggestions": [_brief(lu, u, 1.0) for u in cands],
                "note": f"{len(cands)} units carry this name"
                        + ("; the parent column does not tell them apart" if parent else
                           "; a parent-name column would tell them apart")}
    return {**row, "suggestions": suggest(lu, key, by)}


def match_keys(lu: LevelUnits, keys: list[tuple[str, str]], by: str,
               verdicts: dict[tuple[str, str], dict] | None = None,
               mapped: dict[tuple[str, str], str] | None = None) -> list[dict]:
    """Every distinct (key, parent) pair matched, in the order first seen. `mapped`: (key, parent) ->
    the unit one level up a person mapped that row's parent value to."""
    verdicts, mapped = verdicts or {}, mapped or {}
    out, seen = [], set()
    for k in keys:
        if k not in seen:
            seen.add(k)
            out.append(match_one(lu, k[0], k[1], by, verdicts.get(k), mapped.get(k)))
    return out
