"""Static checks that a generated workbook opens cleanly in Microsoft Excel.

Talanton's own reconciliation runs in LibreOffice, which is more permissive
than Excel on a few points. These checks cover what makes Excel refuse a file
or show #NAME?: functions that Excel does not know, functions added after
Excel 2010 written without their `_xlfn.` prefix, formulas over Excel's limits,
invalid sheet names. They do not replace opening the file in Excel once.
"""

from __future__ import annotations

import re

from openpyxl.formula.tokenizer import Tokenizer

# Functions of Excel 2007/2010 that Talanton may write (and a few common ones).
CLASSIC = {
    "ABS", "AND", "AVERAGE", "CHOOSE", "COUNT", "COUNTA", "COUNTIF", "COUNTIFS", "DATE", "EDATE", "EOMONTH", "EXP",
    "IF", "IFERROR", "INDEX", "INT", "ISBLANK", "ISERROR", "ISNUMBER", "LN", "MATCH", "MAX", "MEDIAN", "MIN", "MOD",
    "N", "NOT", "OR", "PERCENTILE", "POWER", "QUARTILE", "ROUND", "ROUNDDOWN", "ROUNDUP", "SQRT", "STDEV", "SUM",
    "SUMIF", "SUMIFS", "SUMPRODUCT", "TEXT", "VLOOKUP", "YEAR", "MONTH", "DAY", "IRR", "NPV", "XIRR", "XNPV",
}
# Added in Excel 2010 or later: stored in the file with the _xlfn. prefix, or Excel shows #NAME?.
NEEDS_PREFIX = {
    "IFNA", "IFS", "SWITCH", "MAXIFS", "MINIFS", "CONCAT", "TEXTJOIN", "XLOOKUP", "XMATCH", "LET", "LAMBDA",
    "FILTER", "UNIQUE", "SORT", "SORTBY", "SEQUENCE", "STDEV.S", "STDEV.P", "PERCENTILE.INC", "PERCENTILE.EXC",
    "QUARTILE.INC", "QUARTILE.EXC", "AGGREGATE", "DAYS", "ISOWEEKNUM",
}
ADD_IN = {"_XLL.BDP", "_XLL.BDH", "_XLL.BDS"}       # Bloomberg add-in: resolved by the Terminal's Excel add-in
MAX_FORMULA = 8192
MAX_NESTING = 64
BAD_SHEET_CHARS = re.compile(r"[\[\]:*?/\\]")


def check_workbook(wb) -> list[str]:
    """Problems that would stop Excel or break a formula. Empty list: nothing found."""
    problems: list[str] = []
    for ws in wb.worksheets:
        if len(ws.title) > 31 or BAD_SHEET_CHARS.search(ws.title) or ws.title.startswith("'"):
            problems.append(f"Sheet name not allowed by Excel: {ws.title!r}")
        for row in ws.iter_rows():
            for c in row:
                v = c.value
                if not (isinstance(v, str) and v.startswith("=")):
                    continue
                where = f"{ws.title}!{c.coordinate}"
                if len(v) > MAX_FORMULA:
                    problems.append(f"{where}: formula longer than {MAX_FORMULA} characters")
                depth = deepest = 0
                try:
                    items = Tokenizer(v).items
                except Exception as exc:                  # openpyxl cannot even tokenize it
                    problems.append(f"{where}: unreadable formula ({exc})")
                    continue
                for t in items:
                    if t.type == "FUNC" and t.subtype == "OPEN":
                        name = t.value[:-1].upper()
                        depth += 1
                        deepest = max(deepest, depth)
                        bare = name.removeprefix("_XLFN.")
                        if name in ADD_IN:
                            continue
                        if bare in NEEDS_PREFIX and not name.startswith("_XLFN."):
                            problems.append(f"{where}: {bare} must be written _xlfn.{bare} for Excel")
                        elif bare not in CLASSIC and bare not in NEEDS_PREFIX:
                            problems.append(f"{where}: function {name} is not a known Excel function")
                    elif t.type == "FUNC" and t.subtype == "CLOSE":
                        depth -= 1
                    elif t.type == "OPERAND" and t.subtype == "TEXT" and len(t.value) > 257:
                        problems.append(f"{where}: text constant longer than 255 characters")
                if deepest > MAX_NESTING:
                    problems.append(f"{where}: more than {MAX_NESTING} nested functions")
        for dv in ws.data_validations.dataValidation:
            if dv.formula1 and len(dv.formula1) > 255:
                problems.append(f"{ws.title}: drop-down list longer than 255 characters")
    return problems
