"""JavaScript number semantics for the viewer ports, in one place.

The ports (linalg, models, robust, run, design, corr, curve, moran, geometry, analysis/flags) must give
the viewer's numbers bit for bit, so where Python and JavaScript disagree (a zero divisor raises, NaN
and an absent key are not falsy, Math.round rounds halves up) they call these instead of the builtins.
Two tests that sound alike are kept apart: `ok` is the viewer's ok(v), which passes any non-null
value that is not NaN or infinite (a string, a bool); `finite` passes only a finite real number.
"""
import math

import numpy as np

UNDEFINED = object()  # a key absent from a JavaScript object, where it differs from null


def truthy(v) -> bool:
    """JavaScript truthiness: a list or dict is true even when empty; None, undefined, False, 0, NaN and "" are false."""
    if v is None or v is False or v is UNDEFINED or v == "":
        return False
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        return v != 0 and not math.isnan(v)
    return True


def ok(v) -> bool:
    """The viewer's ok(v): not null and not NaN (0 is a value), nor infinite: the viewer lets ±Infinity through,
    and a design with one reads as nearly collinear."""
    return v is not None and not (isinstance(v, float) and not math.isfinite(v))


def finite(v) -> bool:
    """A finite real number (a bool is not one)."""
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def is_integer(v) -> bool:
    """Number.isInteger: 2.0 is an integer; NaN, infinities and non-numbers are not."""
    if isinstance(v, bool):
        return False
    if isinstance(v, int):
        return True
    return isinstance(v, float) and math.isfinite(v) and v.is_integer()


def js_round(x: float) -> int:
    """Math.round: the nearest integer, halves towards +infinity."""
    r = math.floor(x)
    return r + 1 if x - r >= 0.5 else r


def div(a, b) -> float:
    """a / b as JavaScript divides: a zero divisor gives an infinity or NaN rather than an error (a refit can
    leave one cluster or no residual degrees of freedom; the viewer reads that as no p)."""
    if b == 0:
        return math.nan if a == 0 or math.isnan(a) else math.copysign(math.inf, a) * math.copysign(1.0, b)
    return float(a) / float(b)


def sqrt(x) -> float:
    """Math.sqrt: NaN for a negative or NaN argument instead of raising."""
    x = float(x)
    return math.sqrt(x) if x >= 0 else math.nan


def js_max(*xs) -> float:
    """Math.max(...xs): NaN if any is NaN, -Infinity when empty."""
    m = -math.inf
    for x in xs:
        if math.isnan(x):
            return math.nan
        m = max(m, x)
    return m


def js_min(*xs) -> float:
    """Math.min(...xs): NaN if any is NaN, Infinity when empty."""
    m = math.inf
    for x in xs:
        if math.isnan(x):
            return math.nan
        m = min(m, x)
    return m


def sign(x) -> float:
    """Math.sign: -1, 0 or 1, and NaN for NaN (or a missing value), which differs from every sign."""
    if x is None or math.isnan(x):
        return math.nan
    return 1.0 if x > 0 else (-1.0 if x < 0 else 0.0)


def f64(c) -> np.ndarray:
    """A float64 copy, so the caller's column is never modified in place."""
    return np.array(c, dtype=np.float64)


def view(c) -> np.ndarray:
    """c as float64 without a copy when it already is (for reading only; f64 copies, for writing)."""
    return np.asarray(c, dtype=np.float64)
