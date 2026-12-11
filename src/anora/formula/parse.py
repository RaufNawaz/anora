"""The formula box's small language, read by a hand-written parser (never Python's eval).

A formula is `name = expression`. An expression is made of numbers (12, 0.5, .5, 1e-3), variable keys, `+ - * / ^`,
brackets, one comparison (`== != < <= > >=`, giving 0 or 1), `if(condition, a, b)` and the functions in FUNCTIONS.
Precedence, loosest first: a comparison; `+ -`; `* /`; a leading minus; `^`. So `-x^2` is -(x^2) and `^` groups
right to left (2^3^2 is 2^9), as in mathematics, R and Python. Comparisons do not chain (`a < b < c` is refused:
Python would read it as two comparisons, Stata as one after the other). The argument of z, mean, sd, rank and share,
and the condition of if, must differ between units (name a variable outside mean and sd): R would rank or scale a
single number, and its ifelse would answer one unit only.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

# name -> (fewest arguments, most arguments or None for any number)
FUNCTIONS = {
    "log": (1, 1), "log1p": (1, 1), "asinh": (1, 1), "exp": (1, 1), "sqrt": (1, 1), "abs": (1, 1),
    "min": (2, None), "max": (2, None), "if": (3, 3), "missing": (1, 1),
    "z": (1, 1), "mean": (1, 1), "sd": (1, 1), "rank": (1, 1), "share": (1, 1),
}
AGGREGATES = ("z", "mean", "sd", "rank", "share")     # computed over every unit of the table, as Stata's egen
COMPARISONS = ("==", "!=", "<=", ">=", "<", ">")

# A new variable's name: a letter first (R refuses a leading _), at most 32 characters (Stata's limit).
TARGET = re.compile(r"[A-Za-z][A-Za-z0-9_]{0,31}$")
_TOKEN = re.compile(r"\s*(?:(?P<num>(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?)|(?P<name>[A-Za-z_][A-Za-z0-9_]*)"
                    r"|(?P<op>==|!=|<=|>=|[-+*/^(),<>=]))")


class FormulaError(ValueError):
    """A formula that cannot be read or evaluated. .at is the character position the message is about, or None."""

    def __init__(self, message: str, at: int | None = None):
        """The message, and where in the text it points (0 is the first character)."""
        super().__init__(message)
        self.at = at


@dataclass(frozen=True)
class Node:
    """One step of an expression. op: "num" (value is its text), "var" (value is the key), "neg", a binary operator
    ("+", "-", "*", "/", "^"), a comparison, or a function name; args are its operands; at is its text position."""

    op: str
    args: tuple = ()
    value: str | None = None
    at: int = 0


@dataclass
class Formula:
    """A parsed formula: the new variable's name, the expression, and the variable keys it reads in order."""

    text: str
    name: str
    tree: Node
    uses: list[str] = field(default_factory=list)


def walk(n: Node):
    """Every node of the tree, parents before children."""
    yield n
    for a in n.args:
        yield from walk(a)


def varies(n: Node) -> bool:
    """Whether n can differ between units: it names a variable outside mean() and sd(), which are one number."""
    return n.op == "var" or (n.op not in ("mean", "sd") and any(varies(a) for a in n.args))


def parse(text: str) -> Formula:
    """Read `name = expression`; FormulaError with the position of the first thing wrong."""
    toks, i = [], 0
    while i < len(text):
        m = _TOKEN.match(text, i)
        if m is None:
            j = len(text) - len(text[i:].lstrip())
            if j == len(text):
                break                                   # trailing spaces
            raise FormulaError(f"unexpected character {text[j]!r}", j)
        kind = m.lastgroup
        toks.append((kind, m.group(kind), m.start(kind)))
        i = m.end()
    toks.append(("end", "", len(text)))
    p = _Parser(toks)
    name = toks[0]
    if name[0] != "name" or not TARGET.match(name[1]):
        raise FormulaError("a formula starts with the new variable's name: a letter, then letters, digits or _ "
                           "(at most 32)", name[2])
    if toks[1][1] != "=":
        raise FormulaError("a formula is a name, '=', then an expression: e.g. lit_gap = male_lit - female_lit",
                           toks[1][2])
    if toks[2][0] == "end":
        raise FormulaError("nothing after '=': write the expression that makes the variable", toks[2][2])
    p.i = 2
    tree = p.compare()
    kind, val, at = p.peek()
    if val == "=":
        raise FormulaError("use == to compare; one = is only for naming the new variable", at)
    if kind != "end":
        raise FormulaError("this bracket closes nothing" if val == ")" else "expected an operator here", at)
    uses = list(dict.fromkeys(n.value for n in walk(tree) if n.op == "var"))
    return Formula(text=text, name=name[1], tree=tree, uses=uses)


class _Parser:
    """Recursive descent over the tokens, one method per precedence level."""

    def __init__(self, toks):
        """toks: (kind, text, position) with an "end" token last."""
        self.toks, self.i = toks, 0

    def peek(self):
        """The next token, not consumed."""
        return self.toks[self.i]

    def take(self):
        """The next token, consumed."""
        t = self.toks[self.i]
        self.i += 1
        return t

    def compare(self) -> Node:
        """sum [comparison sum]: one comparison at most."""
        a = self.sum()
        if self.peek()[1] in COMPARISONS:
            _, op, at = self.take()
            a = Node(op, (a, self.sum()), at=at)
            if self.peek()[1] in COMPARISONS:
                raise FormulaError("compare two things at a time: write if(a < b, b < c, 0) or two formulas",
                                   self.peek()[2])
        return a

    def sum(self) -> Node:
        """term (+ or - term)*, left to right."""
        a = self.term()
        while self.peek()[1] in ("+", "-"):
            _, op, at = self.take()
            a = Node(op, (a, self.term()), at=at)
        return a

    def term(self) -> Node:
        """unary (* or / unary)*, left to right."""
        a = self.unary()
        while self.peek()[1] in ("*", "/"):
            _, op, at = self.take()
            a = Node(op, (a, self.unary()), at=at)
        return a

    def unary(self) -> Node:
        """- unary, or a power."""
        if self.peek()[1] == "-":
            at = self.take()[2]
            return Node("neg", (self.unary(),), at=at)
        return self.power()

    def power(self) -> Node:
        """atom [^ unary]: right to left, and 2^-1 allowed."""
        a = self.atom()
        if self.peek()[1] == "^":
            at = self.take()[2]
            a = Node("^", (a, self.unary()), at=at)
        return a

    def atom(self) -> Node:
        """A number, a variable, a function call or a bracketed expression."""
        kind, val, at = self.take()
        if kind == "num":
            return Node("num", value=val, at=at)
        if kind == "name" and self.peek()[1] == "(":
            if val not in FUNCTIONS:
                raise FormulaError(f"no function {val}; the functions are {', '.join(FUNCTIONS)}", at)
            self.take()
            args = [self.compare()]
            while self.peek()[1] == ",":
                self.take()
                args.append(self.compare())
            self.close()
            lo, hi = FUNCTIONS[val]
            if len(args) < lo or (hi is not None and len(args) > hi):
                want = f"{lo} or more arguments" if hi is None else f"{lo} argument{'s' if lo > 1 else ''}"
                raise FormulaError(f"{val} takes {want}, not {len(args)}", at)
            if (val in AGGREGATES or val == "if") and not varies(args[0]):
                what = "condition" if val == "if" else "argument"
                raise FormulaError(f"{val}'s {what} is the same for every unit: it must name a variable "
                                   "(outside mean and sd)", at)
            return Node(val, tuple(args), at=at)
        if kind == "name":
            return Node("var", value=val, at=at)
        if val == "(":
            a = self.compare()
            self.close()
            return a
        raise FormulaError("expected a number, a variable, a function or a bracket here", at)

    def close(self) -> None:
        """Consume a closing bracket, or say where one was expected."""
        _, val, at = self.peek()
        if val != ")":
            raise FormulaError("expected a closing bracket here", at)
        self.take()
