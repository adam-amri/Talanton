"""Reading an input workbook: from Excel sheets typed by an analyst to the engine's inputs.

Every problem found is reported with its sheet and cell, all at once, so the
file can be fixed in one pass. Warnings do not stop the model; errors do.
"""

from __future__ import annotations

import io
import re
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path

from openpyxl import load_workbook
from openpyxl.utils import get_column_letter

from ..data.base import Quote
from ..data.damodaran import load_industries, normalize_region
from ..engine import Inputs
from ..model.assumptions import EQUITY_RISK_PREMIUM, EQUITY_RISK_PREMIUM_SOURCE, MarketInputs
from ..restatement.adjustments import Adjustments
from ..restatement.statements import BALANCE_LINES, FLOW_LINES, Company
from ..valuation.comps import Comparable
from ..valuation.precedents import Transaction
from . import spec as S

PERCENT_KEYS = {"revenue_growth", "ebitda_margin", "da_pct", "capex_pct", "nwc_pct", "terminal_growth",
                "specific_premium", "cost_of_debt", "acquisition_premium", "senior_rate", "cash_sweep", "sub_rate",
                "sub_pik_rate", "transaction_fees", "financing_fees", "target_irr", "tax_rate", "risk_free_rate",
                "equity_risk_premium", "base_rate", "loan_spread", "inflation", "volume_growth", "price_growth",
                "variable_cost_pct", "fixed_cost_growth", "rcf_fee", "mip_share", "mip_hurdle"}


class InputFileError(ValueError):
    def __init__(self, problems: list[str]):
        self.problems = problems
        head = f"The input file has {len(problems)} problem(s) to fix:" if len(problems) > 1 else "The input file has a problem:"
        super().__init__(head + "\n  - " + "\n  - ".join(problems))


@dataclass
class InputFile:
    inputs: Inputs
    scenarios: dict[str, dict] = field(default_factory=dict)
    companies: list[tuple[str, str, str]] = field(default_factory=list)      # (id, name, role)
    warnings: list[str] = field(default_factory=list)
    name: str = ""


def _number(v) -> float | None:
    if v is None or (isinstance(v, str) and not v.strip()):
        return None
    if isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return float(v)
    text = str(v).strip().replace(" ", "").replace(" ", "")
    pct = text.endswith("%")
    text = text.rstrip("%")
    if text.startswith("(") and text.endswith(")"):           # accounting negative: (12.5)
        text = "-" + text[1:-1]
    if "," in text and "." in text:
        text = text.replace(",", "")                             # 1,234.5
    elif text.count(",") == 1 and len(text.split(",")[1]) != 3:
        text = text.replace(",", ".")                            # 12,5 (decimal comma)
    else:
        text = text.replace(",", "")
    try:
        x = float(text)
    except ValueError:
        raise ValueError(f"not a number: {v!r}") from None
    return x / 100 if pct else x


def _date(v) -> date | None:
    if v is None or (isinstance(v, str) and not v.strip()):
        return None
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    try:
        return date.fromisoformat(str(v).strip()[:10])
    except ValueError:
        raise ValueError(f"not a date: {v!r} (expected YYYY-MM-DD)") from None


class _Reader:
    def __init__(self, wb, name: str):
        self.wb = wb
        self.name = name
        self.errors: list[str] = []
        self.warnings: list[str] = []
        self.reporting = "USD"
        self.fx: dict[str, tuple[float, float]] = {}

    # -- helpers ---------------------------------------------------------------
    def sheet(self, title: str, required: bool = True):
        for ws in self.wb.worksheets:
            if ws.title.strip().lower() == title.lower():
                return ws
        if required:
            self.errors.append(f"Sheet '{title}' is missing.")
        return None

    def num(self, ws, row: int, col: int, what: str) -> float | None:
        try:
            return _number(ws.cell(row, col).value)
        except ValueError as exc:
            self.errors.append(f"{ws.title}!{get_column_letter(col)}{row} ({what}): {exc}.")
            return None

    def day(self, ws, row: int, col: int, what: str) -> date | None:
        try:
            return _date(ws.cell(row, col).value)
        except ValueError as exc:
            self.errors.append(f"{ws.title}!{get_column_letter(col)}{row} ({what}): {exc}.")
            return None

    @staticmethod
    def header_columns(ws) -> dict[str, int]:
        out = {}
        for c in range(1, ws.max_column + 1):
            v = ws.cell(S.HEADER_ROW, c).value
            if v is not None and str(v).strip():
                out[str(v).strip().lower()] = c
        return out

    def table(self, ws, columns) -> list[tuple[int, dict]]:
        """Rows of a table whose header is on HEADER_ROW: [(row, {key: raw value})]."""
        found = self.header_columns(ws)
        index = {}
        for col in columns:
            c = found.get(col.label.lower())
            if c is None and col.required:
                self.errors.append(f"{ws.title}: column '{col.label}' not found on row {S.HEADER_ROW}.")
            index[col.key] = c
        rows = []
        for r in range(S.FIRST_ROW, ws.max_row + 1):
            raw = {k: (ws.cell(r, c).value if c else None) for k, c in index.items()}
            if all(v is None or (isinstance(v, str) and not v.strip()) for v in raw.values()):
                continue
            rows.append((r, raw | {"_cols": index}))
        return rows

    # -- companies ---------------------------------------------------------------
    def companies(self) -> list[dict]:
        ws = self.sheet(S.COMPANIES)
        if ws is None:
            return []
        out = []
        for r, raw in self.table(ws, S.COMPANY_COLUMNS):
            cols = raw["_cols"]
            c = {"row": r}
            for col in S.COMPANY_COLUMNS:
                v = raw.get(col.key)
                where = f"{ws.title}!{get_column_letter(cols[col.key]) if cols[col.key] else '?'}{r}"
                if col.kind in ("text", "choice"):
                    c[col.key] = None if v is None else str(v).strip() or None
                elif col.kind == "date":
                    try:
                        c[col.key] = _date(v)
                    except ValueError as exc:
                        self.errors.append(f"{where} ({col.label}): {exc}.")
                        c[col.key] = None
                else:
                    try:
                        c[col.key] = _number(v)
                    except ValueError as exc:
                        self.errors.append(f"{where} ({col.label}): {exc}.")
                        c[col.key] = None
                if col.required and c[col.key] is None:
                    self.errors.append(f"{where}: '{col.label}' is required.")
            if c.get("id"):
                c["id"] = c["id"].upper()
                if not re.fullmatch(r"[A-Z0-9][A-Z0-9.\-]{0,15}", c["id"]):
                    self.errors.append(f"{ws.title}!A{r}: ID '{c['id']}' should be letters, digits, dots or dashes "
                                       "(16 characters at most).")
            role = (c.get("role") or "").strip().lower()
            c["role"] = S.TARGET if role == "target" else S.PEER if role == "peer" else c.get("role")
            if c["role"] not in (S.TARGET, S.PEER) and c.get("role"):
                self.errors.append(f"{ws.title}!row {r}: role must be 'Target' or 'Peer', not '{c['role']}'.")
            if c.get("currency"):
                c["currency"] = c["currency"].upper()
            std = (c.get("accounting") or "").replace(" ", "").upper()
            c["accounting"] = ("IFRS" if std == "IFRS" else "US GAAP" if std in ("USGAAP", "GAAP") else
                               ("US GAAP" if c.get("currency") == "USD" else "IFRS"))
            if c.get("tax_rate") is not None and c["tax_rate"] > 1:
                c["tax_rate"] /= 100
            out.append(c)
        targets = [c for c in out if c.get("role") == S.TARGET]
        if out and len(targets) != 1:
            self.errors.append(f"{S.COMPANIES}: exactly one company must have the role 'Target' "
                               f"({len(targets)} found).")
        ids = [c.get("id") for c in out if c.get("id")]
        for dup in sorted({i for i in ids if ids.count(i) > 1}):
            self.errors.append(f"{S.COMPANIES}: ID '{dup}' is used twice.")
        if not out:
            self.errors.append(f"{S.COMPANIES}: no company listed (first row of data: {S.FIRST_ROW}).")
        return out

    def statements(self, info: dict) -> dict | None:
        """The company's own sheet -> {"periods": [(label, col)], "values": {key: {label: value}}, "rows": {...}}."""
        ws = self.sheet(info["id"], required=False)
        if ws is None:
            self.errors.append(f"No sheet named '{info['id']}' for {info.get('name') or info['id']} "
                               "(duplicate the sheet '_Company' and rename it with the ID).")
            return None
        periods = []
        for c in range(4, ws.max_column + 1):
            label = ws.cell(S.HEADER_ROW, c).value
            if label is None or not str(label).strip():
                if periods:
                    break
                continue
            periods.append((str(label).strip(), c))
        if not periods:
            self.errors.append(f"{ws.title}: no period in the header row {S.HEADER_ROW} (from column D).")
            return None
        rows = {}
        for r in range(S.FIRST_ROW, ws.max_row + 1):
            key = ws.cell(r, 1).value
            if key is not None and str(key).strip() in S.LINE_KEYS:
                rows[str(key).strip()] = r
        missing = [k for k in S.LINE_KEYS if k not in rows]
        if missing:
            self.errors.append(f"{ws.title}: line key(s) missing in column A: {', '.join(missing)}.")
            return None
        values: dict[str, dict[str, object]] = {k: {} for k in S.LINE_KEYS}
        for label, col in periods:
            values["period_end"][label] = self.day(ws, rows["period_end"], col, "period end")
            for key in S.LINE_KEYS[1:]:
                values[key][label] = self.num(ws, rows[key], col, key)
        ltm = [p for p in periods if p[0].upper() == S.LTM]
        if ltm and periods[-1][0].upper() != S.LTM:
            self.errors.append(f"{ws.title}: the LTM column must be the last one.")
        fy = [p for p in periods if p[0].upper() != S.LTM]
        ends = [values["period_end"][label] for label, _ in fy]
        if all(ends) and any(b <= a for a, b in zip(ends, ends[1:])):
            self.errors.append(f"{ws.title}: fiscal years must be in chronological order, left to right.")
        return {"sheet": ws.title, "periods": periods, "fy": fy, "ltm": ltm[0] if ltm else None,
                "values": values, "rows": rows, "ws": ws}

    def _require(self, st: dict, keys, labels, who: str) -> bool:
        ok = True
        for key in keys:
            for label in labels:
                if st["values"][key][label] is None:
                    col = dict(st["periods"])[label]
                    line = next(x.label for x in S.LINES if x.key == key)
                    self.errors.append(f"{st['sheet']}!{get_column_letter(col)}{st['rows'][key]}: "
                                       f"'{line}' is required for {who} ({label}).")
                    ok = False
        return ok

    def build(self, info: dict, st: dict, is_target: bool) -> Company | None:
        v = st["values"]
        fy_labels = [label for label, _ in st["fy"]]
        last_label = st["ltm"][0] if st["ltm"] else (fy_labels[-1] if fy_labels else None)
        if last_label is None:
            self.errors.append(f"{st['sheet']}: at least one period is needed.")
            return None
        if is_target:
            if len(fy_labels) < 2:
                self.errors.append(f"{st['sheet']}: the target needs at least two fiscal years (three or more recommended).")
                return None
            required = [x.key for x in S.LINES if x.target]
            if not self._require(st, required, fy_labels, "the target"):
                return None
            if st["ltm"] and not self._require(st, ("period_end", "revenue", "ebit", "da", "net_income"),
                                                [last_label], "the LTM column"):
                return None
        else:
            required = [x.key for x in S.LINES if x.peer]
            if not self._require(st, required, [last_label], "a peer"):
                return None
            fy_labels = [last_label]

        src = f"Input file, sheet '{st['sheet']}'"
        sources: dict[str, str] = {}
        hist: dict[str, list] = {k: [] for k in FLOW_LINES + BALANCE_LINES}
        fiscal_years = []
        for label in fy_labels:
            g = lambda k: v[k][label]                                     # noqa: E731
            revenue, ebit, da = g("revenue"), g("ebit"), g("da")
            impairments, ebitda_adj = g("impairments") or 0.0, g("ebitda_adj") or 0.0
            interest_expense, interest_income = g("interest_expense") or 0.0, g("interest_income") or 0.0
            pretax = g("pretax_income")
            if pretax is None:
                pretax = ebit - interest_expense + interest_income
                sources["pretax_income"] = "EBIT - interest expense + interest income (left blank in the file)"
            net_income = g("net_income")
            tax = g("income_tax")
            if tax is None and net_income is not None:
                tax = pretax - net_income
                sources["income_tax"] = "Pre-tax income - net income (left blank in the file)"
            cfo = g("cfo")
            if cfo is None and net_income is not None:
                cfo = net_income + da + (g("sbc") or 0.0)
                sources["cfo"] = "Estimated: net income + D&A + stock-based compensation (left blank in the file)"
            row = {"revenue": revenue, "gross_profit": g("gross_profit"), "ebit": ebit, "da": da,
                   "impairments": impairments, "ebitda_adj": ebitda_adj,
                   "ebitda_reported": ebit + da, "ebitda_adjusted": ebit + da + impairments + ebitda_adj,
                   "ebit_adjusted": ebit + impairments + ebitda_adj, "interest_expense": interest_expense,
                   "interest_income": interest_income, "pretax_income": pretax, "income_tax": tax,
                   "net_income": net_income, "sbc": g("sbc"), "cfo": cfo, "capex": g("capex"),
                   "buybacks": g("buybacks") or 0.0, "dividends": g("dividends") or 0.0}
            if is_target:
                cash, ca, ta = g("cash"), g("current_assets"), g("total_assets")
                fixed, goodwill = g("net_fixed_assets") or 0.0, g("goodwill") or 0.0
                ocl, debt, equity = g("operating_current_liabilities"), g("debt"), g("equity")
                tle = g("total_liabilities_equity") or ta
                if ca < cash:
                    self.errors.append(f"{st['sheet']} ({label}): total current assets ({ca:,.1f}) are below cash "
                                       f"({cash:,.1f}). Current assets must include cash.")
                row |= {"cash": cash, "operating_current_assets": ca - cash, "net_fixed_assets": fixed,
                        "goodwill": goodwill, "other_assets": ta - ca - fixed - goodwill, "total_assets": ta,
                        "operating_current_liabilities": ocl, "debt": debt,
                        "other_liabilities": tle - ocl - debt - equity, "equity": equity,
                        "total_liabilities_equity": tle, "nwc": ca - cash - ocl, "minorities": g("minorities") or 0.0}
                if row["other_assets"] < -0.5:
                    self.warnings.append(f"{st['sheet']} ({label}): the asset lines add up to more than total assets "
                                         f"({-row['other_assets']:,.1f} too much). Check the balance sheet.")
            else:
                row |= {k: None for k in BALANCE_LINES}
                row |= {"cash": g("cash"), "debt": g("debt"), "minorities": g("minorities") or 0.0}
            for k in hist:
                hist[k].append(row.get(k))
            fiscal_years.append(v["period_end"][label])

        for line in S.LINES:
            r = st["rows"][line.key]
            sources.setdefault(line.key, f"{src}, row {r}")
        sources.setdefault("ebitda_reported", "EBIT + D&A")

        lv = {k: v[k][last_label] for k in S.LINE_KEYS}
        ltm = {"revenue": lv["revenue"], "gross_profit": lv["gross_profit"], "ebit": lv["ebit"], "da": lv["da"],
               "impairments": lv["impairments"] or 0.0, "ebitda_adj": lv["ebitda_adj"] or 0.0,
               "net_income": lv["net_income"], "net_income_adj": lv["net_income_adj"] or 0.0}
        ltm["ebitda_reported"] = ltm["ebit"] + ltm["da"]
        ltm["ebitda_adjusted"] = ltm["ebitda_reported"] + ltm["impairments"] + ltm["ebitda_adj"]
        ltm["ebit_adjusted"] = ltm["ebitda_adjusted"] - ltm["da"]
        ltm["net_income_adjusted"] = ltm["net_income"] + ltm["net_income_adj"]
        ltm_date = v["period_end"][last_label]

        def latest(key):
            x = lv[key]
            return x if x is not None else (hist[key][-1] if hist[key] else None)
        balance = {"cash": latest("cash"), "debt": latest("debt"), "minorities": latest("minorities") or 0.0}
        if balance["cash"] is None or balance["debt"] is None:
            self.errors.append(f"{st['sheet']}: cash and financial debt are needed for the last period.")
            return None
        if is_target:
            fy_hist = {k: [v[k][label] for label in fy_labels] for k in ("net_income_adj",)}
            adjustments = Adjustments(
                ebitda={d.isoformat(): x for d, x in zip(fiscal_years, hist["ebitda_adj"]) if x} |
                       ({"LTM": ltm["ebitda_adj"]} if ltm["ebitda_adj"] else {}),
                net_income={d.isoformat(): (x or 0.0) for d, x in zip(fiscal_years, fy_hist["net_income_adj"]) if x} |
                           ({"LTM": ltm["net_income_adj"]} if ltm["net_income_adj"] else {}),
                ebitda_source="Other EBITDA adjustments of the input file" if any(hist["ebitda_adj"]) or ltm["ebitda_adj"] else "",
                net_income_source=("Net income adjustments of the input file"
                                   if any(fy_hist["net_income_adj"]) or ltm["net_income_adj"] else ""))
            if st["ltm"]:
                gap = (ltm_date - fiscal_years[-1]).days
                if gap <= 0 or gap > 366:
                    self.errors.append(f"{st['sheet']}: the LTM period must end after the last fiscal year, "
                                       "within twelve months of it.")
                elif gap < 360:
                    self.warnings.append(f"{info['id']}: dividends and buybacks paid since the last year end are "
                                         "not in the file; the first projected year assumes none.")
        else:
            adjustments = Adjustments()
        return Company(
            ticker=info["id"], name=info["name"], cik=0, fiscal_years=fiscal_years, hist=hist,
            ltm_date=ltm_date, ltm=ltm, balance_date=ltm_date, balance=balance, distributions_ytd=0.0,
            shares=info["shares"], shares_source=f"shares outstanding entered in the input file ({self.name})",
            options=info.get("options") or 0.0, option_strike=info.get("option_strike") or 0.0,
            rsus=info.get("rsus") or 0.0,
            dilution_source=("Options and RSUs entered in the input file." if info.get("options") or info.get("rsus")
                             else "No option or RSU entered in the input file."),
            lease_liabilities=info.get("leases") or 0.0, sources=sources, adjustments=adjustments,
            filings={"annual": f"sheet '{st['sheet']}'"}, warnings=[], currency=info.get("currency") or "USD",
            data_source=f"input file {self.name}",
            other_bridge=(info.get("pensions") or 0.0) - (info.get("associates") or 0.0),
            tax_rate=info.get("tax_rate"), accounting=info["accounting"])

    # -- market, precedents, assumptions, scenarios ---------------------------------
    def market(self) -> dict:
        ws = self.sheet(S.MARKET)
        out: dict = {}
        if ws is None:
            return out
        out["fx"] = {}
        for r in range(S.FIRST_ROW, ws.max_row + 1):
            key = ws.cell(r, 1).value
            if key is None:
                continue
            key = str(key).strip()
            if key == S.FX_KEY:
                code = str(ws.cell(r, 2).value or "").strip().upper()
                closing, average = self.num(ws, r, 3, f"rate {code}"), self.num(ws, r, 4, f"rate {code}")
                if not code and closing is None:
                    continue
                if not re.fullmatch(r"[A-Z]{3}", code) or closing is None or closing <= 0:
                    self.errors.append(f"{ws.title}!row {r}: an exchange rate needs a currency code (GBP...) and a "
                                       "positive closing rate.")
                    continue
                out["fx"][code] = (closing, average if average and average > 0 else closing)
            elif key in S.TEXT_MARKET_KEYS:
                v = ws.cell(r, 3).value
                out[key] = str(v).strip() if v not in (None, "") else None
            elif key in {k for k, *_ in S.MARKET_FIELDS}:
                x = self.num(ws, r, 3, key)
                if x is not None and key in PERCENT_KEYS and x > 1:
                    x /= 100
                out[key] = x
        if out.get("risk_free_rate") is None:
            self.errors.append(f"{S.MARKET}: the risk-free rate is required.")
        return out

    def precedents(self) -> list[Transaction]:
        ws = self.sheet(S.PRECEDENTS, required=False)
        if ws is None:
            return []
        deals = []
        for r, raw in self.table(ws, S.PRECEDENT_COLUMNS):
            try:
                ev = _number(raw["ev"])
                rev, ebitda = _number(raw.get("revenue")), _number(raw.get("ebitda"))
                when = _date(raw.get("date"))
            except ValueError as exc:
                self.errors.append(f"{ws.title}!row {r}: {exc}.")
                continue
            if not raw.get("target") or ev is None:
                self.errors.append(f"{ws.title}!row {r}: a deal needs a target and an enterprise value.")
                continue
            if rev is None and ebitda is None:
                self.warnings.append(f"{ws.title}!row {r}: no revenue nor EBITDA, the deal gives no multiple.")
            code = str(raw.get("currency") or "").strip().upper()
            source = str(raw.get("source") or "").strip()
            if code and code != self.reporting:
                if code not in self.fx:
                    self.errors.append(f"{ws.title}!row {r}: no exchange rate for {code} in '{S.MARKET}'.")
                    continue
                k = self.fx[code][0]
                ev, rev, ebitda = ev * k, None if rev is None else rev * k, None if ebitda is None else ebitda * k
                source = (source + "; " if source else "") + f"converted from {code} at {k:.4f}"
            deals.append(Transaction(when, str(raw["target"]).strip(), str(raw.get("acquirer") or "").strip(),
                                     ev, rev, ebitda, source))
        return deals

    def assumptions(self) -> dict:
        ws = self.sheet(S.ASSUMPTIONS, required=False)
        out: dict = {}
        if ws is None:
            return out
        for r in range(S.FIRST_ROW, ws.max_row + 1):
            key = ws.cell(r, 1).value
            if key is None or str(key).strip() not in S.ANNUAL_KEYS + S.SCALAR_KEYS:
                continue
            key = str(key).strip()
            values = [self.num(ws, r, c, key) for c in range(3, 3 + (S.MAX_YEARS if key in S.ANNUAL_KEYS else 1))]
            while values and values[-1] is None:
                values.pop()
            if not values:
                continue
            if None in values:
                self.errors.append(f"{ws.title}!row {r} ({key}): fill the years from the first one, without gaps.")
                continue
            if key in PERCENT_KEYS and any(abs(x) > 1.5 for x in values):
                values = [x / 100 for x in values]
                self.warnings.append(f"{ws.title}!row {r} ({key}): values read as percentages (divided by 100).")
            out[key] = values if key in S.ANNUAL_KEYS else values[0]
        return out

    def scenarios(self) -> dict[str, dict]:
        ws = self.sheet(S.SCENARIOS, required=False)
        out: dict[str, dict] = {}
        if ws is None:
            return out
        for r in range(S.FIRST_ROW, ws.max_row + 1):
            name, key, how = (ws.cell(r, c).value for c in (1, 2, 3))
            if name is None and key is None:
                continue
            name, key, how = str(name or "").strip(), str(key or "").strip(), str(how or "").strip().lower()
            if not name or key not in S.ANNUAL_KEYS + S.SCALAR_KEYS + ("tax_rate", "risk_free_rate", "equity_risk_premium"):
                self.errors.append(f"{ws.title}!row {r}: scenario name and a known assumption are needed "
                                   f"(got '{name}', '{key}').")
                continue
            if name.lower() == "base":
                self.errors.append(f"{ws.title}!row {r}: 'base' is the reference case and cannot be a scenario name.")
                continue
            x = self.num(ws, r, 4, key)
            if x is None:
                continue
            if how in ("shift", "move"):
                out.setdefault(name, {})[key] = {"shift": x}
            elif how in ("scale", "multiply"):
                out.setdefault(name, {})[key] = {"scale": x}
            elif how in ("value", "set", ""):
                out.setdefault(name, {})[key] = x
            else:
                self.errors.append(f"{ws.title}!C{r}: 'How' must be shift, scale or value.")
        return out


FLOW_KEYS = {line.key for line in S.LINES} - set(S.BALANCE_KEYS) - {"period_end"}
MONEY_INFO = ("price", "option_strike", "leases", "pensions", "associates")


def _convert(info: dict, st: dict, closing: float, average: float, reporting: str) -> str:
    """Figures of one company in the reporting currency: flows at the average rate, the rest at the closing rate."""
    for key, by_period in st["values"].items():
        if key == "period_end":
            continue
        rate = average if key in FLOW_KEYS else closing
        for label, v in by_period.items():
            if isinstance(v, (int, float)):
                by_period[label] = v * rate
    for key in MONEY_INFO:
        if info.get(key) is not None:
            info[key] *= closing
    original = info["currency"]
    info["currency"] = reporting
    return (f"{info['id']}: converted from {original} to {reporting} at {closing:.4f} (closing: balance sheet, "
            f"share price) and {average:.4f} (average: income statement, cash flows)")


def read_input_file(source, name: str | None = None, cache: Path | None = None) -> InputFile:
    """Path or bytes of an input workbook -> engine inputs. Raises InputFileError with every problem found."""
    if isinstance(source, (bytes, bytearray)):
        wb = load_workbook(io.BytesIO(source), data_only=True)
        name = name or "uploaded file"
    else:
        path = Path(source)
        wb = load_workbook(path, data_only=True)
        name = name or path.name
    rd = _Reader(wb, name)
    infos = rd.companies()
    market = rd.market()
    target_row = next((i for i in infos if i.get("role") == S.TARGET), {})
    reporting = (market.get("reporting_currency") or target_row.get("currency") or "USD").upper()
    rd.reporting, rd.fx = reporting, market.get("fx", {})
    conversions = []
    missing = sorted({i["currency"] for i in infos if i.get("currency") and i["currency"] != reporting
                      and i["currency"] not in rd.fx})
    for code in missing:
        rd.errors.append(f"{S.MARKET}: no exchange rate for {code} (companies reporting in {code}, valuation in "
                         f"{reporting}). Add a row 'fx | {code} | closing rate | average rate'.")
    built: dict[str, Company] = {}
    for info in infos:
        if not info.get("id") or info.get("role") not in (S.TARGET, S.PEER):
            continue
        st = rd.statements(info)
        if st is None:
            continue
        if info.get("currency") and info["currency"] != reporting and info["currency"] in rd.fx:
            conversions.append(_convert(info, st, *rd.fx[info["currency"]], reporting))
        company = rd.build(info, st, info["role"] == S.TARGET)
        if company is not None:
            built[info["id"]] = company
    precedents = rd.precedents()
    overrides = rd.assumptions()
    scenarios = rd.scenarios()
    if rd.errors:
        raise InputFileError(rd.errors)

    target_info = next(i for i in infos if i["role"] == S.TARGET)
    target = built[target_info["id"]]
    quotes = {i["id"]: Quote(i["id"], i["price_date"], i["price"], i.get("currency") or "USD",
                             f"{name}: share price of {i['price_date'].isoformat()}") for i in infos}
    try:
        region = normalize_region(market.get("region"))
    except ValueError as exc:
        raise InputFileError([f"{S.MARKET}: {exc}"]) from exc
    industries = load_industries(cache, region)
    industry = None
    if target_info.get("industry"):
        industry = industries.get(target_info["industry"])
        if industry is None:
            close = [n for n in industries if target_info["industry"].lower()[:5] in n.lower()]
            raise InputFileError([f"{S.COMPANIES}: unknown sector '{target_info['industry']}'."
                                  + (f" Did you mean: {', '.join(close[:5])}?" if close else "")
                                  + " Pick one from the list (sheet 'Lists')."])
    rates_source = str(market.get("source") or f"rates entered in {name}")
    beta = target_info.get("beta")
    mk = MarketInputs(
        risk_free=market["risk_free_rate"], risk_free_source=f"Risk-free rate entered in the input file ({rates_source})",
        beta=(beta, 0, 1.0) if beta is not None else None,
        sofr=market.get("base_rate") if market.get("loan_spread") is not None else None,
        loan_spread=market.get("loan_spread") if market.get("base_rate") is not None else None,
        rates_source=rates_source, breakeven_inflation=market.get("inflation"), industry=industry,
        equity_risk_premium=market.get("equity_risk_premium") or EQUITY_RISK_PREMIUM,
        equity_risk_premium_source=("Equity risk premium entered in the input file" if market.get("equity_risk_premium")
                                    else EQUITY_RISK_PREMIUM_SOURCE),
        beta_source="Beta entered in the input file" if beta is not None else "")
    peers = [Comparable(built[i["id"]], quotes[i["id"]]) for i in infos
             if i["role"] == S.PEER and i["id"] in built]
    sources = [f"Accounts: {name} (one sheet per company)",
               f"Share prices: {name}, as of {target_info['price_date'].isoformat()}",
               f"Rates: {rates_source}"]
    if industry is not None:
        sources.append(f"Sector reference: {industry.source}")
    if precedents:
        sources.append(f"Precedent transactions: {len(precedents)} deal(s) entered in {name}")
    if target_info.get("source"):
        sources.append(f"{target.name}: {target_info['source']}")
    sources += [f"Exchange rates: {c}" for c in conversions]
    warnings = list(rd.warnings)
    if industry is not None and industry.fallback_from:
        warnings.append(f"Sector references: the {region} table is not downloaded yet, the US table is used. "
                        f"Run `talanton industries --refresh --region {region}` once online.")
    if beta is None and industry is None:
        warnings.append("No beta and no sector: the beta defaults to 1. Fill one of the two in 'Companies'.")
    if not peers:
        warnings.append("No peer: the comparables method is empty, and the DCF exit multiple is the target's own.")
    inputs = Inputs(target, quotes[target.ticker], mk, peers, None, sources, list(warnings), precedents, overrides, name)
    return InputFile(inputs, scenarios, [(i["id"], i["name"], i["role"]) for i in infos], warnings, name)
