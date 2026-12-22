"""The data the generated code carries, and the request sent to the Stata service.

Port of the viewer's testData, stataName, stataRequest, stataDataCsv and viewerResult
(viewer_index.html lines 6348-6433), with the helpers they read (oneLine 6352, SIGNL 3021,
clusterOf 3086, groupOk 3085, ST_PROTOCOL 5198).

The code carries its own data: every unit's id, its groups, and the columns the test reads, values
exactly as the viewer holds them, so it runs with nothing else downloaded.
"""
from __future__ import annotations

import math
import re

from anora.codegen.jsnum import js_str, to_precision
from anora.stats.context import Context

ST_PROTOCOL = 2  # the request format's version; the Stata service checks it
SIGNL = {"+": "positive", "-": "negative", "0": "no prediction"}

# C0 and C1 control characters, DEL, and the literal U+2028 / U+2029 line and paragraph separators.
_ONE_LINE = re.compile("[\u0000-\u001f\u007f-\u009f  ]+")

# A character a unit id may not hold. Ids are written inside quoted strings of generated Stata and R code and
# of CSV files, so a quote, backslash, comma, Stata macro character ($, `) or control character (a newline)
# could end the string and turn the rest of the id into code. Real codes (PK0101, PAK.1.2_1) hold none.
UNSAFE_ID = re.compile(r'["\\,$`\x00-\x1f\x7f-\x9f\u2028\u2029]')


def one_line(t) -> str:
    """A statement goes into a comment line, so nothing in it may start a new line."""
    return _ONE_LINE.sub(" ", str(t))


def js_len(s: str) -> int:
    """A JavaScript string's .length (UTF-16 code units)."""
    return len(s.encode("utf-16-le")) // 2


def _js_sort_key(s: str) -> bytes:
    """Array.prototype.sort() with no comparator orders strings by UTF-16 code units."""
    return s.encode("utf-16-be")


def signl(sign) -> str:
    """`${SIGNL[sign]}`: the key is the property name String(sign); a missing one prints undefined."""
    if sign is None:
        return "undefined"
    k = sign if isinstance(sign, str) else js_str(sign)
    return SIGNL.get(k, "undefined")


def cluster_of(se) -> str | None:
    """The viewer's clusterOf: 'cl_district' -> 'district', anything else -> None."""
    return se[3:] if isinstance(se, str) and se.startswith("cl_") else None


def group_ok(ctx: Context, g, u: str, fe: bool = False) -> bool:
    """The viewer's groupOk(g, u, fe)."""
    if not g:
        return True
    table = ctx.fe_at if fe else ctx.groups
    return isinstance(g, str) and g in ctx.groups and g in table and u in table[g]


def _num(v) -> str | None:
    """ok(v) && Number.isFinite(+v) ? String(+v) : null, for the numbers a table holds."""
    if v is None:
        return None
    if isinstance(v, bool):
        v = int(v)
    if not isinstance(v, (int, float)):
        raise TypeError(f"a table value must be a number or None, got {type(v).__name__}")
    if isinstance(v, float) and not math.isfinite(v):
        return None
    return js_str(v)


def test_data(ctx: Context, e: dict) -> dict:
    """The viewer's testData(e): {keys, groups, used, rows}."""
    s = e["spec"]
    if s.get("composite"):
        from anora.stats.design import ensure_composite

        ensure_composite(ctx, s["composite"], s["unit"])
    if s.get("places"):
        raise NotImplementedError("the places filter is not supported")
    u = s["unit"]
    keys: list[str] = []
    seq = [v["key"] for v in [s["y"], *s["x"], *s["c"]]]
    if s["model"] == "poisson" and s.get("exposure"):
        seq.append(s["exposure"])
    for k in seq:
        if k not in keys:
            keys.append(k)
    # The viewer's .sort().reverse(): for Pakistan, "province" before "district".
    groups = sorted((g for g in ctx.groups if group_ok(ctx, g, u)), key=_js_sort_key)[::-1]
    clv = cluster_of(s.get("se"))
    used = [g for g in groups if g == s.get("fe") or g == clv]
    gid = {g: ctx.group_of(g, u) for g in groups}
    t = ctx.tables[u]
    cols = [t.columns.get(k) for k in keys]
    rows = []
    # Row layout: [id, one id per group, one value per key], every cell a string or None (missing).
    for i, fid in enumerate(t.ids):
        row = [str(fid)]
        row.extend((gid[g][i] or None) for g in groups)  # an empty group id is missing too
        # The frame build refuses such ids; a frame built before it did is refused here, failing closed.
        bad = next((v for v in row if v is not None and UNSAFE_ID.search(v)), None)
        if bad is not None:
            raise ValueError(f"the unit id {bad!r} holds a quote, backslash, comma, $, ` or a line break, which "
                             "generated code cannot carry safely; rebuild the frame with ids without them")
        row.extend(_num(None if c is None else c[i]) for c in cols)
        rows.append(row)
    return {"keys": keys, "groups": groups, "used": used, "rows": rows}


def stata_name(k: str, i: int) -> str:
    """Stata names are at most 32 characters: a longer key is cut and numbered."""
    if js_len(k) <= 32:
        return k
    # 28 code units + "_v" + the number keeps it within 32 for up to 99 keys.
    head =k.encode("utf-16-le", "surrogatepass")[:56].decode("utf-16-le", "surrogatepass")  # k.slice(0, 28)
    return f"{head}_v{i + 1}"


def stata_request(ctx: Context, e: dict, extras) -> dict:
    """What the page sends the Stata service (protocol 2): the test as data, never as code."""
    s = e["spec"]
    T = test_data(ctx, e)
    short = {k: stata_name(k, i) for i, k in enumerate(T["keys"])}

    def v(x):
        """A variable as the request names it: its short Stata column and its transform."""
        return {"col": short.get(x["key"]), "tf": x.get("tf")}

    return {
        "protocol": ST_PROTOCOL,
        "test": {"id": e["id"], "unit": s["unit"]},
        "model": s["model"],
        "se": s["se"],
        "fe": s.get("fe") or None,
        "exposure": short[s["exposure"]] if s["model"] == "poisson" and s.get("exposure") else None,
        "y": v(s["y"]),
        "x": [v(x) for x in s["x"]],
        "c": [v(x) for x in s["c"]],
        "columns": [short[k] for k in T["keys"]],
        "groups": T["groups"],
        "rows": T["rows"],
        "extras": bool(extras),
    }


def stata_data_csv(q: dict) -> str:
    """The request's data as CSV, byte for byte as the service hashes it."""
    lines = [["id", *q["groups"], *q["columns"]], *q["rows"]]
    return "\n".join(",".join("" if v is None else v for v in r) for r in lines) + "\n"


def viewer_result(e: dict, c: str) -> list[str]:
    """The viewer's own estimates, as comment lines (comment marker c) under the code."""
    se = "seC" if e["spec"]["se"] == "classical" else "seR"
    seen: dict[str, int] = {}  # role -> count so far, naming terms x1, x2, c1 ... as the code does
    out = [f"{c} The viewer's estimates (N = {js_str(e['n'])}), which the code above reproduces:"]
    for t in e["terms"]:
        role = t["role"]
        if role == "const":
            nm = "constant"
        else:
            seen[role] = seen.get(role, 0) + 1
            nm = f"{role}{seen[role]}"
        out.append(f"{c}   {nm.ljust(9)} b = {to_precision(t['b'], 10)}   se = {to_precision(t[se], 10)}")
    return out
