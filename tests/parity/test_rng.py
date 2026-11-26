"""rng.mulberry32 and rng.shuffle against the viewer's recorded output: exact."""
import goldens

from anora.stats import rng

P = goldens.load("primitives.json")


def test_mulberry32_first50_exact():
    rnd = rng.mulberry32(20261030)
    got = [rnd() for _ in range(50)]
    assert got == P["mulberry32_seed_20261030_first50"]


def test_shuffle_exact():
    p = list(range(20))
    assert rng.shuffle(p, rng.mulberry32(20261030)) is None
    assert p == P["shuffle_0to19_seed_20261030"]


def test_generators_are_independent():
    a, b = rng.mulberry32(7), rng.mulberry32(7)
    xs = [a() for _ in range(5)]
    assert xs == [b() for _ in range(5)]
    assert all(0 <= x < 1 for x in xs)
