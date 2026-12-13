"""A small spreadsheet engine: computes the workbook Talanton writes, without Excel.

It reads an openpyxl workbook, parses every formula and evaluates it on demand,
following references across sheets. It covers the functions the generated
workbook uses (IF, IFERROR, SUMPRODUCT with array arithmetic, INDEX, QUARTILE,
EDATE...), plus a few common ones, with Excel's rules on empty cells, text,
errors and operator precedence.

The interactive app uses it to show the workbook as a live spreadsheet: edit a
cell, and every formula that depends on it is recomputed, exactly as in Excel.
The tests check it against LibreOffice and against the Python engine.
"""

from __future__ import annotations

import math
import re
import sys
from dataclasses import dataclass
from datetime import date, datetime, timedelta

from openpyxl.formula.tokenizer import Token, Tokenizer
from openpyxl.utils import column_index_from_string, get_column_letter

EPOCH = datetime(1899, 12, 30)


# ----------------------------------------------------------------------------- values
@dataclass(frozen=True)
class XlError:
    code: str

    def __str__(self) -> str:
        return self.code


DIV0, VALUE, NA, NUM, REF, NAME = (XlError(c) for c in ("#DIV/0!", "#VALUE!", "#N/A", "#NUM!", "#REF!", "#NAME?"))


class Arr:
    """A two-dimensional block of values (a range, or the result of array arithmetic)."""

    __slots__ = ("rows",)

    def __init__(self, rows: list[list]):
        self.rows = rows

    @property
    def shape(self) -> tuple[int, int]:
        return len(self.rows), (len(self.rows[0]) if self.rows else 0)

    def flat(self):
        for row in self.rows:
            yield from row


class _Raise(Exception):
    """Carries an Excel error out of a deeply nested evaluation."""

    def __init__(self, error: XlError):
        self.error = error


def to_serial(value) -> float:
    if isinstance(value, datetime):
        delta = value - EPOCH
    else:
        delta = datetime(value.year, value.month, value.day) - EPOCH
    return delta.days + delta.seconds / 86400


def from_serial(serial: float) -> date:
    return (EPOCH + timedelta(days=int(serial))).date()


def _num(v) -> float:
    """Value in an arithmetic context."""
    if isinstance(v, XlError):
        raise _Raise(v)
    if v is None:
        return 0.0
    if isinstance(v, bool):
        return 1.0 if v else 0.0
    if isinstance(v, (int, float)):
        return float(v)
    if isinstance(v, str):
        try:
            return float(v.replace(",", "")) if v.strip() else 0.0
        except ValueError:
            raise _Raise(VALUE) from None
    raise _Raise(VALUE)


def _text(v) -> str:
    if isinstance(v, XlError):
        raise _Raise(v)
    if v is None:
        return ""
    if isinstance(v, bool):
        return "TRUE" if v else "FALSE"
    if isinstance(v, float):
        return f"{v:.15g}"
    return str(v)


def _bool(v) -> bool:
    if isinstance(v, XlError):
        raise _Raise(v)
    if isinstance(v, str):
        if v.upper() in ("TRUE", "FALSE"):
            return v.upper() == "TRUE"
        raise _Raise(VALUE)
    return bool(_num(v))


def _scalar(v):
    """A single value: the top-left cell of a block (implicit intersection is not needed here)."""
    if isinstance(v, Arr):
        return v.rows[0][0] if v.rows and v.rows[0] else None
    return v


def _rank(v) -> int:
    # Excel orders numbers < text < logical values
    if isinstance(v, bool):
        return 2
    if isinstance(v, str):
        return 1
    return 0


def _compare(a, b, op: str) -> bool:
    if isinstance(a, XlError):
        raise _Raise(a)
    if isinstance(b, XlError):
        raise _Raise(b)
    if a is None:
        a = "" if isinstance(b, str) else (False if isinstance(b, bool) else 0.0)
    if b is None:
        b = "" if isinstance(a, str) else (False if isinstance(a, bool) else 0.0)
    ra, rb = _rank(a), _rank(b)
    if ra != rb:
        x, y = ra, rb
    elif ra == 1:
        x, y = a.lower(), b.lower()
    else:
        x, y = float(a), float(b)
    return {"=": x == y, "<>": x != y, "<": x < y, ">": x > y, "<=": x <= y, ">=": x >= y}[op]


def _broadcast(a, b, fn):
    """Applies `fn` element by element, with Excel's broadcasting of rows and columns."""
    if not isinstance(a, Arr) and not isinstance(b, Arr):
        return fn(a, b)
    ar = a.rows if isinstance(a, Arr) else [[a]]
    br = b.rows if isinstance(b, Arr) else [[b]]
    nr = max(len(ar), len(br))
    nc = max(len(ar[0]), len(br[0]))

    def pick(rows, i, j):
        r = rows[i if len(rows) > 1 else 0] if (len(rows) > 1 and i < len(rows)) or len(rows) == 1 else None
        if r is None:
            return NA
        if len(r) == 1:
            return r[0]
        return r[j] if j < len(r) else NA

    return Arr([[_safe(fn, pick(ar, i, j), pick(br, i, j)) for j in range(nc)] for i in range(nr)])


def _safe(fn, *args):
    try:
        return fn(*args)
    except _Raise as exc:
        return exc.error


def _map(v, fn):
    if isinstance(v, Arr):
        return Arr([[_safe(fn, x) for x in row] for row in v.rows])
    return fn(v)


def _arith(op: str):
    def f(x, y):
        x, y = _num(x), _num(y)
        if op == "+":
            return x + y
        if op == "-":
            return x - y
        if op == "*":
            return x * y
        if op == "/":
            if y == 0:
                raise _Raise(DIV0)
            return x / y
        if op == "^":
            if x == 0 and y < 0:
                raise _Raise(DIV0)
            try:
                r = x ** y
            except (OverflowError, ZeroDivisionError):
                raise _Raise(NUM) from None
            if isinstance(r, complex) or (isinstance(r, float) and (math.isnan(r) or math.isinf(r))):
                raise _Raise(NUM)
            return r
        raise _Raise(VALUE)
    return f


# ----------------------------------------------------------------------------- parsing
@dataclass
class Node:
    kind: str           # num, str, bool, err, ref, func, unary, binary, postfix
    value: object = None
    args: tuple = ()


_REF = re.compile(r"^(?:(?:'(?P<q>(?:[^']|'')+)'|(?P<s>[^'!:]+))!)?"
                  r"\$?(?P<c1>[A-Z]{1,3})\$?(?P<r1>\d+)(?::\$?(?P<c2>[A-Z]{1,3})\$?(?P<r2>\d+))?$")

_PRECEDENCE = {":": 8, "%": 7, "^": 5, "*": 4, "/": 4, "+": 3, "-": 3, "&": 2,
               "=": 1, "<>": 1, "<": 1, ">": 1, "<=": 1, ">=": 1}
_UNARY = 6          # unary minus binds tighter than ^ in Excel: -2^2 = 4


class _Parser:
    def __init__(self, formula: str):
        tokens = Tokenizer(formula).items
        self.tokens = [t for t in tokens if t.type != Token.WSPACE]
        self.i = 0

    def peek(self):
        return self.tokens[self.i] if self.i < len(self.tokens) else None

    def take(self):
        t = self.peek()
        self.i += 1
        return t

    def parse(self) -> Node:
        node = self.expr(0)
        if self.peek() is not None:
            raise ValueError(f"unexpected token {self.peek().value!r}")
        return node

    def expr(self, min_prec: int) -> Node:
        left = self.prefix()
        while True:
            t = self.peek()
            if t is None:
                break
            if t.type == Token.OP_POST and t.value == "%":
                self.take()
                left = Node("postfix", "%", (left,))
                continue
            if t.type != Token.OP_IN:
                break
            prec = _PRECEDENCE.get(t.value)
            if prec is None or prec < min_prec:
                break
            self.take()
            # left associative (Excel treats ^ as left associative too)
            right = self.expr(prec + 1)
            left = Node("binary", t.value, (left, right))
        return left

    def prefix(self) -> Node:
        t = self.take()
        if t is None:
            raise ValueError("formula ends too early")
        if t.type == Token.OP_PRE:
            operand = self.expr(_UNARY)
            return Node("unary", t.value, (operand,))
        if t.type == Token.PAREN and t.subtype == Token.OPEN:
            node = self.expr(0)
            close = self.take()
            if close is None or close.type != Token.PAREN:
                raise ValueError("missing closing parenthesis")
            return node
        if t.type == Token.FUNC and t.subtype == Token.OPEN:
            name = t.value[:-1].upper()
            args: list[Node] = []
            if self.peek() is not None and self.peek().type == Token.FUNC and self.peek().subtype == Token.CLOSE:
                self.take()
                return Node("func", name, ())
            while True:
                nxt = self.peek()
                if nxt is not None and nxt.type == Token.SEP:      # empty argument
                    args.append(Node("empty"))
                else:
                    args.append(self.expr(0))
                sep = self.take()
                if sep is None:
                    raise ValueError(f"{name}: missing closing parenthesis")
                if sep.type == Token.FUNC and sep.subtype == Token.CLOSE:
                    break
                if sep.type != Token.SEP:
                    raise ValueError(f"{name}: unexpected {sep.value!r}")
            return Node("func", name, tuple(args))
        if t.type == Token.OPERAND:
            if t.subtype == Token.NUMBER:
                return Node("num", float(t.value))
            if t.subtype == Token.TEXT:
                return Node("str", t.value[1:-1].replace('""', '"'))
            if t.subtype == Token.LOGICAL:
                return Node("bool", t.value.upper() == "TRUE")
            if t.subtype == Token.ERROR:
                return Node("err", XlError(t.value))
            if t.subtype == Token.RANGE:
                return Node("ref", t.value)
        raise ValueError(f"unexpected token {t.value!r}")


def parse(formula: str) -> Node:
    """Formula text (with or without the leading '=') -> syntax tree."""
    return _Parser(formula if formula.startswith("=") else "=" + formula).parse()


def parse_ref(text: str, sheet: str) -> tuple[str, int, int, int, int]:
    """'Sheet'!$A$1:$B$2 -> (sheet, row1, col1, row2, col2)."""
    m = _REF.match(text.strip())
    if not m:
        raise ValueError(f"unsupported reference {text!r}")
    s = m.group("q")
    s = s.replace("''", "'") if s is not None else (m.group("s") or sheet)
    r1, c1 = int(m.group("r1")), column_index_from_string(m.group("c1"))
    r2 = int(m.group("r2")) if m.group("r2") else r1
    c2 = column_index_from_string(m.group("c2")) if m.group("c2") else c1
    return s, min(r1, r2), min(c1, c2), max(r1, r2), max(c1, c2)


# ----------------------------------------------------------------------------- functions
def _numbers(args, direct_text: bool = False) -> list[float]:
    """Numbers of the arguments, as SUM / MIN / MAX see them."""
    out: list[float] = []
    for a in args:
        if isinstance(a, Arr):
            for v in a.flat():
                if isinstance(v, XlError):
                    raise _Raise(v)
                if isinstance(v, (int, float)) and not isinstance(v, bool):
                    out.append(float(v))
        else:
            if a is None:
                continue
            out.append(_num(a))
    return out


def _quartile_inc(values: list[float], q: float) -> float:
    if not values:
        raise _Raise(NUM)
    v = sorted(values)
    pos = (len(v) - 1) * q
    lo = int(math.floor(pos))
    hi = min(lo + 1, len(v) - 1)
    return v[lo] + (v[hi] - v[lo]) * (pos - lo)


def _criteria(crit):
    if isinstance(crit, str):
        m = re.match(r"^(<=|>=|<>|=|<|>)(.*)$", crit)
        op, target = (m.group(1), m.group(2)) if m else ("=", crit)
        try:
            target = float(target)
        except ValueError:
            pass
    else:
        op, target = "=", crit

    def test(v) -> bool:
        if isinstance(v, XlError):
            return False
        if isinstance(target, float) and not isinstance(v, (int, float)):
            return op == "<>"
        if isinstance(target, str) and not isinstance(v, str):
            return op == "<>"
        try:
            return _compare(v, target, op)
        except _Raise:
            return False
    return test


def _edate(serial, months) -> float:
    d = from_serial(_num(serial))
    m = d.month - 1 + int(_num(months))
    y, m = d.year + m // 12, m % 12 + 1
    last = [31, 29 if y % 4 == 0 and (y % 100 != 0 or y % 400 == 0) else 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31][m - 1]
    return float(to_serial(date(y, m, min(d.day, last))))


def _index(ref, *pos):
    if not isinstance(ref, Arr):
        ref = Arr([[ref]])
    nr, nc = ref.shape
    if len(pos) == 1:
        k = int(_num(pos[0]))
        if nr == 1:
            r, c = 1, k
        elif nc == 1:
            r, c = k, 1
        else:
            r, c = k, 0
    else:
        r, c = int(_num(pos[0])), int(_num(pos[1]))
    if r < 0 or c < 0 or r > nr or c > nc:
        raise _Raise(REF)
    if r == 0 and c == 0:
        return ref
    if c == 0:
        return Arr([ref.rows[r - 1]])
    if r == 0:
        return Arr([[row[c - 1]] for row in ref.rows])
    return ref.rows[r - 1][c - 1]


def _sumproduct(*arrays):
    blocks = [a if isinstance(a, Arr) else Arr([[a]]) for a in arrays]
    shape = blocks[0].shape
    if any(b.shape != shape for b in blocks):
        raise _Raise(VALUE)
    total = 0.0
    for cells in zip(*(list(b.flat()) for b in blocks)):
        product = 1.0
        for v in cells:
            if isinstance(v, XlError):
                raise _Raise(v)
            product *= float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else 0.0
        total += product
    return total


def _round(x, digits=0.0):
    x, d = _num(x), int(_num(digits))
    q = 10 ** d
    return math.floor(abs(x) * q + 0.5) / q * (1 if x >= 0 else -1)


def _average(*args):
    v = _numbers(args)
    if not v:
        raise _Raise(DIV0)
    return sum(v) / len(v)


def _checked(fn, guard):
    def f(v):
        x = _num(v)
        if not guard(x):
            raise _Raise(NUM)
        return fn(x)
    return f


FUNCTIONS = {
    "SUM": lambda *a: sum(_numbers(a)),
    "MIN": lambda *a: min(_numbers(a), default=0.0),
    "MAX": lambda *a: max(_numbers(a), default=0.0),
    "AVERAGE": _average,
    "COUNT": lambda *a: float(sum(1 for x in a for v in (x.flat() if isinstance(x, Arr) else [x])
                                  if isinstance(v, (int, float)) and not isinstance(v, bool))),
    "COUNTA": lambda *a: float(sum(1 for x in a for v in (x.flat() if isinstance(x, Arr) else [x]) if v is not None)),
    "COUNTIF": lambda rng, crit: float(sum(1 for v in (rng.flat() if isinstance(rng, Arr) else [rng])
                                           if _criteria(_scalar(crit))(v))),
    "ABS": lambda x: _map(x, lambda v: abs(_num(v))),
    "ROUND": _round,
    "SQRT": lambda x: _map(x, _checked(math.sqrt, lambda v: v >= 0)),
    "LN": lambda x: _map(x, _checked(math.log, lambda v: v > 0)),
    "EXP": lambda x: _map(x, lambda v: math.exp(_num(v))),
    "POWER": lambda x, y: _broadcast(x, y, _arith("^")),
    "MEDIAN": lambda *a: _quartile_inc(_numbers(a), 0.5),
    "QUARTILE": lambda rng, q: _quartile_inc(_numbers([rng]), [0, 0.25, 0.5, 0.75, 1][int(_num(q))]),
    "QUARTILE.INC": lambda rng, q: _quartile_inc(_numbers([rng]), [0, 0.25, 0.5, 0.75, 1][int(_num(q))]),
    "PERCENTILE": lambda rng, k: _quartile_inc(_numbers([rng]), _num(k)),
    "EDATE": lambda d, m: _edate(_scalar(d), _scalar(m)),
    "INDEX": _index,
    "SUMPRODUCT": _sumproduct,
    "AND": lambda *a: all(_bool(v) for x in a for v in (x.flat() if isinstance(x, Arr) else [x]) if v is not None),
    "OR": lambda *a: any(_bool(v) for x in a for v in (x.flat() if isinstance(x, Arr) else [x]) if v is not None),
    "NOT": lambda x: not _bool(_scalar(x)),
    "N": lambda x: (lambda v: float(v) if isinstance(v, (int, float)) else 0.0)(_scalar(x)),
    "ISNUMBER": lambda x: isinstance(_scalar(x), (int, float)) and not isinstance(_scalar(x), bool),
    "ISERROR": lambda x: isinstance(_scalar(x), XlError),
    "ISBLANK": lambda x: _scalar(x) is None,
    "_XLL.BDP": lambda *a: NA,         # Bloomberg formula: no Terminal here
}
LAZY = ("IF", "IFERROR", "IFNA")


# ----------------------------------------------------------------------------- the engine
class SpreadsheetModel:
    """The workbook as a computable model: constants, formulas and their values."""

    def __init__(self, wb):
        self.sheets: list[str] = wb.sheetnames
        self.cells: dict[str, dict[tuple[int, int], object]] = {}
        for ws in wb.worksheets:
            store = {}
            for row in ws.iter_rows():
                for c in row:
                    v = c.value
                    if v is None:
                        continue
                    if isinstance(v, (datetime, date)):
                        v = to_serial(v)
                    store[(c.row, c.column)] = v
            self.cells[ws.title] = store
        self._trees: dict[tuple[str, int, int], Node | XlError] = {}
        self._values: dict[tuple[str, int, int], object] = {}
        self._active: set = set()

    # ---- editing
    def set(self, sheet: str, ref: str, value) -> None:
        """Puts a constant or a formula in a cell, then forgets every computed value."""
        _, r, c, _, _ = parse_ref(ref, sheet)
        if value is None or value == "":
            self.cells[sheet].pop((r, c), None)
        else:
            self.cells[sheet][(r, c)] = value
        self._trees.pop((sheet, r, c), None)
        self._values.clear()

    def raw(self, sheet: str, r: int, c: int):
        return self.cells.get(sheet, {}).get((r, c))

    def is_formula(self, sheet: str, r: int, c: int) -> bool:
        v = self.raw(sheet, r, c)
        return isinstance(v, str) and v.startswith("=")

    # ---- evaluation
    def value(self, sheet: str, r: int, c: int):
        key = (sheet, r, c)
        if key in self._values:
            return self._values[key]
        raw = self.raw(sheet, r, c)
        if not (isinstance(raw, str) and raw.startswith("=")):
            return raw
        if key in self._active:                   # circular reference
            return REF
        self._active.add(key)
        try:
            tree = self._trees.get(key)
            if tree is None:
                try:
                    tree = parse(raw)
                except Exception:
                    tree = NAME
                self._trees[key] = tree
            if isinstance(tree, XlError):
                result = tree
            else:
                try:
                    result = _scalar(self._eval(tree, sheet))
                except _Raise as exc:
                    result = exc.error
            if isinstance(result, float) and (math.isnan(result) or math.isinf(result)):
                result = NUM
        finally:
            self._active.discard(key)
        self._values[key] = result
        return result

    def get(self, ref: str, sheet: str | None = None):
        """Value at an address such as "'LBO'!$C$40" or "C40" (with `sheet`)."""
        s, r, c, _, _ = parse_ref(ref, sheet or self.sheets[0])
        return self.value(s, r, c)

    def calculate(self) -> None:
        """Computes every formula (values are otherwise computed on demand)."""
        old = sys.getrecursionlimit()
        sys.setrecursionlimit(max(old, 20000))
        try:
            for sheet, store in self.cells.items():
                for (r, c) in list(store):
                    self.value(sheet, r, c)
        finally:
            sys.setrecursionlimit(old)

    def errors(self) -> list[str]:
        self.calculate()
        out = []
        for sheet, store in self.cells.items():
            for (r, c) in store:
                if self.is_formula(sheet, r, c) and isinstance(self.value(sheet, r, c), XlError):
                    out.append(f"{sheet}!{get_column_letter(c)}{r}: {self.value(sheet, r, c)}")
        return out

    def _eval(self, node: Node, sheet: str):
        k = node.kind
        if k == "num":
            return node.value
        if k in ("str", "bool", "err"):
            return node.value
        if k == "empty":
            return None
        if k == "ref":
            try:
                s, r1, c1, r2, c2 = parse_ref(node.value, sheet)
            except ValueError:
                return NAME
            if s not in self.cells:
                return REF
            if r1 == r2 and c1 == c2:
                return self.value(s, r1, c1)
            return Arr([[self.value(s, r, c) for c in range(c1, c2 + 1)] for r in range(r1, r2 + 1)])
        if k == "unary":
            v = self._eval(node.args[0], sheet)
            if node.value == "-":
                return _map(v, lambda x: -_num(x))
            return v
        if k == "postfix":
            return _map(self._eval(node.args[0], sheet), lambda x: _num(x) / 100)
        if k == "binary":
            op = node.value
            a = self._eval(node.args[0], sheet)
            b = self._eval(node.args[1], sheet)
            if op in ("+", "-", "*", "/", "^"):
                return _broadcast(a, b, _arith(op))
            if op == "&":
                return _broadcast(a, b, lambda x, y: _text(x) + _text(y))
            return _broadcast(a, b, lambda x, y: _compare(x, y, op))
        if k == "func":
            name = node.value
            if name in LAZY:
                return self._lazy(name, node.args, sheet)
            fn = FUNCTIONS.get(name)
            if fn is None:
                return NAME
            args = [self._eval(a, sheet) for a in node.args]
            if name not in ("IFERROR", "ISERROR", "ISNUMBER", "ISBLANK", "COUNT", "COUNTA", "COUNTIF", "N"):
                for a in args:
                    if isinstance(a, XlError):
                        raise _Raise(a)
            try:
                return fn(*args)
            except _Raise:
                raise
            except TypeError:
                return VALUE
            except (ValueError, IndexError, ZeroDivisionError, OverflowError):
                return NUM
        raise _Raise(VALUE)

    def _lazy(self, name: str, args, sheet: str):
        if name == "IF":
            cond = _scalar(self._eval(args[0], sheet))
            if _bool(cond):
                return self._eval(args[1], sheet) if len(args) > 1 else True
            return self._eval(args[2], sheet) if len(args) > 2 else False
        try:
            v = self._eval(args[0], sheet)
            if isinstance(v, Arr):
                return v
            if isinstance(v, XlError) and (name == "IFERROR" or v == NA):
                return self._eval(args[1], sheet)
            return v
        except _Raise as exc:
            if name == "IFERROR" or exc.error == NA:
                return self._eval(args[1], sheet)
            raise


# ----------------------------------------------------------------------------- display
def format_value(value, fmt: str | None) -> str:
    """Text of a value under an Excel number format (the subset Talanton writes, plus General)."""
    if value is None:
        return ""
    if isinstance(value, XlError):
        return value.code
    if isinstance(value, bool):
        return "TRUE" if value else "FALSE"
    if isinstance(value, str):
        return value
    fmt = fmt or "General"
    if fmt == "General":
        if float(value).is_integer() and abs(value) < 1e15:
            return f"{int(value)}"
        return f"{value:.10g}"
    if any(t in fmt.lower() for t in ("yy", "dd", "mmm")) and "0" not in fmt:
        try:
            d = from_serial(value)
        except (OverflowError, ValueError):
            return f"{value}"
        return (fmt.replace("yyyy", f"{d.year:04d}").replace("mm", f"{d.month:02d}").replace("dd", f"{d.day:02d}"))
    sections = _split_sections(fmt)
    x = float(value)
    if x < 0 and len(sections) >= 2:
        section, x = sections[1], -x
    elif x == 0 and len(sections) >= 3:
        section = sections[2]
    else:
        section = sections[0]
        if x < 0 and len(sections) == 1:
            return "-" + _apply(section, -x)
    return _apply(section, x)


def _split_sections(fmt: str) -> list[str]:
    out, cur, quoted = [], "", False
    for ch in fmt:
        if ch == '"':
            quoted = not quoted
        if ch == ";" and not quoted:
            out.append(cur)
            cur = ""
        else:
            cur += ch
    out.append(cur)
    return out


def _apply(section: str, x: float) -> str:
    # literal text between quotes, and the numeric pattern
    parts = re.split(r'("[^"]*")', section)
    pattern = "".join(p for p in parts if not p.startswith('"'))
    if not re.search(r"[0#]", pattern):
        return "".join(p[1:-1] if p.startswith('"') else p for p in parts)
    percent = "%" in pattern
    if percent:
        x *= 100
    m = re.search(r"[#0,]*0?(\.(0+))?", pattern[pattern.find(next(ch for ch in pattern if ch in "#0")):])
    decimals = len(m.group(2)) if m and m.group(2) else 0
    thousands = "," in pattern
    number = f"{x:,.{decimals}f}" if thousands else f"{x:.{decimals}f}"
    out = []
    inserted = False
    for p in parts:
        if p.startswith('"'):
            out.append(p[1:-1])
            continue
        res = ""
        i = 0
        while i < len(p):
            ch = p[i]
            if ch in "#0,.":
                if not inserted:
                    res += number
                    inserted = True
                while i < len(p) and p[i] in "#0,.":
                    i += 1
                continue
            res += ch
            i += 1
        out.append(res)
    return "".join(out)
