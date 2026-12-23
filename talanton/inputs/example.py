"""The worked example: five fictional European outdoor-equipment companies.

Every figure is invented and the statements are built to be internally
consistent (balance sheets balance, cash follows the cash flows). The base
case is meant to be credible, not flattering: growth slows from 9% to 3%,
prices follow inflation, fixed costs keep rising with reinvestment in the
brand, and the cost of capital uses a European equity risk premium. One peer
reports in pounds sterling, to show the currency conversion. It exists to show
what an input file looks like and to test the reader.
"""

from __future__ import annotations

from datetime import date

FY_ENDS = [date(y, 12, 31) for y in range(2021, 2026)]
LTM_END = date(2026, 9, 30)
TAX = 0.258                      # French statutory rate (25% + social contribution)
GBP_CLOSING, GBP_AVERAGE = 1.16, 1.17    # illustrative EUR per GBP


def _company(rev0: float, growth: list[float], ltm_growth: float, margin: list[float], ltm_margin: float,
             debt: list[float], cash0: float, goodwill: float, shares: float, rate: float = 0.052,
             da_pct: float = 0.042, capex_pct: float = 0.046, gross: float = 0.47, payout: float = 0.30,
             buyback: float = 0.0, minorities: float = 0.0, years: int = 5) -> dict:
    """Generates consistent statements: years of history plus an LTM column."""
    revenue = [rev0]
    for g in growth[1:]:
        revenue.append(revenue[-1] * (1 + g))
    revenue = revenue[-years:]
    margin = margin[-years:]
    debt = debt[-years:]
    out: dict[str, list] = {k: [] for k in (
        "revenue", "gross_profit", "ebit", "da", "impairments", "ebitda_adj", "interest_expense", "interest_income",
        "pretax_income", "income_tax", "net_income", "net_income_adj", "sbc", "cfo", "capex", "buybacks", "dividends",
        "cash", "current_assets", "net_fixed_assets", "goodwill", "total_assets", "operating_current_liabilities",
        "debt", "minorities", "equity", "total_liabilities_equity")}
    cash = cash0
    prev_nwc = None
    periods = list(zip(revenue, margin, debt)) + [(revenue[-1] * (1 + ltm_growth), ltm_margin, debt[-1] * 0.97)]
    for i, (rev, m, d) in enumerate(periods):
        ebitda = rev * m
        da = rev * da_pct
        ebit = ebitda - da
        interest = d * rate
        income = cash * 0.02
        pretax = ebit - interest + income
        tax = pretax * TAX
        ni = pretax - tax
        sbc = rev * 0.008
        op_ca, op_cl = rev * 0.23, rev * 0.14
        nwc = op_ca - op_cl
        change_nwc = 0.0 if prev_nwc is None else nwc - prev_nwc
        prev_nwc = nwc
        cfo = ni + da + sbc - change_nwc
        capex = rev * capex_pct
        dividends = max(0.0, ni * payout)
        repaid = periods[i - 1][2] - d if i > 0 else 0.0
        if i > 0:
            cash = max(30.0, cash + cfo - capex - dividends - buyback - repaid)
        fixed = rev * 0.31
        other_assets = rev * 0.05
        other_liabilities = rev * 0.06
        ta = cash + op_ca + fixed + goodwill + other_assets
        equity = ta - op_cl - d - other_liabilities
        row = {"revenue": rev, "gross_profit": rev * gross, "ebit": ebit, "da": da, "impairments": 0.0,
               "ebitda_adj": 0.0, "interest_expense": interest, "interest_income": income, "pretax_income": pretax,
               "income_tax": tax, "net_income": ni, "net_income_adj": 0.0, "sbc": sbc, "cfo": cfo, "capex": capex,
               "buybacks": buyback, "dividends": dividends, "cash": cash, "current_assets": cash + op_ca,
               "net_fixed_assets": fixed, "goodwill": goodwill, "total_assets": ta,
               "operating_current_liabilities": op_cl, "debt": d, "minorities": minorities, "equity": equity,
               "total_liabilities_equity": ta}
        for k in out:
            out[k].append(row[k])
    return out


def _price(st: dict, multiple: float, shares: float) -> float:
    ebitda = st["ebit"][-1] + st["da"][-1]
    net_debt = st["debt"][-1] - st["cash"][-1] + st["minorities"][-1]
    return round((multiple * ebitda - net_debt) / shares, 2)


def _build() -> dict:
    target = _company(1450, [0, 0.105, 0.112, 0.118, 0.124], 0.095, [0.172, 0.181, 0.192, 0.201, 0.208], 0.214,
                      [980, 940, 900, 860, 820], 210, 420, 118.0, buyback=25.0, minorities=18.0)
    def charge(i: int, line: str, amount: float) -> None:
        target[line][i] = amount
        target["ebit"][i] -= amount
        target["pretax_income"][i] -= amount
        target["income_tax"][i] = target["pretax_income"][i] * TAX
        target["net_income"][i] = target["pretax_income"][i] - target["income_tax"][i]

    charge(2, "impairments", 14.0)                     # a store closure in 2023, added back
    charge(-1, "ebitda_adj", 9.0)                      # one-off ERP migration costs in the LTM period
    peers = {
        "BOR": (_company(8400, [0, 0.07, 0.08, 0.075, 0.08], 0.07, [0.155, 0.16, 0.162, 0.165, 0.168], 0.17,
                         [5200, 5000, 4800, 4600, 4400], 1040, 2800, 840.0, years=2), 10.5),
        "CED": (_company(640, [0, 0.12, 0.14, 0.15, 0.16], 0.15, [0.19, 0.2, 0.21, 0.215, 0.22], 0.225,
                         [210, 200, 190, 180, 170], 95, 80, 46.0, years=2), 13.0),
        "DUN": (_company(980, [0, 0.05, 0.06, 0.055, 0.06], 0.05, [0.14, 0.142, 0.145, 0.146, 0.148], 0.15,
                         [520, 510, 500, 490, 480], 120, 260, 88.0, years=2), 9.0),
        "EST": (_company(1320, [0, 0.09, 0.1, 0.1, 0.11], 0.1, [0.17, 0.176, 0.18, 0.186, 0.19], 0.195,
                         [640, 620, 600, 580, 560], 180, 350, 102.0, years=2), 11.5),
    }
    names = {"AUR": "Aurore Plein Air SA", "BOR": "Borée Équipement SA", "CED": "Cèdre Montagne SE",
             "DUN": "Dune Sports plc", "EST": "Estran Outdoor SAS"}
    remarks = {"AUR": "Fictional target, invented figures. Pure play in technical outdoor apparel. Beta: illustrative, "
                      "close to the average of European consumer-discretionary peers.",
               "BOR": "Fictional peer: the large, slower consolidator of the sector, and the natural acquirer of the target.",
               "CED": "Fictional peer: small, fast-growing, premium brand.",
               "DUN": "Fictional UK peer, reports in pounds: mass-market, low margin.",
               "EST": "Fictional peer: closest to the target."}
    companies = [{
        "id": "AUR", "name": names["AUR"], "role": "Target", "currency": "EUR", "accounting": "IFRS", "price": _price(target, 11.2, 118.0),
        "price_date": LTM_END, "shares": 118.0, "options": 3.2, "option_strike": 31.5, "rsus": 1.1, "leases": 145.0,
        "pensions": 38.0, "associates": 62.0, "tax_rate": TAX, "beta": 1.05, "industry": "Recreation",
        "source": remarks["AUR"]}]
    statements = {"AUR": {"periods": [(f"FY{d.year}", d) for d in FY_ENDS] + [("LTM", LTM_END)], "values": target}}
    flows = {"revenue", "gross_profit", "ebit", "da", "impairments", "ebitda_adj", "interest_expense",
             "interest_income", "pretax_income", "income_tax", "net_income", "net_income_adj", "sbc", "cfo", "capex",
             "buybacks", "dividends"}
    dilution = {"BOR": {"options": 18.0, "option_strike": 17.0, "rsus": 5.0},
                "EST": {"options": 2.4, "option_strike": 36.0, "rsus": 0.8}}
    for pid, (st, multiple) in peers.items():
        shares = {"BOR": 840.0, "CED": 46.0, "DUN": 88.0, "EST": 102.0}[pid]
        price, currency, tax = _price(st, multiple, shares), "EUR", TAX
        if pid == "DUN":                                  # typed in pounds, as in its own annual report
            st = {k: [x / (GBP_AVERAGE if k in flows else GBP_CLOSING) for x in v] for k, v in st.items()}
            price, currency, tax = round(price / GBP_CLOSING, 2), "GBP", 0.25
        companies.append({
            "id": pid, "name": names[pid], "role": "Peer", "currency": currency, "accounting": "IFRS", "price": price,
            "price_date": LTM_END, "shares": shares, **dilution.get(pid, {}), "tax_rate": tax, "source": remarks[pid]})
        statements[pid] = {"periods": [(f"FY{d.year}", d) for d in FY_ENDS[-2:]] + [("LTM", LTM_END)], "values": st}
    precedents = [
        {"date": date(2022, 3, 14), "target": "Glacier Gear (fictional)", "acquirer": "Mont Blanc Capital (fictional)",
         "ev": 1180.0, "revenue": 820.0, "ebitda": 118.0, "source": "Invented for the example"},
        {"date": date(2023, 6, 2), "target": "Rivage Nautique (fictional)", "acquirer": "Borée Équipement (fictional)",
         "ev": 610.0, "revenue": 455.0, "ebitda": 52.0, "source": "Invented for the example"},
        {"date": date(2024, 1, 22), "target": "Sentier Bike (fictional)", "acquirer": "Alpine Partners (fictional)",
         "ev": 2450.0, "revenue": 1530.0, "ebitda": 196.0, "source": "Invented for the example"},
        {"date": date(2024, 11, 8), "target": "Fjord Textiles (fictional)", "acquirer": "Nordwind Holding (fictional)",
         "ev": 890.0, "revenue": 610.0, "ebitda": 71.0, "source": "Invented for the example"},
        {"date": date(2025, 9, 30), "target": "Cime Optique (fictional)", "acquirer": "Estran Outdoor (fictional)",
         "ev": 375.0, "revenue": 240.0, "ebitda": 33.0, "source": "Invented for the example"},
        {"date": date(2026, 4, 16), "target": "Hautes Terres (fictional)", "acquirer": "Atlas Equity (fictional)",
         "ev": 3150.0, "revenue": 1880.0, "ebitda": 252.0, "source": "Invented for the example"},
    ]
    return {
        "companies": companies,
        "statements": statements,
        "market": {"risk_free_rate": 0.0275, "equity_risk_premium": 0.055, "base_rate": 0.020, "loan_spread": 0.035,
                   "inflation": 0.020, "source": "Illustrative values for the example, not market data",
                   "reporting_currency": "EUR", "region": "Europe", "fx": {"GBP": (GBP_CLOSING, GBP_AVERAGE)}},
        "precedents": precedents,
        "assumptions": {"volume_growth": [0.065, 0.055, 0.045, 0.035, 0.025, 0.01],
                        "price_growth": [0.025, 0.025, 0.02, 0.02, 0.02, 0.02],
                        "fixed_cost_growth": [0.06, 0.055, 0.05, 0.04, 0.03, 0.025],
                        "acquisition_premium": 0.30},
        "scenarios": [
            ("bear", "volume_growth", "shift", -0.02, "Demand slows to the market's pace"),
            ("bear", "price_growth", "shift", -0.005, "Discounting to defend volumes"),
            ("bear", "exit_multiple_delta", "value", -1.0, "Buyers pay less for a slower business"),
            ("bull", "volume_growth", "shift", 0.02, "International roll-out works"),
            ("bull", "price_growth", "shift", 0.005, "Direct-to-consumer mix keeps rising"),
            ("bull", "exit_multiple_delta", "value", 1.0, "Buyers pay up for a category leader"),
        ],
    }


EXAMPLE = _build()
