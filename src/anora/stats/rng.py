"""The viewer's seeded generator (mulberry32) and shuffle (viewer_index.html 3523-3540).

JavaScript does this arithmetic on 32-bit integers (`|0`, `>>>`, `Math.imul`). Here every value is
kept as an unsigned 32-bit integer, masked after each operation; the bit patterns are the same.
"""
import math

import numpy as np

_M = 0xFFFFFFFF


def _to_uint32(a) -> int:
    """ToUint32 of a JavaScript number (the bits of `a | 0`)."""
    if isinstance(a, bool):
        a = int(a)
    if isinstance(a, float):
        if not math.isfinite(a):
            return 0
        a = math.trunc(a)
    return int(a) & _M


def _imul(a: int, b: int) -> int:
    """Math.imul: the low 32 bits of the product (same bits signed or unsigned)."""
    return (a * b) & _M


def mulberry32(seed):
    """Returns a function of no arguments giving the next number in [0, 1); its `take(m)` gives the next m
    at once (the state only adds 0x6D2B79F5 a step, so draw i is a function of i: the same bits, in numpy)."""
    state = _to_uint32(seed)

    def rnd() -> float:
        """The next number in [0, 1)."""
        nonlocal state
        a = (state + 0x6D2B79F5) & _M  # mulberry32's Weyl increment (Tommy Ettinger's constants)
        state = a
        # JavaScript's >>> on uint32 is Python's >> on a non-negative int, so the shifts match.
        t = _imul(a ^ (a >> 15), 1 | a)
        t = ((t + _imul(t ^ (t >> 7), 61 | t)) & _M) ^ t
        return ((t ^ (t >> 14)) & _M) / 4294967296  # / 2^32 maps the uint32 into [0, 1)

    def take(m: int) -> np.ndarray:
        """The next m numbers at once: the same as m calls of rnd()."""
        nonlocal state
        M = np.uint64(_M)
        a = (np.uint64(state) + np.arange(1, m + 1, dtype=np.uint64) * np.uint64(0x6D2B79F5)) & M
        if m:
            state = int(a[-1])
        t = ((a ^ (a >> np.uint64(15))) * (np.uint64(1) | a)) & M
        t = ((t + (((t ^ (t >> np.uint64(7))) * (np.uint64(61) | t)) & M)) & M) ^ t
        return ((t ^ (t >> np.uint64(14))) & M).astype(np.float64) / 4294967296

    rnd.take = take
    return rnd


def shuffle(p, rnd):
    """Fisher-Yates shuffle of the list p in place, from the last position down."""
    if len(p) < 2:
        return
    js = np.floor(rnd.take(len(p) - 1) * np.arange(len(p), 1, -1)).astype(np.int64).tolist()
    for i, j in zip(range(len(p) - 1, 0, -1), js, strict=True):
        p[i], p[j] = p[j], p[i]
