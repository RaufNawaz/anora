"""A formula typeset as LaTeX (KaTeX reads the same): names upright, / as a fraction, if as cases."""
from __future__ import annotations

from anora.formula.emit import ATOM, PREC
from anora.formula.parse import COMPARISONS, Formula, Node

REL = {"==": "=", "!=": r"\neq", "<": "<", "<=": r"\leq", ">": ">", ">=": r"\geq"}
NAMED = {"asinh": r"\operatorname{asinh}", "min": r"\min", "max": r"\max", "missing": r"\operatorname{missing}",
         "sd": r"\operatorname{sd}", "z": r"\operatorname{z}", "rank": r"\operatorname{rank}"}


def to_latex(f: Formula) -> str:
    """`name = expression` as LaTeX."""
    return f"{_name(f.name)} = {_tex(f.tree)[0]}"


def _name(key: str) -> str:
    """A variable set upright, its underscores escaped."""
    return r"\mathrm{" + key.replace("_", r"\_") + "}"


def _par(tp: tuple[str, int], least: int) -> str:
    """The text, in sized brackets unless its precedence is at least `least`."""
    return tp[0] if tp[1] >= least else rf"\left({tp[0]}\right)"


def _number(text: str) -> str:
    """1e-3 as 1 \\times 10^{-3}; .5 as 0.5."""
    m, _, e = text.lower().partition("e")
    m = "0" + m if m.startswith(".") else m
    return f"{m} \\times 10^{{{int(e)}}}" if e else m


def _tex(n: Node) -> tuple[str, int]:
    """(LaTeX, precedence) of n; precedence as the emitters' (ATOM never needs brackets)."""
    a = n.args
    if n.op == "num":
        return _number(n.value), ATOM
    if n.op == "var":
        return _name(n.value), ATOM
    if n.op == "neg":
        return "-" + _par(_tex(a[0]), PREC["^"]), PREC["neg"]
    if n.op in ("+", "-", "*"):
        p = PREC[n.op]
        return f"{_par(_tex(a[0]), p)} {r'\cdot' if n.op == '*' else n.op} {_par(_tex(a[1]), p + 1)}", p
    if n.op == "/":
        return rf"\frac{{{_tex(a[0])[0]}}}{{{_tex(a[1])[0]}}}", ATOM
    if n.op == "^":
        base = _tex(a[0])
        plain = a[0].op == "var" or (a[0].op == "num" and "e" not in a[0].value.lower())
        return f"{base[0] if plain else rf'\left({base[0]}\right)'}^{{{_tex(a[1])[0]}}}", PREC["^"]
    if n.op in COMPARISONS:
        return f"{_par(_tex(a[0]), 2)} {REL[n.op]} {_par(_tex(a[1]), 2)}", PREC["cmp"]
    t = [_tex(x)[0] for x in a]
    if n.op == "if":
        cond = t[0] if a[0].op in COMPARISONS else rf"{t[0]} \neq 0"
        return rf"\begin{{cases}} {t[1]} & \text{{if }} {cond} \\ {t[2]} & \text{{otherwise}} \end{{cases}}", ATOM
    if n.op == "log":
        return rf"\ln\left({t[0]}\right)", ATOM
    if n.op == "log1p":
        return rf"\ln\left(1 + {t[0]}\right)", ATOM
    if n.op == "exp":
        return f"e^{{{t[0]}}}", PREC["^"]
    if n.op == "sqrt":
        return rf"\sqrt{{{t[0]}}}", ATOM
    if n.op == "abs":
        return rf"\left|{t[0]}\right|", ATOM
    if n.op == "mean":
        return rf"\overline{{{t[0]}}}", ATOM
    if n.op == "share":
        return rf"\frac{{{t[0]}}}{{\sum {_par(_tex(a[0]), ATOM)}}}", ATOM
    return rf"{NAMED[n.op]}\left({', '.join(t)}\right)", ATOM
