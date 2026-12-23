"""What an input workbook contains: sheets, lines and columns, shared by the template and the reader.

An input workbook lets you value a company that is not in the SEC data (a
European or private company, a case study, a fictional company) by typing its
accounts in Excel and dropping the file into Talanton.
"""

from __future__ import annotations

from dataclasses import dataclass

README, COMPANIES, MARKET, PRECEDENTS, ASSUMPTIONS, SCENARIOS, LISTS = (
    "Read me", "Companies", "Market", "Precedents", "Assumptions", "Scenarios", "Lists")

TARGET, PEER = "Target", "Peer"
CURRENCIES = ("USD", "EUR", "GBP", "CHF", "JPY", "CAD", "AUD")
STANDARDS = ("IFRS", "US GAAP")
HEADER_ROW = 4                 # header row of every table
FIRST_ROW = 5                  # first data row


@dataclass(frozen=True)
class Column:
    key: str
    label: str
    required: bool = False
    kind: str = "number"           # number | text | date | percent | choice
    hint: str = ""


COMPANY_COLUMNS = (
    Column("id", "ID (ticker or short code)", True, "text",
           "Also the name of the company's own sheet. Letters, digits, dots and dashes."),
    Column("name", "Company name", True, "text"),
    Column("role", "Role", True, "choice", "Target (exactly one) or Peer."),
    Column("currency", "Currency", True, "choice",
           "Currency of this company's accounts and share price. If it differs from the reporting currency, "
           "give the exchange rate in the 'Market' sheet: Talanton converts the figures."),
    Column("accounting", "Accounting standard", False, "choice",
           "IFRS or US GAAP. Blank: US GAAP for USD, IFRS otherwise. Under IFRS 16, rents are out of EBITDA, "
           "so lease liabilities are counted as debt."),
    Column("price", "Share price", True, "number", "In currency units, not millions."),
    Column("price_date", "Price date", True, "date"),
    Column("shares", "Shares outstanding (millions)", True),
    Column("options", "Stock options (millions)", False, "number", "Treasury stock method."),
    Column("option_strike", "Average strike of the options", False),
    Column("rsus", "Unvested RSUs / free shares (millions)", False),
    Column("leases", "Lease liabilities", False, "number", "Added to net debt only if you choose so in the app."),
    Column("pensions", "Pension deficit", False, "number", "Deducted from enterprise value, like debt."),
    Column("associates", "Equity investments (associates)", False, "number", "Added back to equity value."),
    Column("tax_rate", "Statutory tax rate", False, "percent", "France 25.8%, Germany ~30%, US ~25%..."),
    Column("beta", "Beta (optional)", False, "number", "Leave blank: Talanton uses the sector beta."),
    Column("industry", "Sector (Damodaran)", False, "choice", "Gives the sector beta and multiple."),
    Column("source", "Source and remarks", False, "text", "Annual report, page, date..."),
)


@dataclass(frozen=True)
class Line:
    key: str
    label: str
    section: str
    target: bool = False           # required for the target, every fiscal year
    peer: bool = False             # required for a peer, last period
    hint: str = ""


LINES = (
    Line("period_end", "Period end date", "Periods", True, True, "One date per column. LTM: end of the last quarter."),
    Line("revenue", "Revenue", "Income statement", True, True),
    Line("gross_profit", "Gross profit", "Income statement"),
    Line("ebit", "Operating income (EBIT)", "Income statement", True, True, "Reported, before interest and tax."),
    Line("da", "Depreciation and amortisation", "Income statement", True, True, "Positive figure."),
    Line("impairments", "Asset impairments (added back)", "Income statement", hint="Positive figure. Blank: 0."),
    Line("ebitda_adj", "Other EBITDA adjustments", "Income statement",
         hint="Positive: added to EBITDA (one-off costs). Say why in the source column."),
    Line("interest_expense", "Interest expense", "Income statement", True, hint="Positive figure."),
    Line("interest_income", "Interest income", "Income statement"),
    Line("pretax_income", "Pre-tax income", "Income statement", hint="Blank: EBIT - interest expense + income."),
    Line("income_tax", "Income tax expense", "Income statement", hint="Positive figure."),
    Line("net_income", "Net income, group share", "Income statement", True, True),
    Line("net_income_adj", "Adjustments to net income (after tax)", "Income statement"),
    Line("sbc", "Stock-based compensation", "Income statement"),
    Line("cfo", "Cash flow from operations", "Cash flows"),
    Line("capex", "Capital expenditure", "Cash flows", True, hint="Positive figure."),
    Line("buybacks", "Share buybacks", "Cash flows", hint="Positive figure."),
    Line("dividends", "Dividends paid", "Cash flows", hint="Positive figure."),
    Line("cash", "Cash and short-term investments", "Balance sheet", True, True),
    Line("current_assets", "Total current assets (cash included)", "Balance sheet", True),
    Line("net_fixed_assets", "Net PP&E and intangibles (goodwill excluded)", "Balance sheet"),
    Line("goodwill", "Goodwill", "Balance sheet"),
    Line("total_assets", "Total assets", "Balance sheet", True),
    Line("operating_current_liabilities", "Current liabilities, financial debt excluded", "Balance sheet", True),
    Line("debt", "Financial debt (short and long term, leases excluded)", "Balance sheet", True, True),
    Line("minorities", "Non-controlling interests", "Balance sheet"),
    Line("equity", "Total equity (non-controlling interests included)", "Balance sheet", True),
    Line("total_liabilities_equity", "Total liabilities and equity", "Balance sheet",
         hint="Blank: equal to total assets."),
)
LINE_KEYS = tuple(line.key for line in LINES)
BALANCE_KEYS = ("cash", "current_assets", "net_fixed_assets", "goodwill", "total_assets",
                "operating_current_liabilities", "debt", "minorities", "equity", "total_liabilities_equity")
LTM = "LTM"

MARKET_FIELDS = (
    ("risk_free_rate", "Risk-free rate (10-year government bond)", True, "US Treasury, Bund, OAT..."),
    ("equity_risk_premium", "Equity risk premium", False, "Blank: 4.41% (Damodaran, implied S&P 500)."),
    ("base_rate", "Short-term base rate (SOFR, €STR, SONIA)", False, "With the spread below: LBO senior rate."),
    ("loan_spread", "Leveraged-loan credit spread", False, "Single-B spread is a usual proxy."),
    ("inflation", "Long-term inflation expectation", False, "Shown next to the perpetual growth rate."),
    ("source", "Source of these rates", False, "Name and date of the source."),
    ("reporting_currency", "Reporting currency of the valuation", False,
     "Blank: the target's currency. Every other currency needs a rate in the table below."),
    ("region", "Region of the sector references (Damodaran)", False,
     "US, Europe, Japan, Emerging, Global, China, India. Blank: US."),
)
TEXT_MARKET_KEYS = ("source", "reporting_currency", "region")
FX_KEY = "fx"                      # rows of the exchange-rate table: fx | currency | closing | average
FX_HELP = ("1 unit of the currency = x units of the reporting currency. Closing rate (balance sheets, share prices, "
           "deal values) at the price date; average rate (income statement, cash flows) over the period.")

PRECEDENT_COLUMNS = (
    Column("date", "Announcement date", False, "date"),
    Column("target", "Target", True, "text"),
    Column("acquirer", "Acquirer", False, "text"),
    Column("ev", "Enterprise value", True, "number", "At the offer price, in millions."),
    Column("revenue", "Target LTM revenue", False),
    Column("ebitda", "Target LTM EBITDA", False),
    Column("currency", "Currency", False, "choice", "Blank: the reporting currency. Otherwise converted at the "
                                                    "closing rate of the 'Market' sheet."),
    Column("source", "Source", False, "text", "Press release, merger document..."),
)

# Assumptions that can be set in the file; annual ones take one value per year.
# Drivers first: a revenue growth or a margin given further down is translated into drivers.
ANNUAL_KEYS = ("volume_growth", "price_growth", "variable_cost_pct", "fixed_cost_growth", "revenue_growth",
               "ebitda_margin", "da_pct", "capex_pct", "nwc_pct", "distributions")
SCALAR_KEYS = ("fixed_costs", "terminal_growth", "ronic_spread", "interest_cap", "nol_limit", "exit_multiple", "specific_premium", "cost_of_debt",
               "acquisition_premium", "senior_leverage", "senior_rate", "cash_sweep", "sub_leverage", "sub_rate",
               "sub_pik_rate", "rcf_size", "rcf_fee", "transaction_fees", "financing_fees", "fee_amortization_years",
               "exit_multiple_delta", "target_irr", "mip_share", "mip_hurdle", "min_cash")
ASSUMPTION_HELP = {
    "volume_growth": "Volume growth, per year (units, customers, stores...)",
    "price_growth": "Price and mix growth, per year",
    "variable_cost_pct": "Variable costs in % of revenue (materials, logistics...)",
    "fixed_cost_growth": "Growth of fixed costs, per year",
    "revenue_growth": "OR total revenue growth (guidance): the volume absorbs it",
    "ebitda_margin": "OR EBITDA margin (guidance): the variable costs absorb it",
    "fixed_costs": "Fixed costs of the base year, in millions (blank: measured on the published years, or 30% of LTM costs)",
    "rcf_size": "LBO: revolving credit facility, x LTM EBITDA",
    "rcf_fee": "LBO: commitment fee on the undrawn revolver",
    "fee_amortization_years": "LBO: financing fees amortised over (years)",
    "mip_share": "LBO: management plan, share of the gain above the hurdle",
    "mip_hurdle": "LBO: hurdle return before managers share",
    "da_pct": "D&A in % of revenue",
    "capex_pct": "Capex in % of revenue",
    "nwc_pct": "Net working capital in % of revenue",
    "distributions": "Dividends and buybacks, in millions",
    "terminal_growth": "Perpetual growth of the DCF",
    "ronic_spread": "Return on investment after the plan, above the WACC (0: growth creates no value)",
    "interest_cap": "LBO: tax-deductible interest, % of EBITDA (0: no cap)",
    "nol_limit": "Share of a year's profit that past tax losses can offset",
    "exit_multiple": "Exit multiple EV/EBITDA of the DCF",
    "specific_premium": "Company-specific risk premium (small size, illiquidity...)",
    "cost_of_debt": "Pre-tax cost of debt",
    "acquisition_premium": "LBO: premium over the share price",
    "senior_leverage": "LBO: senior debt, x LTM EBITDA",
    "senior_rate": "LBO: senior interest rate",
    "cash_sweep": "LBO: share of excess cash repaying debt",
    "sub_leverage": "LBO: subordinated debt, x LTM EBITDA",
    "sub_rate": "LBO: subordinated cash interest",
    "sub_pik_rate": "LBO: subordinated PIK interest",
    "transaction_fees": "LBO: transaction fees, % of EV",
    "financing_fees": "LBO: financing fees, % of new debt",
    "exit_multiple_delta": "LBO: exit multiple minus entry multiple",
    "target_irr": "LBO: IRR targeted by the fund",
    "min_cash": "LBO: minimum cash left in the company, in millions",
}
MAX_YEARS = 10
