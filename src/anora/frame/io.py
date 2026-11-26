"""Write a Frame to a folder and read it back.

Files (spec 3, `build/frame/`): units.parquet and grid.parquet (GeoParquet, EPSG:4326),
crosswalk.parquet and neighbours.parquet (plain Parquet), and frame.json describing the frame
(UTF-8, LF line endings, sorted keys).
"""
from __future__ import annotations

import json
from pathlib import Path

import geopandas as gpd
import pandas as pd

from .model import Frame

FILES = {"units": "units.parquet", "grid": "grid.parquet",
         "crosswalk": "crosswalk.parquet", "neighbours": "neighbours.parquet"}
META_FILE = "frame.json"
FORMAT_VERSION = 1


def frame_meta(frame: Frame) -> dict:
    """The contents of frame.json."""
    u = frame.units
    by_level = u.groupby("level").size()
    return {
        "format_version": FORMAT_VERSION,
        "country": frame.country,
        "provider": frame.provider,
        "version": frame.version,
        "crs": frame.crs,
        "geometry_crs": "EPSG:4326",
        "h3_res": int(frame.h3_res),
        "h3_parent_res": int(frame.h3_parent_res),
        "level_names": {str(k): v for k, v in frame.level_names.items()},
        "level_names_plural": {str(k): v for k, v in frame.level_names_plural.items()},
        "counts": {
            "units": len(u),
            "units_by_level": {str(int(k)): int(v) for k, v in by_level.items()},
            "grid": len(frame.grid),
            "crosswalk": len(frame.crosswalk),
            "neighbours": len(frame.neighbours),
            "assigned_by_nearest": int(frame.crosswalk["assigned_by_nearest"].sum()),
        },
    }


def write_frame(frame: Frame, dir) -> Path:
    """Write the four tables and frame.json into `dir` (created if needed). Returns the folder."""
    out = Path(dir)
    out.mkdir(parents=True, exist_ok=True)
    frame.units.to_parquet(out / FILES["units"], index=False)
    frame.grid.to_parquet(out / FILES["grid"], index=False)
    frame.crosswalk.to_parquet(out / FILES["crosswalk"], index=False)
    frame.neighbours.to_parquet(out / FILES["neighbours"], index=False)
    text = json.dumps(frame_meta(frame), sort_keys=True, indent=2, ensure_ascii=False) + "\n"
    with (out / META_FILE).open("w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    return out


def read_frame(dir) -> Frame:
    """Read a folder written by write_frame."""
    src = Path(dir)
    meta = json.loads((src / META_FILE).read_text(encoding="utf-8"))
    if meta.get("format_version") != FORMAT_VERSION:
        raise ValueError(f"{src / META_FILE}: format_version {meta.get('format_version')!r}, "
                         f"expected {FORMAT_VERSION}")
    return Frame(
        country=meta["country"],
        provider=meta["provider"],
        version=meta["version"],
        crs=meta["crs"],
        h3_res=int(meta["h3_res"]),
        h3_parent_res=int(meta["h3_parent_res"]),
        level_names={int(k): v for k, v in meta["level_names"].items()},
        level_names_plural={int(k): v for k, v in meta["level_names_plural"].items()},
        units=gpd.read_parquet(src / FILES["units"]),
        grid=gpd.read_parquet(src / FILES["grid"]),
        crosswalk=pd.read_parquet(src / FILES["crosswalk"]),
        neighbours=pd.read_parquet(src / FILES["neighbours"]),
    )
