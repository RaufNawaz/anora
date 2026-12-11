"""A formula as code: the line that makes the variable in Stata, R or Python, equal to anora.formula.evaluate.

The table is the one Anora hands a code file (anora.workbench): Stata's dataset in memory, a data frame `d` in R, a
pandas DataFrame `d` in Python with numpy as np and pandas as pd. Each language is made to follow evaluate's
missing-value rules where its own differ:

- Stata gives missing for division by zero, the log of zero and the rest, but calls missing greater than any number
  and lets min and max skip it: comparisons, min and max are wrapped in cond(missing(...), ., ...), if is
  cond(c, a, b, .). z, mean, sd, rank and share are egen std, mean, sd, rank and total into temporary variables,
  so the line is several lines then (tempvar, gen and egen..., gen, drop). egen's argument is one variable, made
  by gen first when it is an expression: egen reads sd(c - c), and even sd((c - c)), as the range of variables c-c.
- R and Python give infinities where Stata gives missing. An infinity is turned into missing wherever it could
  become a finite number further on (the denominator of /, both sides of ^, exp's argument, comparisons, if's
  condition, min, max, missing and the column functions) and at the end, and nowhere else, so the usual line stays
  plain. shortcut: + - *, and ^ to a fixed positive power, overflowing past 1e308 give an infinity in R and Python
  where Stata gives missing; values that large are not research data.
- numpy and R say missing ^ 0 and 1 ^ missing are 1: a ^ whose exponent is not a fixed non-zero number is masked.
- Numbers alone are worked out here (1 / 4 is written 0.25, log(0) missing), so no language divides a number by
  zero itself (Python would raise).
"""
from __future__ import annotations

import math

import numpy as np

from anora.formula.evaluate import _ev
from anora.formula.parse import AGGREGATES, COMPARISONS, Formula, Node, varies, walk

LANGUAGES = ("stata", "r", "python")
PREC = {"cmp": 1, "+": 2, "-": 2, "*": 3, "/": 3, "neg": 4, "^": 5}
ATOM = 9                                               # a name, a number or a function call: never bracketed
PRODUCERS = {"/", "^", "log", "log1p", "exp", "share"}   # steps that can make an infinity from finite numbers
MISSING = {"stata": ".", "r": "NA", "python": "np.nan"}
FUNCS = {"stata": {"log": "ln", "log1p": "log1p", "asinh": "asinh", "exp": "exp", "sqrt": "sqrt", "abs": "abs"},
         "r": {"log": "log", "log1p": "log1p", "asinh": "asinh", "exp": "exp", "sqrt": "sqrt", "abs": "abs"},
         "python": {"log": "np.log", "log1p": "np.log1p", "asinh": "np.arcsinh", "exp": "np.exp", "sqrt": "np.sqrt",
                    "abs": "np.abs"}}
EGEN = {"z": "std", "mean": "mean", "sd": "sd", "rank": "rank", "share": "total"}


def emit(f: Formula, language: str) -> str:
    """The code that makes f's variable in language ("stata", "r" or "python"): one line, or for Stata with a column
    function the lines around it, joined by newlines. ValueError for another language."""
    if language not in LANGUAGES:
        raise ValueError(f"no language {language!r}; Anora writes {', '.join(LANGUAGES)}")
    e = _Emitter(language)
    rhs = e.guarded(f.tree)[0]
    if language == "r":
        return f"d${_rname(f.name)} <- {rhs}"
    if language == "python":
        return f'd["{f.name}"] = {rhs}'
    if not e.temps:
        return f"gen double {f.name} = {rhs}"
    names = " ".join(t for t, _ in e.temps)
    return "\n".join([f"tempvar {names}", *(line for _, line in e.temps), f"gen double {f.name} = {rhs}",
                      "drop " + " ".join(f"`{t}'" for t, _ in e.temps)])


def constant(n: Node) -> bool:
    """n names no variable, so it is one number (parse refuses a column function of no variable)."""
    return not any(x.op == "var" for x in walk(n))


def _value(n: Node) -> float:
    """A constant node's number (NaN when missing)."""
    with np.errstate(all="ignore"):
        return float(_ev(n, None))


def _may_be_infinite(n: Node) -> bool:
    """n is not a fixed number and has a step that can make an infinity from finite numbers."""
    def producer(x: Node) -> bool:
        if x.op == "^":                                 # to a fixed positive power: only by overflow, as *
            return not (constant(x.args[1]) and _value(x.args[1]) > 0)
        return x.op in PRODUCERS and not constant(x)
    return not constant(n) and any(producer(x) for x in walk(n))


def _num(v: float) -> str:
    """A number as all three languages read it: Python's shortest repr, without a trailing .0."""
    s = repr(float(v))
    return s.removesuffix(".0")


def _rname(key: str) -> str:
    """A column name after R's $: backquoted unless it starts with a letter."""
    return key if key[:1].isalpha() else f"`{key}`"


def par(tp: tuple[str, int], least: int) -> str:
    """The text, bracketed unless its precedence is at least `least`."""
    return tp[0] if tp[1] >= least else f"({tp[0]})"


class _Emitter:
    """Writes one language's text for each node, collecting Stata's temporary egen variables on the way."""

    def __init__(self, lang: str):
        """lang: one of LANGUAGES."""
        self.lang, self.temps = lang, []

    def guarded(self, n: Node) -> tuple[str, int]:
        """n's text, with an infinity in it made missing (R and Python) when n can hold one."""
        tp = self.ex(n)
        if self.lang == "stata" or not _may_be_infinite(n):
            return tp
        if self.lang == "r":
            return f"(function(v) replace(v, !is.finite(v), NA))({tp[0]})", ATOM
        return f"{self.series(n, tp)}.replace([np.inf, -np.inf], np.nan)", ATOM

    def series(self, n: Node, tp: tuple[str, int]) -> str:
        """Python: n's text as a pandas Series, ready for a method call (mean and sd alone are one number)."""
        return par(tp, ATOM) if varies(n) else f"pd.Series({tp[0]}, d.index)"

    def ex(self, n: Node) -> tuple[str, int]:
        """(text, precedence) of n in this language."""
        L = self.lang
        if constant(n):
            v = _value(n)
            return (MISSING[L], ATOM) if math.isnan(v) else (_num(v), PREC["neg"] if v < 0 else ATOM)
        if n.op == "var":
            return {"stata": n.value, "r": f"d${_rname(n.value)}", "python": f'd["{n.value}"]'}[L], ATOM
        if n.op == "neg":
            return "-" + par(self.ex(n.args[0]), ATOM), PREC["neg"]
        if n.op in ("+", "-", "*", "/"):
            p, (a, b) = PREC[n.op], n.args
            right = self.guarded(b) if n.op == "/" else self.ex(b)
            return f"{par(self.ex(a), p)} {n.op} {par(right, p + 1)}", p
        if n.op == "^":
            return self.power(n)
        if n.op in COMPARISONS:
            return self.compare(n)
        if n.op in AGGREGATES:
            return self.aggregate(n)
        if n.op in FUNCS[L]:
            arg = self.guarded(n.args[0]) if n.op == "exp" else self.ex(n.args[0])   # exp(-inf) would be 0
            return f"{FUNCS[L][n.op]}({arg[0]})", ATOM
        # if's branches pass an infinity on unchanged, so only its condition is guarded
        args = [self.guarded(a) if n.op != "if" or i == 0 else self.ex(a) for i, a in enumerate(n.args)]
        t = [x[0] for x in args]
        if n.op == "if":
            return {"stata": f"cond({t[0]}, {t[1]}, {t[2]}, .)",
                    "r": f"ifelse({par(args[0], 2)} != 0, {t[1]}, {t[2]})",
                    "python": f"pd.Series(np.where({par(args[0], 2)} != 0, {t[1]}, {t[2]}), d.index)"
                              f".where(pd.notna({t[0]}))"}[L], ATOM
        if n.op == "missing":
            return {"stata": f"missing({t[0]})", "r": f"as.numeric(is.na({t[0]}))",
                    "python": f"{self.series(n.args[0], args[0])}.isna().astype(float)"}[L], ATOM
        # min and max
        if L == "stata":
            return f"cond({self.missing_of(n.args, t)}, ., {n.op}({', '.join(t)}))", ATOM
        if L == "r":
            return f"p{n.op}({', '.join(t)})", ATOM
        out = t[0]
        for x in t[1:]:
            out = f"np.{'minimum' if n.op == 'min' else 'maximum'}({out}, {x})"
        return out, ATOM

    def missing_of(self, nodes: list[Node], texts: list[str]) -> str:
        """Stata: missing(...) of the sides that are not a fixed number."""
        return "missing(" + ", ".join(t for a, t in zip(nodes, texts) if not self.finite(a)) + ")"

    @staticmethod
    def finite(n: Node) -> bool:
        """n is a fixed number that is not missing."""
        return constant(n) and not math.isnan(_value(n))

    def power(self, n: Node) -> tuple[str, int]:
        """a ^ b, missing where either side is (masked unless b is a fixed number other than 0)."""
        L, (a, b) = self.lang, n.args
        if L == "stata":                                    # Stata's ^ groups left to right: bracket both
            return f"{par(self.ex(a), 6)} ^ {par(self.ex(b), 6)}", PREC["^"]
        ga, gb = self.guarded(a), self.guarded(b)
        plain = self.finite(b) and _value(b) != 0
        if L == "r":
            text = f"{par(ga, 6)} ^ {par(gb, 6)}"
            if plain:
                return text, PREC["^"]
            return f"ifelse(is.na({ga[0]}) | is.na({gb[0]}), NA, {text})", ATOM
        text = f"np.float_power({ga[0]}, {gb[0]})"
        if plain:
            return text, ATOM
        recv = text if varies(a) or varies(b) else f"pd.Series({text}, d.index)"
        return f"{recv}.where(pd.notna({ga[0]}) & pd.notna({gb[0]}))", ATOM

    def compare(self, n: Node) -> tuple[str, int]:
        """A comparison as 0 or 1, missing where a side is."""
        L, (a, b) = self.lang, n.args
        ga, gb = self.guarded(a), self.guarded(b)
        text = f"{ga[0]} {n.op} {gb[0]}"
        if L == "stata":
            return f"cond({self.missing_of([a, b], [ga[0], gb[0]])}, ., {text})", ATOM
        if L == "r":
            return f"as.numeric({text})", ATOM
        sides = [(x, g) for x, g in ((a, ga), (b, gb)) if not self.finite(x)]
        if not varies(a) and not varies(b):               # mean(a) > 1: one number; make it a column first
            text = f"pd.Series({ga[0]}, d.index) {n.op} {gb[0]}"
            sides[0] = (a, (f"pd.Series({sides[0][1][0]}, d.index)", ATOM))
        mask = " & ".join(f"pd.notna({g[0]})" for _, g in sides)
        return f"({text}).astype(float).where({mask})", ATOM

    def temp(self, line: str) -> str:
        """Stata: a new temporary variable made by line (its name at {}); its reference `_fK'."""
        t = f"_f{len(self.temps) + 1}"
        self.temps.append((t, line.format(t)))
        return f"`{t}'"

    def aggregate(self, n: Node) -> tuple[str, int]:
        """z, mean, sd, rank or share over the units, leaving missing values out as Stata's egen does."""
        L, op = self.lang, n.op
        a = self.guarded(n.args[0])
        if L == "stata":
            if not (n.args[0].op == "var" or a[0].startswith("`")):     # egen reads sd(c - c), even
                a = (self.temp(f"gen double `{{}}' = {a[0]}"), ATOM)     # sd((c - c)), as the range c-c
            t = self.temp(f"egen double `{{}}' = {EGEN[op]}({a[0]})")
            return (f"{a[0]} / {t}", 3) if op == "share" else (t, ATOM)
        if L == "r":
            return {"mean": (f"mean({a[0]}, na.rm = TRUE)", ATOM), "sd": (f"sd({a[0]}, na.rm = TRUE)", ATOM),
                    "z": (f"as.numeric(scale({a[0]}))", ATOM), "rank": (f'rank({a[0]}, na.last = "keep")', ATOM),
                    "share": (f"{par(a, 3)} / sum({a[0]}, na.rm = TRUE)", 3)}[op]
        x = par(a, ATOM)
        return {"mean": (f"{x}.mean()", ATOM), "sd": (f"{x}.std()", ATOM), "rank": (f"{x}.rank()", ATOM),
                "z": (f"({x} - {x}.mean()) / {x}.std()", 3), "share": (f"{x} / {x}.sum()", 3)}[op]
