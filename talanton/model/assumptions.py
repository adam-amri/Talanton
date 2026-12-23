"""Model assumptions and the default values proposed for them.

Defaults are mechanical: they start from the last published figure and converge
towards a normal situation. They are a starting point, not a forecast. Each one
appears in blue on the "Assumptions" sheet of the workbook and can be changed in
Excel, in the interactive app, or in a TOML config file passed to Talanton.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date

from ..data.base import Quote
from ..data.damodaran import Industry, relever
from ..restatement.statements import Company
from .settings import Settings

STATUTORY_TAX_RATE = 0.25        # US federal tax (21%) plus state taxes
EQUITY_RISK_PREMIUM = 0.0441     # implied premium of the S&P 500 (Damodaran, 1 Nov. 2026)
EQUITY_RISK_PREMIUM_SOURCE = ("Implied equity risk premium of the S&P 500 published by A. Damodaran "
                              "(NYU Stern), 1 November 2026: 4.41%")
TERMINAL_GROWTH = 0.02
DEFAULT_INFLATION = 0.02         # price growth when no market-implied inflation is available
FIXED_COST_SHARE = 0.30          # share of operating costs that does not move with volume, when it cannot be estimated
RONIC_SPREAD = 0.02              # return on new investment above the WACC, after the plan
INTEREST_CAP = 0.30              # tax-deductible interest, in % of EBITDA (EU ATAD, US section 163(j))
NOL_LIMIT = {"US GAAP": 0.80, "IFRS": 0.50}    # share of a year's profit that past losses can offset (US, France)
BLUME_WEIGHT = 0.67              # adjusted beta = 0.67 x raw beta + 0.33 x 1
WEAK_R2 = 0.15                   # below this R², a regression beta is considered unreliable
FALLBACK_LOAN_MARGIN = 0.04      # leveraged-loan margin over the risk-free rate, when FRED is unavailable
SUBORDINATED_PREMIUM = 0.03      # extra yield of subordinated debt over senior debt (convention)

ANNUAL = ("volume_growth", "price_growth", "variable_cost_pct", "fixed_cost_growth", "da_pct", "capex_pct",
          "nwc_pct", "distributions")


@dataclass
class MarketInputs:
    """Market data the defaults are built from, each with its source."""

    risk_free: float                                  # fraction
    risk_free_source: str
    beta: tuple[float, int, float] | None = None      # regression: (beta, returns, R²)
    sofr: float | None = None
    loan_spread: float | None = None
    rates_source: str = ""
    breakeven_inflation: float | None = None
    industry: Industry | None = None
    equity_risk_premium: float = EQUITY_RISK_PREMIUM
    equity_risk_premium_source: str = EQUITY_RISK_PREMIUM_SOURCE
    beta_source: str = ""                             # set when the beta was entered by hand


def _clamp(x: float, low: float, high: float) -> float:
    return max(low, min(high, x))


def _ramp(start: float, end: float, n: int) -> list[float]:
    """n values going linearly from `start` (year 1) to `end` (year n)."""
    if n == 1:
        return [start]
    return [start + (end - start) * k / (n - 1) for k in range(n)]


@dataclass
class Assumptions:
    n: int
    # --- market and bridge from enterprise value to equity value ---
    valuation_date: date
    price: float
    shares: float
    options: float
    option_strike: float
    rsus: float
    other_dilution: float
    debt: float
    cash: float
    minorities: float
    other_adjustments: float
    # --- operations (one value per projected year) ---
    # Revenue = volume x price: revenue growth = (1 + volume growth) x (1 + price growth) - 1.
    # EBITDA = revenue - variable costs (a % of revenue) - fixed costs (an amount that grows on its own):
    # the margin is a result, and it widens when volume grows faster than fixed costs (operating leverage).
    volume_growth: list[float]
    price_growth: list[float]
    variable_cost_pct: list[float]
    fixed_cost_growth: list[float]
    da_pct: list[float]
    capex_pct: list[float]
    nwc_pct: list[float]
    distributions: list[float]
    fixed_costs: float               # fixed costs of the last fiscal year, in millions
    base_revenue: float              # revenue of the last fiscal year (published, not an assumption)
    op_liabilities_pct: float
    tax_rate: float
    cost_of_debt: float
    cash_yield: float
    # --- cost of capital and terminal value ---
    risk_free_rate: float
    equity_risk_premium: float
    raw_beta: float
    blume_weight: float
    specific_premium: float
    debt_weight: float
    terminal_growth: float
    exit_multiple: float
    mid_year: int
    # --- LBO ---
    acquisition_premium: float
    senior_leverage: float
    senior_rate: float
    senior_amortization: float
    cash_sweep: float
    sub_leverage: float
    sub_rate: float
    sub_pik_rate: float
    min_cash: float
    transaction_fees: float
    financing_fees: float
    exit_multiple_delta: float
    target_irr: float
    target_irr_high: float
    rcf_size: float = 1.0            # revolving credit facility, x LTM EBITDA (drawn only if cash runs short)
    rcf_rate: float = 0.0            # interest on drawn amounts; 0: the senior rate
    rcf_fee: float = 0.0035          # commitment fee on the undrawn part
    fee_amortization_years: int = 6  # financing fees are capitalised and amortised (tax-deductible)
    mip_share: float = 0.10          # management incentive plan: share of the equity gain above the hurdle
    mip_hurdle: float = 0.08         # annual return the fund keeps before management shares in the gain
    # --- terminal reinvestment and tax rules ---
    ronic_spread: float = RONIC_SPREAD   # return on new invested capital after the plan = WACC + this spread
    interest_cap: float = INTEREST_CAP   # LBO: deductible interest, in % of EBITDA (0: no cap)
    nol_limit: float = 0.80              # share of a year's taxable profit that past losses can offset
    # --- steps of the sensitivity tables and cap on multiples ---
    wacc_step: float = 0.005
    growth_step: float = 0.005
    multiple_step: float = 1.0
    premium_step: float = 0.05
    multiple_cap: float = 40.0
    # --- justification shown next to each assumption ---
    notes: dict[str, str] = field(default_factory=dict)

    # derived quantities (same formulas as in the workbook)
    @property
    def revenue_growth(self) -> list[float]:
        return [(1 + v) * (1 + p) - 1 for v, p in zip(self.volume_growth, self.price_growth)]

    def revenue_path(self) -> list[float]:
        out, r = [], self.base_revenue
        for g in self.revenue_growth:
            r *= 1 + g
            out.append(r)
        return out

    def fixed_cost_path(self) -> list[float]:
        out, f = [], self.fixed_costs
        for g in self.fixed_cost_growth:
            f *= 1 + g
            out.append(f)
        return out

    @property
    def ebitda_margin(self) -> list[float]:
        """Resulting margin: 1 - variable costs - fixed costs / revenue."""
        return [1 - v - f / r if r else 0.0
                for v, f, r in zip(self.variable_cost_pct, self.fixed_cost_path(), self.revenue_path())]

    def set_revenue_growth(self, growth: list[float]) -> None:
        """Total growth given (guidance, scenario): the volume absorbs what price growth does not explain."""
        self.volume_growth = [(1 + g) / (1 + p) - 1 for g, p in zip(growth, self.price_growth)]

    def set_ebitda_margin(self, margin: list[float]) -> None:
        """Margin given: the variable cost ratio is set to reach it, fixed costs unchanged."""
        self.variable_cost_pct = [1 - m - f / r if r else 1 - m
                                  for m, f, r in zip(margin, self.fixed_cost_path(), self.revenue_path())]

    @property
    def holding_period(self) -> int:
        """Years the fund holds the company: from the end of year 1 to the end of the plan."""
        return self.n - 1

    @property
    def base_shares(self) -> float:
        """Shares plus dilutive securities that do not depend on the share price."""
        return self.shares + self.rsus + self.other_dilution

    def option_shares(self, price: float) -> float:
        """Treasury stock method: net new shares if options are exercised and the proceeds buy back stock."""
        if price <= 0 or self.options <= 0:
            return 0.0
        return max(0.0, self.options * (1 - self.option_strike / price))

    def diluted_shares_at(self, price: float) -> float:
        return self.base_shares + self.option_shares(price)

    @property
    def diluted_shares(self) -> float:
        return self.diluted_shares_at(self.price)

    @property
    def market_cap(self) -> float:
        return self.price * self.diluted_shares

    @property
    def net_debt(self) -> float:
        return self.debt - self.cash

    @property
    def bridge(self) -> float:
        """Amount deducted from enterprise value to get equity value."""
        return self.net_debt + self.minorities + self.other_adjustments

    @property
    def enterprise_value(self) -> float:
        return self.market_cap + self.bridge

    @property
    def beta(self) -> float:
        return self.blume_weight * self.raw_beta + (1 - self.blume_weight)

    @property
    def cost_of_equity(self) -> float:
        return self.risk_free_rate + self.beta * self.equity_risk_premium + self.specific_premium

    @property
    def terminal_ronic(self) -> float:
        """Return earned on the capital invested after the plan."""
        return self.wacc + self.ronic_spread

    @property
    def wacc(self) -> float:
        return ((1 - self.debt_weight) * self.cost_of_equity
                + self.debt_weight * self.cost_of_debt * (1 - self.tax_rate))


def estimate_fixed_share(revenue: list[float], costs: list[float]) -> tuple[float | None, str]:
    """Share of fixed costs measured on published years: slope of costs against revenue.

    costs = fixed + slope x revenue, hence fixed share = 1 - slope x mean revenue / mean costs.
    Returns (None, reason) when the history cannot tell: too few years, revenue too flat, or a poor fit.
    """
    n = len(revenue)
    if n < 4 or min(revenue) <= 0 or min(costs) <= 0:
        return None, "fewer than four usable fiscal years"
    if max(revenue) / min(revenue) - 1 < 0.10:
        return None, "revenue moved by less than 10% over the published years"
    mr, mc = sum(revenue) / n, sum(costs) / n
    sxx = sum((r - mr) ** 2 for r in revenue)
    sxy = sum((r - mr) * (c - mc) for r, c in zip(revenue, costs))
    syy = sum((c - mc) ** 2 for c in costs)
    r2 = sxy ** 2 / (sxx * syy) if syy > 0 else 0.0
    if r2 < 0.80:
        return None, f"costs do not follow revenue closely enough (R² {r2:.2f})"
    share = 1 - sxy / sxx * mr / mc
    return _clamp(share, 0.05, 0.60), f"regression of costs on revenue over {n} fiscal years, R² {r2:.2f}"


def _choose_beta(market: MarketInputs, settings: Settings, debt_to_equity: float, notes: dict[str, str],
                 tax: float = STATUTORY_TAX_RATE) -> tuple[float, float]:
    """Returns (raw beta, Blume weight) and writes the justification."""
    regression = market.beta
    industry = market.industry
    sector = None
    if industry is not None and industry.unlevered_beta_cash_corrected:
        sector = relever(industry.unlevered_beta_cash_corrected, debt_to_equity, tax)
    method = settings.beta_method
    if method == "auto":
        weak = regression is None or regression[2] < WEAK_R2
        method = "sector" if (weak and sector is not None) else "regression"

    if regression is not None:
        b, n_obs, r2 = regression
        regression_text = (f"{market.beta_source}: beta {b:.2f}." if market.beta_source else
                           f"Regression of {n_obs} monthly returns on the S&P 500: beta {b:.2f}, R² {r2:.2f}.")
    else:
        regression_text = "No price history: no regression beta."

    if method == "sector" and sector is not None:
        notes["raw_beta"] = (
            f"Sector beta: unlevered beta {industry.unlevered_beta_cash_corrected:.2f} ({industry.source}), "
            f"re-levered at this company's debt/equity of {debt_to_equity:.0%} and a {tax:.0%} tax rate. "
            f"Preferred to the regression, judged unreliable. {regression_text}")
        notes["blume_weight"] = "1: a sector beta is already an average, no Blume adjustment."
        return sector, 1.0
    notes["blume_weight"] = ("Blume adjustment: adjusted beta = weight x raw beta + (1 - weight) x 1. "
                             "Set to 1 to keep the raw beta.")
    if regression is not None:
        extra = ""
        if regression[2] < WEAK_R2:
            extra = " A low R² signals an unreliable beta: consider a sector beta (beta_method = \"sector\")."
        if sector is not None:
            extra += f" For reference, the re-levered sector beta is {sector:.2f}."
        notes["raw_beta"] = regression_text + extra
        return regression[0], BLUME_WEIGHT
    notes["raw_beta"] = "Price history unavailable and no sector reference: beta of 1 by default, to be entered."
    return 1.0, BLUME_WEIGHT


def default_assumptions(company: Company, quote: Quote, market: MarketInputs,
                        peer_multiple: float | None, settings: Settings | None = None) -> Assumptions:
    settings = settings or Settings()
    n = settings.years
    h, last, ltm = company.hist, company.last, company.ltm
    notes: dict[str, str] = {}
    as_of = company.balance_date.isoformat()

    # Revenue = volume x price. Prices follow expected inflation; volume carries the rest of the
    # growth: the LTM pace in year 1, then a convergence so that revenue grows at the long-term rate.
    inflation = market.breakeven_inflation
    inflation_text = (f"market-implied 10-year inflation ({inflation:.2%})" if inflation is not None
                      else f"long-term inflation of {DEFAULT_INFLATION:.0%}")
    inflation = _clamp(inflation if inflation is not None else DEFAULT_INFLATION, 0.0, 0.05)
    g1 = _clamp(ltm["revenue"] / last["revenue"] - 1, -0.05, 0.10)
    growth = _ramp(g1, TERMINAL_GROWTH, n)
    price_growth = [inflation] * n
    volume_growth = [(1 + g) / (1 + inflation) - 1 for g in growth]
    notes["price_growth"] = (f"Prices and mix follow {inflation_text}: the company passes its cost "
                             "inflation on to customers. Raise it for pricing power, lower it for price pressure.")
    notes["volume_growth"] = (f"Year 1: LTM revenue pace ({g1:+.1%}) net of price; then a linear convergence "
                              f"so that revenue grows at {TERMINAL_GROWTH:.1%} in the last year.")

    # Costs: a fixed block and a block proportional to revenue. The margin is a result.
    margins = [e / r for e, r in zip(h["ebitda_adjusted"][-3:], h["revenue"][-3:])]
    normal_margin = sum(margins) / len(margins)
    # Calibrated on the last twelve months, so that year 1 (the current fiscal year) reproduces LTM EBITDA.
    costs = ltm["revenue"] - ltm["ebitda_adjusted"]
    measured, how = estimate_fixed_share(h["revenue"], [r - e for r, e in zip(h["revenue"], h["ebitda_adjusted"])])
    fixed_share = FIXED_COST_SHARE if measured is None else measured
    fixed_costs = fixed_share * costs / (1 + inflation)
    variable = (1 - fixed_share) * costs / ltm["revenue"]
    basis = (f"Convention, not a measurement: {how}." if measured is None else
             f"Measured: {how}. Inflation blurs this measure: compare it with the cost notes of the accounts.")
    notes["fixed_costs"] = (f"{fixed_share:.0%} of LTM operating costs (revenue - adjusted EBITDA = "
                            f"{costs:,.1f}), taken back one year: head office, rents, R&D... {basis} This share sets "
                            "the operating leverage.")
    notes["variable_cost_pct"] = (f"The other {1 - fixed_share:.0%} of LTM operating costs, which move with "
                                  "revenue (materials, logistics, commissions). Year 1 then reproduces LTM EBITDA; "
                                  "afterwards the margin moves through operating leverage. Average margin of the last "
                                  f"{len(margins)} fiscal years for reference: {normal_margin:.1%}.")
    notes["fixed_cost_growth"] = "Fixed costs grow with inflation (wages, rents)."

    da_pct = last["da"] / last["revenue"]
    notes["da_pct"] = "Ratio of the last fiscal year, held constant."
    capex = [c / r for c, r in zip(h["capex"][-3:], h["revenue"][-3:]) if c is not None]
    capex_pct = sum(capex) / len(capex) if capex else da_pct
    notes["capex_pct"] = f"Average of the last {len(capex)} fiscal years, held constant."
    nwc_pct = last["nwc"] / last["revenue"]
    notes["nwc_pct"] = "Ratio of the last fiscal year, held constant."
    distributions = [company.distributions_ytd] + [0.0] * (n - 1)
    notes["distributions"] = ("Year 1: buybacks and dividends already paid since the year end "
                              f"(to {as_of}). Afterwards: none, cash accumulates.")

    avg_debt = (h["debt"][-1] + h["debt"][-2]) / 2 if len(h["debt"]) > 1 else h["debt"][-1]
    cost_of_debt = (_clamp(last["interest_expense"] / avg_debt, 0.02, 0.12)
                    if last["interest_expense"] and avg_debt else 0.06)
    notes["cost_of_debt"] = "Interest expense of the last fiscal year over average debt."
    avg_cash = (h["cash"][-1] + h["cash"][-2]) / 2 if len(h["cash"]) > 1 else h["cash"][-1]
    cash_yield = _clamp((last["interest_income"] or 0.0) / avg_cash, 0.0, 0.05) if avg_cash else 0.0
    notes["cash_yield"] = "Interest income of the last fiscal year over average cash."
    tax_rate = company.tax_rate if company.tax_rate is not None else STATUTORY_TAX_RATE
    notes["tax_rate"] = ("Statutory rate entered in the input file." if company.tax_rate is not None
                         else "Statutory rate: US federal tax of 21% plus state taxes.")

    market_cap = quote.price * company.shares
    debt_to_equity = company.balance["debt"] / market_cap if market_cap else 0.0
    raw_beta, blume_weight = _choose_beta(market, settings, debt_to_equity, notes, tax_rate)
    notes["risk_free_rate"] = market.risk_free_source + "."
    notes["equity_risk_premium"] = market.equity_risk_premium_source + "."

    debt_weight = company.balance["debt"] / (company.balance["debt"] + market_cap)
    notes["debt_weight"] = "Current structure: financial debt / (debt + market capitalisation)."
    notes["terminal_growth"] = "Close to long-term inflation; must stay below the WACC."
    if market.breakeven_inflation is not None:
        notes["terminal_growth"] += (f" Market-implied 10-year inflation: {market.breakeven_inflation:.2%} "
                                     "(FRED, T10YIE).")

    notes["ronic_spread"] = ("Perpetual growth has to be paid for: each year the company reinvests g / RONIC of its "
                             "operating profit, with RONIC = WACC + this spread. 0: growth after the plan creates no "
                             "value (most prudent). 2 points: a modest lasting advantage. Above 5: a rare franchise.")
    notes["interest_cap"] = ("Interest deductible for tax, in % of EBITDA: 30% in the EU (ATAD) and in the US (section "
                             "163(j)). The excess is carried forward. 0: no cap.")
    notes["nol_limit"] = ("Share of a year's taxable profit that past losses can offset: 80% in the US, 50% in France "
                          "above EUR 1m. Unused losses are carried forward.")

    other_adjustments = company.other_bridge
    notes["other_adjustments"] = "Unfunded pensions, lease liabilities, equity investments... (0 by default)."
    if company.other_bridge:
        notes["other_adjustments"] = (f"{company.other_bridge:,.1f} from the input file: pension deficit minus "
                                      "equity investments (associates).")
    if company.lease_liabilities:
        if company.accounting == "IFRS":
            other_adjustments += company.lease_liabilities
            notes["other_adjustments"] = (f"Lease liabilities ({company.lease_liabilities:,.1f}) counted as debt: under "
                                          "IFRS 16 rents are out of EBITDA, so their debt belongs in the bridge."
                                          + (f" Plus {company.other_bridge:,.1f} of pension deficit minus equity "
                                             "investments." if company.other_bridge else ""))
        elif settings.include_leases:
            other_adjustments += company.lease_liabilities
            notes["other_adjustments"] = (f"Operating lease liabilities at the last year end "
                                          f"({company.lease_liabilities:,.1f}), included at your request. "
                                          "Note: under US GAAP the lease cost stays inside EBITDA.")
        else:
            notes["other_adjustments"] += (f" Operating lease liabilities are {company.lease_liabilities:,.1f} "
                                           "and are left out: under US GAAP their cost stays inside EBITDA.")

    ev = (market_cap + company.balance["debt"] - company.balance["cash"] + company.balance["minorities"]
          + other_adjustments)
    if peer_multiple is None:
        peer_multiple = ev / ltm["ebitda_adjusted"]
        notes["exit_multiple"] = "Current EV/EBITDA of the company (no usable comparable)."
    else:
        notes["exit_multiple"] = "Median EV/EBITDA of the comparables (Comps sheet)."
    if market.industry is not None and market.industry.ev_ebitda:
        notes["exit_multiple"] += f" Sector reference: {market.industry.ev_ebitda:.1f}x ({market.industry.source})."

    if market.sofr is not None and market.loan_spread is not None:
        senior_rate = round(market.sofr + market.loan_spread, 4)
        notes["senior_rate"] = (f"SOFR ({market.sofr:.2%}) + single-B high-yield spread ({market.loan_spread:.2%}), "
                                f"a market proxy for a leveraged-loan margin. {market.rates_source}.")
    else:
        senior_rate = round(market.risk_free + FALLBACK_LOAN_MARGIN, 4)
        notes["senior_rate"] = (f"Risk-free rate + {FALLBACK_LOAN_MARGIN:.0%}: order of magnitude of a leveraged loan "
                                "(FRED rates unavailable).")
    notes["sub_leverage"] = ("Second tranche (subordinated or mezzanine debt), in multiples of LTM EBITDA. "
                             "0: single-tranche financing.")
    notes["sub_rate"] = (f"Cash interest of the subordinated tranche: senior rate + {SUBORDINATED_PREMIUM:.0%} "
                         "(convention, to be adjusted).")
    notes["sub_pik_rate"] = "Interest capitalised into the subordinated principal instead of paid in cash (PIK)."
    notes["acquisition_premium"] = "Premium paid over the share price to take the company private (usual: 20% to 40%)."
    notes["senior_leverage"] = "Senior acquisition debt, in multiples of LTM adjusted EBITDA."
    notes["senior_amortization"] = "Mandatory annual repayment, in % of the initial senior debt."
    notes["cash_sweep"] = "Share of excess cash used to repay senior debt early."
    min_cash = float(round(0.02 * ltm["revenue"]))
    notes["min_cash"] = "Cash left in the company at closing (about 2% of revenue)."
    notes["transaction_fees"] = "Advisers, legal, due diligence: in % of enterprise value. Paid at closing, expensed."
    notes["financing_fees"] = ("Arrangement fees: in % of the new debt. Capitalised and amortised over the "
                               "years below: a non-cash, tax-deductible charge.")
    notes["fee_amortization_years"] = "Usual tenor of a senior term loan (Term Loan B): 6 to 7 years."
    notes["rcf_size"] = ("Revolving credit facility, in multiples of LTM EBITDA. Drawn only when cash would fall "
                         "below the minimum, repaid first when cash comes back.")
    notes["rcf_rate"] = "Interest on drawn amounts. 0: same rate as the senior debt."
    notes["rcf_fee"] = "Commitment fee on the undrawn part (usually 30% to 40% of the margin)."
    notes["mip_share"] = ("Management incentive plan (sweet equity): share of the equity gain, above the hurdle, "
                          "that goes to managers. The fund's IRR is computed after it.")
    notes["mip_hurdle"] = "Return the fund keeps before managers share in the gain (preferred return)."
    notes["exit_multiple_delta"] = ("Exit multiple = entry multiple + this delta. Zero is the usual convention, but it "
                                    "assumes that the next buyer pays the same premium: the LBO sheet also shows the "
                                    "IRR without it.")
    notes["target_irr"] = "IRR targeted by a fund: used to compute the maximum price it can pay."
    notes["valuation_date"] = "Date of the last published balance sheet: later cash flows are in the DCF."
    notes["price"] = quote.source + "."
    notes["shares"] = company.shares_source[:1].upper() + company.shares_source[1:] + "."
    notes["options"] = company.dilution_source or "Stock options outstanding (treasury stock method)."
    notes["option_strike"] = ("Options add shares only when the share price exceeds the strike: "
                              "options x (1 - strike / price).")
    notes["rsus"] = "Unvested restricted stock units: counted in full."
    notes["other_dilution"] = "Convertible bonds, warrants... to be estimated."
    notes["debt"] = f"Financial debt at {as_of} (excluding lease liabilities)."
    notes["cash"] = f"Cash and short-term investments at {as_of}."
    notes["minorities"] = "Non-controlling interests on the last balance sheet."
    notes["op_liabilities_pct"] = "Ratio of the last fiscal year: used to lay out the balance sheet, no effect on cash flows."
    notes["mid_year"] = "1: cash flows fall in the middle of the year. 0: at year end."

    return Assumptions(
        n=n, valuation_date=company.balance_date, price=quote.price, shares=company.shares,
        options=company.options, option_strike=company.option_strike, rsus=company.rsus, other_dilution=0.0,
        debt=company.balance["debt"], cash=company.balance["cash"],
        minorities=company.balance["minorities"], other_adjustments=other_adjustments,
        volume_growth=volume_growth, price_growth=price_growth, variable_cost_pct=[variable] * n,
        fixed_cost_growth=[inflation] * n, fixed_costs=fixed_costs, base_revenue=last["revenue"], da_pct=[da_pct] * n, capex_pct=[capex_pct] * n,
        nwc_pct=[nwc_pct] * n, distributions=distributions,
        op_liabilities_pct=last["operating_current_liabilities"] / last["revenue"],
        tax_rate=tax_rate, cost_of_debt=cost_of_debt, cash_yield=cash_yield,
        risk_free_rate=market.risk_free, equity_risk_premium=market.equity_risk_premium, raw_beta=raw_beta,
        blume_weight=blume_weight, specific_premium=0.0, debt_weight=debt_weight,
        terminal_growth=TERMINAL_GROWTH, exit_multiple=peer_multiple, mid_year=1,
        acquisition_premium=0.30, senior_leverage=5.0, senior_rate=senior_rate, senior_amortization=0.01,
        cash_sweep=1.0, sub_leverage=0.0, sub_rate=round(senior_rate + SUBORDINATED_PREMIUM, 4),
        sub_pik_rate=0.0, min_cash=min_cash, transaction_fees=0.02, financing_fees=0.025,
        exit_multiple_delta=0.0, target_irr=0.20, target_irr_high=0.25,
        nol_limit=NOL_LIMIT.get(company.accounting, 0.80), notes=notes,
    )
