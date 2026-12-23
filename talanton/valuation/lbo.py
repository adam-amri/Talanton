"""LBO: buyout of the company by a fund, partly financed with debt.

Structure:
  - the deal closes at the end of the current fiscal year (year 1 of the plan);
  - the fund holds the company until the end of the plan and sells it then;
  - a senior tranche at a fixed rate, repaid by a mandatory amortisation and
    then by excess cash (cash sweep);
  - an optional subordinated tranche (mezzanine), with cash interest and/or
    capitalised interest (PIK), repaid in one go at exit;
  - a revolving credit facility (RCF), drawn only when cash would fall below
    the minimum and repaid first when cash comes back; a commitment fee is
    paid on the undrawn part;
  - interest is computed on the opening balance of the year (no circularity);
  - transaction fees are expensed at closing; financing fees are capitalised
    and amortised over the tenor of the debt (non-cash, tax-deductible);
  - a management incentive plan: managers receive a share of the equity gain
    above a hurdle return; the fund's MOIC and IRR are net of it;
  - tax: interest is deductible up to a share of EBITDA (30% in the EU and the
    US), the excess and any tax loss are carried forward;
  - a second IRR assumes the exit multiple carries no control premium;
  - the equity is bought at the offer price: options are counted with the
    treasury stock method at that price.
"""

from __future__ import annotations

from dataclasses import dataclass

from ..model.assumptions import Assumptions
from ..model.projections import Projection, income_tax
from ..restatement.statements import Company

MIN_YEARS = 6


@dataclass
class Lbo:
    # entry
    offer_price: float
    diluted_shares: float            # at the offer price
    equity_purchase: float
    refinanced_debt: float
    closing_cash: float
    entry_net_debt: float            # refinanced debt - cash + minorities + other adjustments
    entry_ev: float
    entry_multiple: float            # EV / LTM adjusted EBITDA
    # financing
    senior_debt: float
    sub_debt: float
    transaction_fees: float
    financing_fees: float
    total_uses: float
    sponsor_equity: float
    # plan (the fiscal years after closing)
    senior_interest: list[float]
    sub_interest: list[float]        # cash interest of the subordinated tranche
    sub_pik: list[float]             # capitalised interest
    rcf_interest: list[float]        # interest on drawn amounts + commitment fee on the undrawn part
    fee_amortization: list[float]    # financing fees amortised (non-cash)
    tax_interest: list[float]        # interest deducted for tax, after the cap
    interest_carry: list[float]      # interest above the cap, carried forward
    tax: list[float]
    tax_losses: list[float]          # tax losses carried forward
    net_income: list[float]
    fcf: list[float]                 # cash available to repay debt
    amortization: list[float]
    available: list[float]           # cash above the minimum after the mandatory repayment
    rcf_draw: list[float]
    rcf_repay: list[float]
    sweep: list[float]
    senior_end: list[float]
    sub_end: list[float]
    rcf_end: list[float]
    cash_end: list[float]
    # exit
    exit_multiple: float
    exit_ev: float
    exit_equity: float
    mip_threshold: float             # exit equity below which managers get nothing
    mip: float                       # management incentive plan paid at exit
    sponsor_proceeds: float          # exit equity - management incentive plan
    moic_gross: float                # before the management incentive plan
    irr_gross: float
    moic: float                      # the fund's, net of the management incentive plan
    irr: float
    # the same exit without the control premium paid at entry
    undisturbed_multiple: float
    irr_no_premium: float | None
    # where the fund's gain comes from; the five items add up to sponsor_proceeds - sponsor_equity
    gain_ebitda: float               # EBITDA growth, at the entry multiple
    gain_multiple: float             # change in the multiple, on the exit EBITDA
    gain_debt: float                 # net debt repaid
    gain_fees: float                 # fees paid at closing (negative)
    gain_mip: float                  # management incentive plan (negative)
    # maximum price per share for a target IRR
    max_price: dict[float, float]

    @property
    def new_debt(self) -> float:
        return self.senior_debt + self.sub_debt

    rcf_limit: float = 0.0

    @property
    def debt_end(self) -> list[float]:
        return [s + m + r for s, m, r in zip(self.senior_end, self.sub_end, self.rcf_end)]


def rcf_rate(a: Assumptions) -> float:
    return a.rcf_rate or a.senior_rate


def mip_payout(exit_equity: float, cheque: float, years: int, a: Assumptions) -> float:
    """Managers' share of the equity gain above the fund's hurdle return."""
    return a.mip_share * max(0.0, exit_equity - cheque * (1 + a.mip_hurdle) ** years)


def required_multiple(irr: float, years: int, a: Assumptions) -> float:
    """Exit equity / cheque needed for the fund to earn `irr` net of the management incentive plan.

    Net proceeds = E - s x (E - I x H) = E x (1 - s) + s x I x H, set equal to I x R:
    E / I = (R - s x H) / (1 - s), with R = (1 + irr)^years and H = (1 + hurdle)^years.
    Valid while the targeted IRR is above the hurdle, which is the usual case.
    """
    r, h, s = (1 + irr) ** years, (1 + a.mip_hurdle) ** years, a.mip_share
    return (r - s * h) / (1 - s)


def equity_purchase_at(price: float, a: Assumptions) -> float:
    """Cost of all the shares at a given price per share (piecewise linear in the price)."""
    return price * a.diluted_shares_at(price)


def price_for_equity(equity_purchase: float, a: Assumptions) -> float:
    """Inverse of `equity_purchase_at`: price per share that costs this amount in total."""
    base = a.base_shares
    price = equity_purchase / base
    if a.options > 0 and price > a.option_strike:           # options in the money at that price
        price = (equity_purchase + a.options * a.option_strike) / (base + a.options)
    return price


def _debt_schedule(proj: Projection, a: Assumptions, senior0: float, sub0: float, rcf_limit: float,
                   financing_fees: float):
    keys = ("senior_interest", "sub_interest", "sub_pik", "rcf_interest", "fee_amortization", "tax_interest",
            "interest_carry", "tax", "tax_losses", "net_income", "fcf",
            "amortization", "available", "rcf_draw", "rcf_repay", "sweep", "senior_end", "sub_end", "rcf_end",
            "cash_end")
    cols: dict[str, list[float]] = {k: [] for k in keys}
    senior, sub, rcf, cash = senior0, sub0, 0.0, a.min_cash
    carry = losses = 0.0
    years = max(1, a.fee_amortization_years)
    for i in range(1, a.holding_period + 1):       # index in the projection (0 = closing year)
        senior_interest = senior * a.senior_rate
        sub_interest = sub * a.sub_rate
        pik = sub * a.sub_pik_rate
        rcf_interest = rcf * rcf_rate(a) + (rcf_limit - rcf) * a.rcf_fee
        fee_amortization = financing_fees / years if i <= years else 0.0
        charge = senior_interest + sub_interest + pik + rcf_interest + fee_amortization
        pool = charge + carry                                  # this year's interest plus what was not deducted before
        deducted = min(pool, a.interest_cap * max(0.0, proj.ebitda[i])) if a.interest_cap > 0 else pool
        carry = pool - deducted
        tax, losses = income_tax(proj.ebit[i] - deducted, losses, a)
        net_income = proj.ebit[i] - charge - tax
        fcf = net_income + pik + fee_amortization + proj.da[i] - proj.capex[i] - proj.change_nwc[i]
        amortization = min(senior, senior0 * a.senior_amortization)
        available = cash - a.min_cash + fcf - amortization
        draw = min(max(0.0, -available), rcf_limit - rcf)
        repay = min(rcf, max(0.0, available))
        sweep = max(0.0, min(senior - amortization, (available - repay) * a.cash_sweep))
        cash = cash + fcf - amortization + draw - repay - sweep
        senior = senior - amortization - sweep
        sub = sub + pik
        rcf = rcf + draw - repay
        for key, v in zip(keys, (senior_interest, sub_interest, pik, rcf_interest, fee_amortization, deducted, carry,
                                 tax, losses, net_income, fcf,
                                 amortization, available, draw, repay, sweep, senior, sub, rcf, cash)):
            cols[key].append(v)
    return cols


def compute_lbo(company: Company, proj: Projection, a: Assumptions) -> Lbo:
    if a.n < MIN_YEARS:
        raise ValueError(f"The LBO needs at least {MIN_YEARS} projected fiscal years.")
    hold = a.holding_period
    ltm_ebitda = company.ltm["ebitda_adjusted"]
    offer = a.price * (1 + a.acquisition_premium)
    diluted = a.diluted_shares_at(offer)
    equity_purchase = offer * diluted
    refinanced, closing_cash = proj.debt, proj.cash[0]
    other = a.minorities + a.other_adjustments
    net_debt = refinanced - closing_cash + other
    ev = equity_purchase + net_debt
    senior0, sub0 = a.senior_leverage * ltm_ebitda, a.sub_leverage * ltm_ebitda
    tx_fees = a.transaction_fees * ev
    fin_fees = a.financing_fees * (senior0 + sub0)
    uses = equity_purchase + refinanced + tx_fees + fin_fees + a.min_cash
    sponsor = uses - senior0 - sub0 - closing_cash

    rcf_limit = a.rcf_size * ltm_ebitda
    s = _debt_schedule(proj, a, senior0, sub0, rcf_limit, fin_fees)

    entry_multiple = ev / ltm_ebitda
    exit_multiple = entry_multiple + a.exit_multiple_delta
    exit_ebitda = proj.ebitda[hold]
    exit_ev = exit_ebitda * exit_multiple
    exit_liabilities = s["senior_end"][-1] + s["sub_end"][-1] + s["rcf_end"][-1] - s["cash_end"][-1] + other
    exit_equity = exit_ev - exit_liabilities
    threshold = sponsor * (1 + a.mip_hurdle) ** hold
    mip = a.mip_share * max(0.0, exit_equity - threshold)
    proceeds = exit_equity - mip
    moic_gross = exit_equity / sponsor
    irr_gross = moic_gross ** (1 / hold) - 1 if moic_gross > 0 else float("nan")
    moic = proceeds / sponsor
    irr = moic ** (1 / hold) - 1 if moic > 0 else float("nan")

    # Maximum price: the sponsor's cheque and the exit value are both linear in the amount
    # paid for the shares (debt only depends on EBITDA), hence an exact solution.
    ratio = exit_ebitda / ltm_ebitda
    k = exit_ebitda * a.exit_multiple_delta - exit_liabilities
    c0 = (refinanced + a.transaction_fees * net_debt + fin_fees + a.min_cash
          - senior0 - sub0 - closing_cash)
    max_price = {}
    for target in (a.target_irr, a.target_irr_high):
        r = required_multiple(target, hold, a)
        max_equity = (r * c0 - ratio * net_debt - k) / (ratio - r * (1 + a.transaction_fees))
        max_price[target] = price_for_equity(max_equity, a)

    undisturbed = (a.price * a.diluted_shares + net_debt) / ltm_ebitda + a.exit_multiple_delta
    flat_equity = exit_ebitda * undisturbed - exit_liabilities
    flat = (flat_equity - mip_payout(flat_equity, sponsor, hold, a)) / sponsor
    net_debt_out = exit_liabilities - other

    return Lbo(
        offer_price=offer, diluted_shares=diluted, equity_purchase=equity_purchase,
        refinanced_debt=refinanced, closing_cash=closing_cash, entry_net_debt=net_debt, entry_ev=ev,
        entry_multiple=entry_multiple, senior_debt=senior0, sub_debt=sub0,
        transaction_fees=tx_fees, financing_fees=fin_fees, total_uses=uses, sponsor_equity=sponsor,
        exit_multiple=exit_multiple, exit_ev=exit_ev, exit_equity=exit_equity, mip_threshold=threshold, mip=mip,
        sponsor_proceeds=proceeds, moic_gross=moic_gross, irr_gross=irr_gross, moic=moic, irr=irr,
        undisturbed_multiple=undisturbed, irr_no_premium=flat ** (1 / hold) - 1 if flat > 0 else None,
        gain_ebitda=(exit_ebitda - ltm_ebitda) * entry_multiple,
        gain_multiple=(exit_multiple - entry_multiple) * exit_ebitda,
        gain_debt=senior0 + sub0 - a.min_cash - net_debt_out, gain_fees=-(tx_fees + fin_fees), gain_mip=-mip,
        max_price=max_price, rcf_limit=rcf_limit, **s,
    )


def irr_at(company: Company, proj: Projection, a: Assumptions, lbo: Lbo, *, premium: float | None = None,
           exit_multiple: float | None = None, year: int | None = None) -> float | None:
    """IRR for another premium, another exit multiple or another exit year.

    The debt schedule does not change: only the cheque at entry and the sale price move.
    The IRR is the fund's, net of the management incentive plan.
    """
    year = a.holding_period if year is None else year
    offer = a.price * (1 + (a.acquisition_premium if premium is None else premium))
    constant = lbo.sponsor_equity - (1 + a.transaction_fees) * lbo.equity_purchase
    cheque = (1 + a.transaction_fees) * equity_purchase_at(offer, a) + constant
    m = lbo.exit_multiple if exit_multiple is None else exit_multiple
    equity = (proj.ebitda[year] * m - lbo.senior_end[year - 1] - lbo.sub_end[year - 1] - lbo.rcf_end[year - 1]
              + lbo.cash_end[year - 1] - a.minorities - a.other_adjustments)
    proceeds = equity - mip_payout(equity, cheque, year, a)
    if proceeds <= 0 or cheque <= 0:
        return None
    return (proceeds / cheque) ** (1 / year) - 1
