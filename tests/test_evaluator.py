"""The spreadsheet engine of the app: it must compute the workbook exactly like LibreOffice and Python."""

import math
from datetime import date

import pytest
from openpyxl import Workbook

from talanton.excel import build_workbook
from talanton.excel.evaluator import DIV0, SpreadsheetModel, XlError, format_value, parse
from talanton.engine import compute


def _model(cells: dict) -> SpreadsheetModel:
    wb = Workbook()
    ws = wb.active
    ws.title = "S"
    for ref, v in cells.items():
        ws[ref] = v
    return SpreadsheetModel(wb)


@pytest.mark.parametrize("formula, expected", [
    ("=1+2*3", 7), ("=(1+2)*3", 9), ("=-2^2", 4), ("=2^3^2", 64), ("=10/4", 2.5), ("=50%", 0.5),
    ("=IF(A1>1,\"big\",\"small\")", "small"), ("=IFERROR(1/0,7)", 7), ("=SUM(A1:A3)", 6), ("=MAX(A1:A3,10)", 10),
    ("=MEDIAN(A1:A3)", 2), ("=QUARTILE(A1:A3,1)", 1.5), ("=SUMPRODUCT(A1:A3*B1:B3)", 1 * 4 + 2 * 5 + 3 * 6),
    ("=SUMPRODUCT(A1:A3,B1:B3/(1+0.1)^A1:A3)", sum(a * b / 1.1 ** a for a, b in zip((1, 2, 3), (4, 5, 6)))),
    ("=INDEX(B1:B3,2)", 5), ("=COUNT(A1:A3,C1)", 3), ("=COUNTIF(C1:C3,\"error\")", 2), ("=AND(A1>0,A2>1)", True),
    ("=\"a\"&A1", "a1"), ("=ABS(-3)", 3), ("=N(C1)", 0), ("=A1=1", True), ("=C2<>\"x\"", True),
])
def test_formulas(formula, expected):
    m = _model({"A1": 1, "A2": 2, "A3": 3, "B1": 4, "B2": 5, "B3": 6, "C1": "ERROR", "C2": "warning", "C3": "Error",
                "D1": formula})
    v = m.get("D1", "S")
    assert v == pytest.approx(expected) if isinstance(expected, (int, float)) and not isinstance(expected, bool) else v == expected


def test_errors_and_dates():
    m = _model({"A1": 0, "B1": "=1/A1", "C1": "=B1+1", "D1": date(2026, 9, 30), "E1": "=EDATE(D1,12)", "F1": "=D1+1"})
    assert m.get("B1", "S") == DIV0 and m.get("C1", "S") == DIV0
    assert format_value(m.get("E1", "S"), "yyyy-mm-dd") == "2027-09-30"
    m.set("S", "A1", 4)
    assert m.get("B1", "S") == 0.25 and m.get("C1", "S") == 1.25


def test_circular_reference_does_not_hang():
    m = _model({"A1": "=B1+1", "B1": "=A1+1"})
    assert isinstance(m.get("A1", "S"), XlError)


def test_number_formats():
    assert format_value(-1234.56, '#,##0.0;(#,##0.0);"-"') == "(1,234.6)"
    assert format_value(0, '#,##0.0;(#,##0.0);"-"') == "-"
    assert format_value(0.0750, "0.00%") == "7.50%"
    assert format_value(12.34, '0.0"x";(0.0"x");"-"') == "12.3x"


def test_parse_rejects_nothing_the_workbook_writes(result):
    wb, _ = build_workbook(result, date(2026, 11, 16))
    for ws in wb.worksheets:
        for row in ws.iter_rows():
            for c in row:
                if isinstance(c.value, str) and c.value.startswith("="):
                    parse(c.value)


def test_engine_equals_python_on_every_key_figure(inputs):
    for overrides in ({}, {"option_strike": 5.0, "options": 20.0, "sub_leverage": 1.0, "sub_pik_rate": 0.03}):
        res = compute(inputs, overrides=overrides)
        wb, registry = build_workbook(res, date(2026, 11, 16))
        m = SpreadsheetModel(wb)
        assert m.errors() == []
        for key, expected in res.checkpoints().items():
            sheet, cell = registry[key]
            got = m.get(cell, sheet)
            assert math.isclose(got, expected, rel_tol=1e-9, abs_tol=1e-9), key


def test_editing_an_input_cell_moves_the_value_per_share(inputs):
    res = compute(inputs)
    wb, registry = build_workbook(res, date(2026, 11, 16))
    m = SpreadsheetModel(wb)
    sheet, cell = registry["dcf.share_gordon"]
    before = m.get(cell, sheet)
    s, ref = registry["input.terminal_growth"]
    m.set(s, ref, res.a.terminal_growth + 0.005)
    after = m.get(cell, sheet)
    expected = compute(inputs, overrides={"terminal_growth": res.a.terminal_growth + 0.005}).dcf.share_gordon
    assert after > before and math.isclose(after, expected, rel_tol=1e-9)
