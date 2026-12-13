"""Writing an input workbook: the blank template, or the worked example.

    talanton template my_company.xlsx            # blank, to fill in
    talanton template example.xlsx --example     # five fictional companies, filled in
"""

from __future__ import annotations

from datetime import date
from pathlib import Path

from openpyxl import Workbook
from openpyxl.comments import Comment
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.datavalidation import DataValidation

from ..data.damodaran import load_industries
from . import spec as S

INK, MUTED, BLUE, RULE = "1C1C1A", "7A7770", "0000FF", "D9D6CF"
FILL_INPUT, FILL_BAND, FILL_HEAD = "FFF8E1", "EFEDE7", "F6F5F1"
FONT = "Arial"


def _font(color=INK, bold=False, italic=False, size=10):
    return Font(name=FONT, color=color, bold=bold, italic=italic, size=size)


def _fill(color):
    return PatternFill("solid", start_color=color, end_color=color)


def _title(ws, text: str, sub: str = "") -> None:
    ws["A1"] = text
    ws["A1"].font = _font(bold=True, size=14)
    if sub:
        ws["A2"] = sub
        ws["A2"].font = _font(MUTED, italic=True)
    ws.sheet_view.showGridLines = False


def _header(ws, labels: list[str], row: int = S.HEADER_ROW, start: int = 1) -> None:
    for i, label in enumerate(labels):
        c = ws.cell(row, start + i, label)
        c.font = _font(bold=True)
        c.fill = _fill(FILL_HEAD)
        c.alignment = Alignment(wrap_text=True, vertical="bottom")
    ws.row_dimensions[row].height = 30


def _input(cell, value=None, fmt: str | None = None) -> None:
    if value is not None:
        cell.value = value
    cell.font = _font(BLUE)
    cell.fill = _fill(FILL_INPUT)
    if fmt:
        cell.number_format = fmt


def _band(ws, row: int, text: str, width: int) -> None:
    for c in range(1, width + 1):
        ws.cell(row, c).fill = _fill(FILL_BAND)
    ws.cell(row, 2, text).font = _font(bold=True)


def _widths(ws, widths: dict[str, float]) -> None:
    for col, w in widths.items():
        ws.column_dimensions[col].width = w


FMT_M = '#,##0.0;(#,##0.0);"-"'
FMT_PCT = "0.0%"
FMT_PRICE = "#,##0.00"
FMT_DATE = "yyyy-mm-dd"


def _readme(wb: Workbook, example: bool) -> None:
    ws = wb.create_sheet(S.README)
    _title(ws, "Talanton input workbook",
           "Type the accounts of a target and its peers, then drop this file into Talanton (app, or "
           "`talanton run --input file.xlsx`).")
    lines = [
        ("What it is for", None),
        ("Value a company that is not in the SEC data: a European or private company, a case study, a fictional company.", 1),
        ("Talanton reads this file, builds the same model as for a US listed company, and writes the Excel workbook "
         "with live formulas.", 1),
        ("", None),
        ("What is required", None),
        ("Companies: one row per company. Exactly one Target; peers are optional but give the comparables method.", 1),
        ("One sheet per company, named exactly like its ID (duplicate the sheet '_Company' and rename it).", 1),
        ("Target: at least two fiscal years (three or more is better), every line marked ● filled. "
         "An LTM column (last twelve months) is optional.", 1),
        ("Peer: only the last column is needed (LTM, or the last fiscal year): revenue, EBIT, D&A, net income, cash, debt.", 1),
        ("Market: the risk-free rate at least.", 1),
        ("Precedents, Assumptions, Scenarios: optional.", 1),
        ("", None),
        ("Conventions", None),
        ("Amounts in millions of the reporting currency. Share prices and strikes in currency units. "
         "Share counts in millions.", 1),
        ("Expenses are entered as positive figures (D&A, capex, interest expense, tax, dividends, buybacks).", 1),
        ("Percentages as percentages (25.8%), or as decimals (0.258).", 1),
        ("Blue cells on a cream fill: data to type. Column A of the company sheets holds the line keys: do not edit it.", 1),
        ("Each company is typed in its own currency. Companies in another currency than the valuation's are "
         "converted with the rates of the 'Market' sheet: income statement and cash flows at the average rate, "
         "balance sheet and share price at the closing rate.", 1),
        ("Revenue can be built from drivers (volume x price) and costs split into variable and fixed: the margin then "
         "moves with operating leverage. Or give a revenue growth and a margin (guidance): Talanton translates them.", 1),
        ("", None),
        ("What Talanton adds that a 10-K does not give", None),
        ("Precedent transactions (multiples paid for whole companies), pension deficit and equity investments in the "
         "bridge to equity value, the statutory tax rate of each country, management guidance in the Assumptions sheet, "
         "and your own scenarios.", 1),
        ("", None),
        ("Checks made when the file is read", None),
        ("Each problem is reported with its sheet and cell: missing line, text instead of a number, dates out of order, "
         "balance sheet out of balance, missing exchange rate, unknown sector...", 1),
    ]
    if example:
        lines[:0] = [("This file is a worked example: five fictional companies, all figures invented. "
                      "Nothing here describes a real company or real market data.", 2), ("", None)]
    r = 4
    for text, kind in lines:
        c = ws.cell(r, 1, text)
        c.font = _font(bold=kind is None and bool(text)) if kind != 2 else _font("A33A2C", bold=True)
        c.alignment = Alignment(wrap_text=True, vertical="top")
        r += 1
    _widths(ws, {"A": 120})


def _companies(wb: Workbook, rows: list[dict], industries: int) -> None:
    ws = wb.create_sheet(S.COMPANIES)
    _title(ws, "Companies", "One row per company. Required columns are marked ●. Hover a header for help.")
    _header(ws, [c.label for c in S.COMPANY_COLUMNS])
    for i, col in enumerate(S.COMPANY_COLUMNS, start=1):
        cell = ws.cell(S.HEADER_ROW, i)
        if col.required:
            ws.cell(S.HEADER_ROW - 1, i, "●").font = _font("A33A2C")
        if col.hint:
            cell.comment = Comment(col.hint, "Talanton")
    fmts = {"price": FMT_PRICE, "option_strike": FMT_PRICE, "price_date": FMT_DATE, "tax_rate": FMT_PCT,
            "beta": "0.00", "shares": FMT_M, "options": "0.000", "rsus": "0.000", "leases": FMT_M,
            "pensions": FMT_M, "associates": FMT_M}
    n = max(len(rows), 8)
    for k in range(n):
        data = rows[k] if k < len(rows) else {}
        for i, col in enumerate(S.COMPANY_COLUMNS, start=1):
            _input(ws.cell(S.FIRST_ROW + k, i), data.get(col.key), fmts.get(col.key))
    last = S.FIRST_ROW + n - 1
    keys = [c.key for c in S.COMPANY_COLUMNS]
    for key, formula in (("role", f'"{S.TARGET},{S.PEER}"'), ("currency", '"' + ",".join(S.CURRENCIES) + '"'),
                         ("accounting", '"' + ",".join(S.STANDARDS) + '"'),
                         ("industry", f"=Lists!$A$5:$A${4 + industries}")):
        letter = get_column_letter(keys.index(key) + 1)
        dv = DataValidation(type="list", formula1=formula, allow_blank=True)
        dv.add(f"{letter}{S.FIRST_ROW}:{letter}{last + 20}")
        ws.add_data_validation(dv)
    widths = {"A": 14, "B": 28, "C": 9, "D": 9, "E": 12, "R": 46}
    for i in range(6, 18):
        widths.setdefault(get_column_letter(i), 14)
    widths["Q"] = 26
    _widths(ws, widths)
    ws.freeze_panes = "C5"


def _company_sheet(wb: Workbook, cid: str, name: str, currency: str, periods: list[tuple[str, date | None]],
                   values: dict[str, list] | None = None) -> None:
    ws = wb.create_sheet(cid)
    _title(ws, f"{name} ({cid})" if cid != "_Company" else "Company template: duplicate this sheet, rename it with the ID",
           f"Millions of {currency}. Fiscal years left to right, then the optional LTM column. "
           "● required for the target, ○ required for a peer (last column only).")
    _header(ws, ["Key", "Line", "Req."] + [p for p, _ in periods])
    r = S.FIRST_ROW
    section = None
    width = 3 + len(periods)
    for line in S.LINES:
        if line.section != section and line.key != "period_end":
            _band(ws, r, line.section, width)
            r += 1
        section = line.section
        ws.cell(r, 1, line.key).font = _font(MUTED, size=8)
        label = ws.cell(r, 2, line.label)
        label.font = _font(bold=line.key in ("revenue", "ebit", "net_income", "total_assets"))
        if line.hint:
            label.comment = Comment(line.hint, "Talanton")
        ws.cell(r, 3, "●" if line.target else ("○" if line.peer else "")).font = _font("A33A2C")
        ws.cell(r, 3).alignment = Alignment(horizontal="center")
        for j, (_, end) in enumerate(periods):
            cell = ws.cell(r, 4 + j)
            if line.key == "period_end":
                _input(cell, end, FMT_DATE)
            else:
                v = values.get(line.key, [None] * len(periods))[j] if values else None
                _input(cell, None if v is None else round(v, 1), FMT_M)
        r += 1
    _widths(ws, {"A": 12, "B": 52, "C": 5, **{get_column_letter(4 + j): 12 for j in range(len(periods))}})
    ws.freeze_panes = "D5"


def _market(wb: Workbook, values: dict) -> None:
    ws = wb.create_sheet(S.MARKET)
    _title(ws, "Market inputs", "Rates of the reporting currency, as decimals or percentages.")
    _header(ws, ["Key", "Input", "Value", "Help"])
    for i, (key, label, required, hint) in enumerate(S.MARKET_FIELDS):
        r = S.FIRST_ROW + i
        ws.cell(r, 1, key).font = _font(MUTED, size=8)
        ws.cell(r, 2, label + (" ●" if required else "")).font = _font()
        _input(ws.cell(r, 3), values.get(key), None if key in S.TEXT_MARKET_KEYS else "0.00%")
        ws.cell(r, 4, hint).font = _font(MUTED, italic=True)
    r = S.FIRST_ROW + len(S.MARKET_FIELDS) + 1
    _band(ws, r, "Exchange rates (only if some companies report in another currency)", 4)
    _header(ws, ["Key", "Currency", "Closing rate", "Average rate"], row=r + 1)
    ws.cell(r + 1, 5, S.FX_HELP).font = _font(MUTED, italic=True)
    rates = list((values.get("fx") or {}).items())
    for k in range(max(len(rates), 4)):
        row = r + 2 + k
        ws.cell(row, 1, S.FX_KEY).font = _font(MUTED, size=8)
        code, (closing, average) = rates[k] if k < len(rates) else (None, (None, None))
        _input(ws.cell(row, 2), code)
        _input(ws.cell(row, 3), closing, "0.0000")
        _input(ws.cell(row, 4), average, "0.0000")
    dv = DataValidation(type="list", formula1='"' + ",".join(S.CURRENCIES) + '"', allow_blank=True)
    dv.add(f"B{r + 2}:B{r + 12}")
    ws.add_data_validation(dv)
    _widths(ws, {"A": 20, "B": 46, "C": 16, "D": 60})


def _precedents(wb: Workbook, deals: list[dict]) -> None:
    ws = wb.create_sheet(S.PRECEDENTS)
    _title(ws, "Precedent transactions (optional)",
           "Past acquisitions of similar companies. Enterprise value at the offer price; target LTM figures at announcement.")
    _header(ws, [c.label for c in S.PRECEDENT_COLUMNS])
    fmts = {"date": FMT_DATE, "ev": FMT_M, "revenue": FMT_M, "ebitda": FMT_M}
    for k in range(max(len(deals), 10)):
        d = deals[k] if k < len(deals) else {}
        for i, col in enumerate(S.PRECEDENT_COLUMNS, start=1):
            _input(ws.cell(S.FIRST_ROW + k, i), d.get(col.key), fmts.get(col.key))
    letter = get_column_letter([c.key for c in S.PRECEDENT_COLUMNS].index("currency") + 1)
    dv = DataValidation(type="list", formula1='"' + ",".join(S.CURRENCIES) + '"', allow_blank=True)
    dv.add(f"{letter}{S.FIRST_ROW}:{letter}{S.FIRST_ROW + 40}")
    ws.add_data_validation(dv)
    _widths(ws, {"A": 14, "B": 30, "C": 30, "D": 16, "E": 16, "F": 16, "G": 10, "H": 60})


def _assumptions(wb: Workbook, values: dict) -> None:
    ws = wb.create_sheet(S.ASSUMPTIONS)
    _title(ws, "Assumptions (optional)",
           "Leave blank to keep Talanton's defaults. Annual lines: year 1 is the current fiscal year; fill from year 1, "
           "the last value is repeated if you give fewer years than projected.")
    _header(ws, ["Key", "Assumption"] + [f"Year {i}" for i in range(1, S.MAX_YEARS + 1)])
    r = S.FIRST_ROW
    for key in S.ANNUAL_KEYS + S.SCALAR_KEYS:
        ws.cell(r, 1, key).font = _font(MUTED, size=8)
        ws.cell(r, 2, S.ASSUMPTION_HELP[key]).font = _font()
        span = S.MAX_YEARS if key in S.ANNUAL_KEYS else 1
        given = values.get(key)
        given = given if isinstance(given, list) else ([given] if given is not None else [])
        fmt = (FMT_M if key in ("distributions", "min_cash", "fixed_costs") else "0" if key == "fee_amortization_years"
               else '0.0"x"' if "multiple" in key or "leverage" in key or key == "rcf_size" else FMT_PCT)
        for j in range(span):
            _input(ws.cell(r, 3 + j), given[j] if j < len(given) else None, fmt)
        r += 1
    _widths(ws, {"A": 20, "B": 50, **{get_column_letter(3 + j): 10 for j in range(S.MAX_YEARS)}})


def _scenarios(wb: Workbook, rows: list[tuple]) -> None:
    ws = wb.create_sheet(S.SCENARIOS)
    _title(ws, "Scenarios (optional)",
           "Each row moves one assumption in one scenario. How: shift (adds, e.g. +0.01 = one point), "
           "scale (multiplies, e.g. 1.1), value (replaces).")
    _header(ws, ["Scenario", "Assumption (key)", "How", "Value", "Comment"])
    for k in range(max(len(rows), 12)):
        row = rows[k] if k < len(rows) else ()
        for i in range(5):
            _input(ws.cell(S.FIRST_ROW + k, i + 1), row[i] if i < len(row) else None)
    dv = DataValidation(type="list", formula1='"shift,scale,value"', allow_blank=True)
    dv.add(f"C{S.FIRST_ROW}:C{S.FIRST_ROW + 60}")
    ws.add_data_validation(dv)
    keys = DataValidation(type="list", formula1=f"=Lists!$C$5:$C${4 + len(S.ANNUAL_KEYS + S.SCALAR_KEYS)}",
                          allow_blank=True)
    keys.add(f"B{S.FIRST_ROW}:B{S.FIRST_ROW + 60}")
    ws.add_data_validation(keys)
    _widths(ws, {"A": 16, "B": 22, "C": 10, "D": 10, "E": 60})


def _lists(wb: Workbook) -> int:
    ws = wb.create_sheet(S.LISTS)
    _title(ws, "Lists used by the drop-down menus", "Sectors: A. Damodaran (NYU Stern), US industries.")
    _header(ws, ["Sector (Damodaran)", "", "Assumption keys"])
    names = list(load_industries())
    for i, n in enumerate(names):
        ws.cell(S.FIRST_ROW + i, 1, n)
    for i, k in enumerate(S.ANNUAL_KEYS + S.SCALAR_KEYS):
        ws.cell(S.FIRST_ROW + i, 3, k)
    _widths(ws, {"A": 40, "C": 24})
    return len(names)


def write_template(path: Path, example: bool = False) -> Path:
    from .example import EXAMPLE

    wb = Workbook()
    wb.remove(wb.active)
    data = EXAMPLE if example else None
    _readme(wb, example)
    n_industries = 0
    companies = data["companies"] if data else []
    # the Lists sheet is referenced by validations: create it, then move it to the end
    lists_count = _lists(wb)
    n_industries = lists_count
    _companies(wb, companies, n_industries)
    _market(wb, data["market"] if data else {})
    if data:
        for c in data["companies"]:
            st = data["statements"][c["id"]]
            _company_sheet(wb, c["id"], c["name"], c["currency"], st["periods"], st["values"])
    blank_years = date.today().year
    _company_sheet(wb, "_Company", "", "the reporting currency",
                   [(f"FY{blank_years - 5 + i}", None) for i in range(5)] + [(S.LTM, None)])
    _precedents(wb, data["precedents"] if data else [])
    _assumptions(wb, data["assumptions"] if data else {})
    _scenarios(wb, data["scenarios"] if data else [])
    wb.move_sheet(S.LISTS, offset=len(wb.sheetnames))
    wb[S.LISTS].sheet_state = "visible"
    wb.active = 0
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(path)
    return path
