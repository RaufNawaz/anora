"""A formula's value for every unit of a UnitTable: the reference the three emitters' lines are checked against.

Missing values, the same in all four (Anora, Stata, R, Python):

- An operator or function with a missing input gives missing, and so does any step whose result is not a finite
  number: division by zero, `log` of zero or less, `log1p` of -1 or less, `sqrt` of a negative, a negative number to
  a fractional power, zero to a negative power, `exp` too large. `^` with a missing side is missing even where numpy
  and R give 1 (missing ^ 0, 1 ^ missing). Each step is checked, so no infinity passes on
  (1 / (x / 0) is missing, not 0). This is Stata's own rule; the R and Python lines turn infinities into missing.
- A comparison with a missing side is missing (Stata itself would call missing greater than any number).
  `if(c, a, b)` is missing where c is. `min` and `max` of several values are missing where any value is.
- `missing(x)` is 1 where x is missing and 0 elsewhere; never missing itself.
- `z`, `mean`, `sd`, `rank` and `share` work over the whole column, as Stata's egen std, mean, sd, rank and total do:
  missing values are left out of the computation; `mean` and `sd` fill every unit, the missing ones too; `z`,
  `rank` and `share` are missing where x is. `sd` divides by n - 1 and is missing below two values. `rank` gives
  1 to the smallest and tied values their average rank. `share` is x over the total of x, missing where the
  total is 0.
"""
from __future__ import annotations

import numpy as np
from scipy.stats import rankdata

from anora.formula.parse import Formula, FormulaError, Node
from anora.stats.context import UnitTable

_UNARY = {"log": np.log, "log1p": np.log1p, "asinh": np.arcsinh, "exp": np.exp, "sqrt": np.sqrt, "abs": np.abs,
          "neg": np.negative}
_BINARY = {"+": np.add, "-": np.subtract, "*": np.multiply, "/": np.divide, "^": np.power}
_COMPARE = {"==": np.equal, "!=": np.not_equal, "<": np.less, "<=": np.less_equal, ">": np.greater,
            ">=": np.greater_equal}


def evaluate(f: Formula, table: UnitTable) -> list[float | None]:
    """f's value for each unit of the table, in the table's order; None where missing. FormulaError, at the name's
    position, for a variable the table does not hold."""
    with np.errstate(all="ignore"):
        v = _ev(f.tree, table)
    return [None if np.isnan(x) else float(x) for x in np.broadcast_to(v, (len(table),))]


def _column(table: UnitTable, n: Node) -> np.ndarray:
    """A variable's values as floats, NaN where missing."""
    if n.value not in table.columns:
        raise FormulaError(f"no variable {n.value!r} at this level", n.at)
    return np.array([np.nan if x is None else x for x in table.columns[n.value]], dtype=float)


def _ev(n: Node, t: UnitTable) -> np.ndarray:
    """The node's values: an array over the units (a 0-d array for a number), NaN where missing, never infinite."""
    if n.op == "num":
        return np.array(float(n.value))
    if n.op == "var":
        return _column(t, n)
    xs = [_ev(a, t) for a in n.args]
    if n.op in _UNARY:
        r = _UNARY[n.op](xs[0])
    elif n.op in _BINARY:
        # numpy, like R, says nan ** 0 == 1 ** nan == 1; Stata and the rule say missing
        r = np.where(np.isnan(xs[0]) | np.isnan(xs[1]), np.nan, _BINARY[n.op](xs[0], xs[1]))
    elif n.op in _COMPARE:
        r = np.where(np.isnan(xs[0]) | np.isnan(xs[1]), np.nan, _COMPARE[n.op](xs[0], xs[1]))
    elif n.op in ("min", "max"):
        r = (np.min if n.op == "min" else np.max)(np.stack(np.broadcast_arrays(*xs)), axis=0)  # NaN wins
    elif n.op == "if":
        r = np.where(np.isnan(xs[0]), np.nan, np.where(xs[0] != 0, xs[1], xs[2]))
    elif n.op == "missing":
        r = np.isnan(xs[0]).astype(float)
    else:
        r = _aggregate(n.op, xs[0])                      # parse saw to it that xs[0] is a column
    r = np.asarray(r, dtype=float)
    return np.where(np.isfinite(r), r, np.nan)


def _aggregate(op: str, x: np.ndarray) -> np.ndarray:
    """z, mean, sd, rank or share of a column over its values that are not missing (Stata's egen)."""
    ok = ~np.isnan(x)
    vals = x[ok]
    if op == "rank":
        r = np.full(len(x), np.nan)
        r[ok] = rankdata(vals)                           # ties get their average rank
        return r
    if op == "share":
        return x / vals.sum()
    m = vals.mean() if len(vals) else np.nan
    sd = vals.std(ddof=1) if len(vals) > 1 else np.nan
    return {"mean": np.full(len(x), m), "sd": np.full(len(x), sd), "z": (x - m) / sd}[op]
