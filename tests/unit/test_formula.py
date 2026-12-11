"""The formula language (anora.formula): parsing with error positions, evaluation over a UnitTable with the
missing-value rules, the three emitters' lines and the LaTeX."""
from __future__ import annotations

import math

import pytest

from anora.formula import FormulaError, emit, evaluate, parse, to_latex
from anora.stats.context import UnitTable

T = UnitTable(unit="district", ids=list("ABCDEF"), names=list("ABCDEF"),
              columns={"a": [1, 2, 0, -1.5, None, 4], "b": [2, 0, 3, 2.5, 1, None], "c": [0, 1, 1, 0, None, 1]})


def ev(text):
    return evaluate(parse(text), T)


def close(got, want):
    return len(got) == len(want) and all(
        (g is None and w is None) or (g is not None and w is not None and math.isclose(g, w, rel_tol=1e-12, abs_tol=1e-15))
        for g, w in zip(got, want))


def test_parse_name_and_uses():
    f = parse("log_dens = log(pop / area_km2) + pop")
    assert f.name == "log_dens" and f.uses == ["pop", "area_km2"]


@pytest.mark.parametrize("text, at, msg", [
    ("x + 1", 2, "name, '=', then"),
    ("y = ", 4, "nothing"),
    ("y = a +", 7, "expected"),
    ("y = (a + b", 10, "closing bracket"),
    ("y = foo(a)", 4, "no function foo"),
    ("y = log(a, b)", 4, "log takes 1"),
    ("y = min(a)", 4, "min takes 2 or more"),
    ("y = a < b < c", 10, "two things at a time"),
    ("y = a = b", 6, "=="),
    ("y = a $ b", 6, "character"),
    ("1y = a", 0, "name"),
    ("y = a b", 6, "operator"),
    ("y = mean(2)", 4, "same for every unit"),                # R and Python would rank or scale one number
    ("y = if(sd(a) > 1, a, b)", 4, "same for every unit"),
])
def test_errors_say_where(text, at, msg):
    with pytest.raises(FormulaError, match=msg) as e:
        parse(text)
    assert e.value.at == at


def test_unknown_variable_at_its_position():
    with pytest.raises(FormulaError, match="no variable 'zz'") as e:
        ev("y = a + zz")
    assert e.value.at == 8


def test_arithmetic_and_missing():
    assert close(ev("y = a + b * 2"), [5, 2, 6, 3.5, None, None])
    assert close(ev("y = a / b"), [0.5, None, 0, -0.6, None, None])          # division by zero: missing
    assert close(ev("y = 1 / (a / b)"), [2, None, None, 1 / -0.6, None, None])  # no infinity passes through
    assert close(ev("y = -a ^ 2"), [-1, -4, 0, -2.25, None, -16])             # power before the minus
    assert close(ev("y = 2 ^ 3 ^ 2"), [512.0] * 6)                             # right to left
    assert close(ev("y = a - b - 1"), [-2, 1, -4, -5, None, None])
    assert close(ev("y = a ^ 0.5"), [1, math.sqrt(2), 0, None, None, 2])     # no root of a negative
    assert close(ev("y = b ^ -1"), [0.5, None, 1 / 3, 0.4, 1, None])
    assert close(ev("y = a ^ 0"), [1, 1, 1, 1, None, 1])                    # missing ^ 0 is missing, not 1
    assert close(ev("y = 1 ^ b"), [1, 1, 1, 1, 1, None])


def test_functions_and_domains():
    assert close(ev("y = log(a)"), [0, math.log(2), None, None, None, math.log(4)])
    assert close(ev("y = log1p(a)"), [math.log(2), math.log(3), 0, None, None, math.log(5)])
    assert close(ev("y = sqrt(a)"), [1, math.sqrt(2), 0, None, None, 2])
    assert close(ev("y = exp(a * 1000)"), [None, None, 1, 0, None, None])     # overflow: missing
    assert close(ev("y = exp(-1 / b)"), [math.exp(-0.5), None, math.exp(-1 / 3), math.exp(-0.4), math.exp(-1), None])
    assert close(ev("y = abs(a) + asinh(0)"), [1, 2, 0, 1.5, None, 4])
    assert close(ev("y = min(a, b)"), [1, 0, 0, -1.5, None, None])            # a missing input: missing
    assert close(ev("y = max(a, b, 1)"), [2, 2, 3, 2.5, None, None])
    assert close(ev("y = missing(a / b)"), [0, 1, 0, 0, 1, 1])


def test_comparisons_and_if():
    assert close(ev("y = a > b"), [0, 1, 0, 0, None, None])                    # missing, not Stata's "greater"
    assert close(ev("y = a <= 1"), [1, 0, 1, 1, None, 0])
    assert close(ev("y = a == 2"), [0, 1, 0, 0, None, 0])
    assert close(ev("y = if(c, a, b)"), [2, 2, 0, 2.5, None, 4])               # missing condition: missing
    assert close(ev("y = if(a > b, a, b)"), [2, 2, 3, 2.5, None, None])


def test_aggregates_as_stata_egen():
    a = [1, 2, 0, -1.5, 4]
    m, s = sum(a) / 5, math.sqrt(sum((x - sum(a) / 5) ** 2 for x in a) / 4)
    assert close(ev("y = mean(a)"), [m] * 6)                                   # every unit, as egen mean fills
    assert close(ev("y = sd(a)"), [s] * 6)
    assert close(ev("y = z(a)"), [(x - m) / s if x is not None else None for x in T.columns["a"]])
    assert close(ev("y = rank(b)"), [3, 1, 5, 4, 2, None])
    assert close(ev("y = rank(c)"), [1.5, 4, 4, 1.5, None, 4])                 # ties share the average rank
    assert close(ev("y = share(a)"), [x / 5.5 if x is not None else None for x in T.columns["a"]])
    assert close(ev("y = z(a - mean(a))"), ev("y = z(a)"))


def test_latex():
    assert to_latex(parse("lit_gap = male_lit - female_lit")) == r"\mathrm{lit\_gap} = \mathrm{male\_lit} - \mathrm{female\_lit}"
    assert to_latex(parse("y = log(pop / area)")) == r"\mathrm{y} = \ln\left(\frac{\mathrm{pop}}{\mathrm{area}}\right)"
    assert to_latex(parse("y = (a + b) ^ 2 * 1e-3")) == (
        r"\mathrm{y} = \left(\mathrm{a} + \mathrm{b}\right)^{2} \cdot 1 \times 10^{-3}")
    assert r"\begin{cases}" in to_latex(parse("y = if(a >= b, a, 0)")) and r"\geq" in to_latex(parse("y = a >= b"))
    assert to_latex(parse("y = sqrt(abs(a))")) == r"\mathrm{y} = \sqrt{\left|\mathrm{a}\right|}"


G = "(function(v) replace(v, !is.finite(v), NA))"      # R's guard: an infinity or NaN becomes NA


@pytest.mark.parametrize("lang, text, line", [
    ("stata", "lit_gap = male_lit - female_lit", "gen double lit_gap = male_lit - female_lit"),
    ("r", "lit_gap = male_lit - female_lit", "d$lit_gap <- d$male_lit - d$female_lit"),
    ("python", "lit_gap = male_lit - female_lit", 'd["lit_gap"] = d["male_lit"] - d["female_lit"]'),
    ("stata", "y = log(pop / area)", "gen double y = ln(pop / area)"),
    ("python", "y = log(pop / area)", 'd["y"] = np.log(d["pop"] / d["area"]).replace([np.inf, -np.inf], np.nan)'),
    ("r", "y = log(pop / area)", f"d$y <- {G}(log(d$pop / d$area))"),
    ("r", "y = 1 / (a / b)", f"d$y <- {G}(1 / {G}(d$a / d$b))"),           # an infinity never reaches 1 / x
    ("stata", "y = a > 2", "gen double y = cond(missing(a), ., a > 2)"),
    ("python", "y = a > 2", 'd["y"] = (d["a"] > 2).astype(float).where(pd.notna(d["a"]))'),
    ("r", "y = if(c, a, b)", "d$y <- ifelse(d$c != 0, d$a, d$b)"),
    ("stata", "y = min(a, b)", "gen double y = cond(missing(a, b), ., min(a, b))"),
    ("stata", "y = -a ^ 2", "gen double y = -(a ^ 2)"),
    ("stata", "y = a ^ b ^ c", "gen double y = a ^ (b ^ c)"),
    ("stata", "y = (a + b) * c - d / (e * f)", "gen double y = (a + b) * c - d / (e * f)"),
    ("python", "y = a ^ 2", 'd["y"] = np.float_power(d["a"], 2)'),
    ("python", "y = x * (1 / 4)", 'd["y"] = d["x"] * 0.25'),                  # numbers alone are worked out
    ("r", "y = a + log(0)", "d$y <- d$a + NA"),
    ("python", "y = rank(a)", 'd["y"] = d["a"].rank()'),
    ("r", "y = z(a)", "d$y <- as.numeric(scale(d$a))"),
])
def test_emit_lines(lang, text, line):
    assert emit(parse(text), lang) == line


def test_stata_egen_lines():
    lines = emit(parse("y = a - mean(a)"), "stata").split("\n")
    assert lines == ["tempvar _f1", "egen double `_f1' = mean(a)", "gen double y = a - `_f1'", "drop `_f1'"]
    lines = emit(parse("y = share(z(a))"), "stata").split("\n")
    assert lines == ["tempvar _f1 _f2", "egen double `_f1' = std(a)", "egen double `_f2' = total(`_f1')",
                     "gen double y = `_f1' / `_f2'", "drop `_f1' `_f2'"]
    lines = emit(parse("y = sd(c - b)"), "stata").split("\n")          # egen would read c - b as a range
    assert lines[1:3] == ["gen double `_f1' = c - b", "egen double `_f2' = sd(`_f1')"]
    with pytest.raises(ValueError):
        emit(parse("y = a"), "julia")
