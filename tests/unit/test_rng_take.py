"""mulberry32's take(m) gives the bits m calls give, and moves the state as they do; shuffle is unchanged."""
import math

from anora.stats.rng import mulberry32, shuffle


def test_take_is_the_calls():
    for seed in (0, 1, 2**32 - 1, -5, 123456789, 3.7):
        a, b = mulberry32(seed), mulberry32(seed)
        assert [a() for _ in range(500)] == b.take(500).tolist()
        assert a() == b() and b.take(3).tolist() == [a() for _ in range(3)] and b.take(0).size == 0


def test_shuffle_as_the_viewer():
    p, q = list(range(300)), list(range(300))
    shuffle(p, mulberry32(9))
    rnd = mulberry32(9)
    for i in range(len(q) - 1, 0, -1):                          # the viewer's loop
        j = math.floor(rnd() * (i + 1))
        q[i], q[j] = q[j], q[i]
    assert p == q
