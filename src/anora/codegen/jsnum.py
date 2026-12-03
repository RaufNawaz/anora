"""JavaScript number formatting, reproduced exactly.

The generated Stata and R code prints numbers the way the viewer's JavaScript did, so the text is
identical character for character:

- js_str(x)            String(x) and template literals: the shortest digits that round-trip,
                       `1` not `1.0`, `1e-7`, `1e+21`, `-0` as `0`, `NaN`, `Infinity`.
- to_precision(x, p)   x.toPrecision(p)
- to_fixed(x, d)       x.toFixed(d)
- to_exponential(x, d) x.toExponential(d); d=None is x.toExponential() (as many digits as needed)

The ECMAScript rules (Number::toString, sections 21.1.3.3-21.1.3.6) are applied to the exact
decimal value of the double, so rounding is "pick n closest to x; on a tie the larger n", which is
half away from zero on the magnitude.
"""
from __future__ import annotations

import math
from decimal import ROUND_HALF_UP, Decimal, localcontext

__all__ = ["js_str", "to_exponential", "to_fixed", "to_precision"]


def _nonfinite(x: float) -> str | None:
    """JavaScript's text for NaN and the infinities; None for a finite x."""
    if math.isnan(x):
        return "NaN"
    if math.isinf(x):
        return "Infinity" if x > 0 else "-Infinity"
    return None


def _num(x) -> float:
    """Number(x) for a bool or a number."""
    if isinstance(x, bool):
        return 1.0 if x else 0.0
    return float(x)


def _shortest(x: float) -> tuple[str, int]:
    """Shortest round-trip digits of |x| > 0 (no trailing zeros) and n, the decimal point position:
    |x| = 0.d1d2...dk * 10**n."""
    d = Decimal(repr(abs(x)))  # Python's repr is already the shortest round-trip form
    digits = "".join(map(str, d.as_tuple().digits)).rstrip("0")
    stripped = len(d.as_tuple().digits) - len(digits)
    exp = d.as_tuple().exponent + stripped        # |x| = int(digits) * 10**exp
    return digits, exp + len(digits)


def js_str(x) -> str:
    """String(x) for a JavaScript number."""
    if x is None:
        return "null"
    if isinstance(x, bool):
        return "true" if x else "false"
    x = _num(x)
    nf = _nonfinite(x)
    if nf is not None:
        return nf
    if x == 0:
        return "0"
    sign = "-" if x < 0 else ""
    s, n = _shortest(x)
    k = len(s)
    # Number::toString's cases, in the spec's order: an integer, a point inside the digits,
    # a leading "0.000", else exponential.
    if k <= n <= 21:
        return sign + s + "0" * (n - k)
    if 0 < n <= 21:
        return sign + s[:n] + "." + s[n:]
    if -6 < n <= 0:
        return sign + "0." + "0" * (-n) + s
    e = n - 1
    es = ("+" if e >= 0 else "-") + str(abs(e))
    if k == 1:
        return sign + s + "e" + es
    return sign + s[0] + "." + s[1:] + "e" + es


def _round_sig(a: float, p: int) -> tuple[str, int]:
    """Digits (exactly p of them) of the integer n with p digits closest to |a| / 10**(e-p+1), ties
    to the larger n, and the exponent e, for a > 0."""
    with localcontext() as ctx:
        # A double's exact decimal has at most ~770 significant digits; 1200 keeps every step exact.
        ctx.prec = 1200
        d = Decimal(a)
        e = d.adjusted()
        n = int(d.scaleb(p - 1 - e).quantize(Decimal(1), rounding=ROUND_HALF_UP))
        if n >= 10 ** p:  # rounding carried into a new digit (9.99 -> 10.0): shift one place
            n //= 10
            e += 1
    return str(n), e


def to_precision(x, p: int) -> str:
    """x.toPrecision(p)."""
    x = _num(x)
    nf = _nonfinite(x)
    if nf is not None:
        return nf
    if not 1 <= p <= 100:
        raise ValueError("toPrecision() argument must be between 1 and 100")
    sign = ""
    if x < 0:
        sign, x = "-", -x
    if x == 0:
        m, e = "0" * p, 0
    else:
        m, e = _round_sig(x, p)
        if e < -6 or e >= p:  # the spec's switch to exponential notation
            a, b = m[0], m[1:]
            mant = a + ("." + b if p != 1 else "")
            return sign + mant + "e" + ("+" if e >= 0 else "-") + str(abs(e))
    if e == p - 1:
        return sign + m
    if e >= 0:
        return sign + m[: e + 1] + "." + m[e + 1:]
    return sign + "0." + "0" * (-(e + 1)) + m


def to_fixed(x, f: int = 0) -> str:
    """x.toFixed(f)."""
    x = _num(x)
    if not 0 <= f <= 100:
        raise ValueError("toFixed() digits argument must be between 0 and 100")
    nf = _nonfinite(x)
    if nf is not None:
        return nf
    if abs(x) >= 1e21:
        return js_str(x)  # the spec falls back to ToString from 1e21 up
    sign = ""
    if x < 0:
        sign, x = "-", -x
    with localcontext() as ctx:
        ctx.prec = 1200  # exact, as in _round_sig
        n = int(Decimal(x).scaleb(f).quantize(Decimal(1), rounding=ROUND_HALF_UP))
    m = "0" if n == 0 else str(n)
    if f != 0:
        k = len(m)
        if k <= f:  # pad with leading zeros so at least one digit precedes the point
            m = "0" * (f + 1 - k) + m
            k = f + 1
        m = m[: k - f] + "." + m[k - f:]
    return sign + m


def to_exponential(x, f: int | None = None) -> str:
    """x.toExponential(f); f=None is x.toExponential()."""
    x = _num(x)
    nf = _nonfinite(x)
    if nf is not None:
        return nf
    if f is not None and not 0 <= f <= 100:
        raise ValueError("toExponential() argument must be between 0 and 100")
    sign = ""
    if x < 0:
        sign, x = "-", -x
    if x == 0:
        m, e = "0" * ((f or 0) + 1), 0
    elif f is None:
        m, n = _shortest(x)
        e = n - 1
    else:
        m, e = _round_sig(x, f + 1)
    if len(m) > 1:
        m = m[0] + "." + m[1:]
    return sign + m + "e" + ("+" if e >= 0 else "-") + str(abs(e))
