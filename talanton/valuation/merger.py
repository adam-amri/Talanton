"""Merger model: is buying the target accretive or dilutive to the acquirer's earnings per share?

A deliberately simple, first-pass analysis on last-twelve-month earnings:
  - the acquirer pays a premium over the target's share price, partly in new
    shares issued at its own share price and partly in cash raised as new debt;
  - the target's existing debt is assumed (its interest is already in its earnings);
  - synergies are a pre-tax, run-rate amount;
  - transaction fees are financed with debt but kept out of run-rate earnings;
  - purchase price allocation (PPA): the target's existing goodwill is written
    off, part of the excess price is allocated to identifiable intangibles
    (brands, customer relationships), revalued at fair value and amortised; a
    deferred tax liability is recognised on that step-up; the rest is goodwill.
    The amortisation lowers reported (GAAP) EPS; "cash" EPS excludes it.
Not modelled: refinancing of the target's debt, integration costs, the
step-up of tangible assets.
"""

from __future__ import annotations

from dataclasses import dataclass, replace

from ..model.assumptions import Assumptions
from ..restatement.statements import Company
from .comps import Comparable
from .lbo import equity_purchase_at


MAX_RELATIVE_SIZE = 0.5          # above this, the "acquirer" is doing a merger of equals or a reverse takeover


@dataclass
class MergerTerms:
    premium: float = 0.30            # over the target's share price
    stock_pct: float = 0.5           # share of the price paid in acquirer shares
    synergies: float = 0.0           # pre-tax, run-rate, in millions
    debt_rate: float = 0.065         # pre-tax cost of the acquisition debt
    tax_rate: float | None = None    # None: the target's tax rate
    fees_pct: float = 0.02           # transaction fees, in % of the price paid for the shares
    intangible_pct: float = 0.25     # share of the excess price allocated to identifiable intangibles
    intangible_life: float = 10.0    # years over which those intangibles are amortised


@dataclass
class Merger:
    offer_price: float
    equity_purchase: float
    stock_consideration: float
    cash_consideration: float
    fees: float
    new_debt: float
    new_shares: float
    exchange_ratio: float            # acquirer shares received per target share
    target_ownership: float          # share of the combined company held by former target holders
    acquirer_eps: float
    target_book_equity: float        # equity attributable to shareholders, last balance sheet
    target_goodwill: float           # existing goodwill, written off
    excess_price: float              # price paid - (book equity - existing goodwill)
    intangibles_step_up: float
    deferred_tax: float              # deferred tax liability on the step-up
    goodwill: float                  # new goodwill
    amortization: float              # annual amortisation of the step-up, pre-tax
    pro_forma_net_income: float      # reported (GAAP): after the amortisation
    pro_forma_shares: float
    pro_forma_eps: float
    accretion: float                 # pro forma EPS / standalone EPS - 1 (reported)
    cash_eps: float                  # before the amortisation of acquired intangibles
    cash_accretion: float
    breakeven_synergies: float       # pre-tax synergies that leave reported EPS unchanged
    pro_forma_net_debt: float
    pro_forma_ebitda: float
    pro_forma_leverage: float
    relative_size: float             # price paid / market capitalisation of the acquirer


def compute_merger(acquirer: Comparable, target: Company, a: Assumptions, terms: MergerTerms) -> Merger:
    if terms.tax_rate is None:
        terms = replace(terms, tax_rate=a.tax_rate)
    if not 0 <= terms.stock_pct <= 1:
        raise ValueError("stock_pct must be between 0 and 1.")
    acq = acquirer.company
    ni_a, ni_t = acq.ltm["net_income_adjusted"], target.ltm["net_income_adjusted"]
    acq_shares = acquirer.diluted_shares
    if acquirer.quote.price <= 0 or acq_shares <= 0:
        raise ValueError("The acquirer needs a positive share price and share count.")
    offer = a.price * (1 + terms.premium)
    equity_purchase = equity_purchase_at(offer, a)
    stock = terms.stock_pct * equity_purchase
    cash = equity_purchase - stock
    fees = terms.fees_pct * equity_purchase
    new_debt = cash + fees
    new_shares = stock / acquirer.quote.price
    after_tax = 1 - terms.tax_rate
    interest = new_debt * terms.debt_rate * after_tax
    book = target.last["equity"] - target.last["minorities"]       # last published balance sheet
    old_goodwill = target.last["goodwill"]
    excess = equity_purchase - (book - old_goodwill)
    step_up = terms.intangible_pct * max(0.0, excess)
    deferred_tax = step_up * terms.tax_rate
    goodwill = excess - step_up + deferred_tax
    amortization = step_up / terms.intangible_life if terms.intangible_life > 0 else 0.0
    cash_ni = ni_a + ni_t + terms.synergies * after_tax - interest
    pf_ni = cash_ni - amortization * after_tax
    pf_shares = acq_shares + new_shares
    eps_a = ni_a / acq_shares
    pf_eps = pf_ni / pf_shares
    cash_eps = cash_ni / pf_shares
    breakeven = (eps_a * pf_shares - ni_a - ni_t + interest + amortization * after_tax) / after_tax
    net_debt = (acq.balance["debt"] - acq.balance["cash"] + acq.balance["minorities"]
                + a.net_debt + a.minorities + new_debt)
    ebitda = acq.ltm["ebitda_adjusted"] + target.ltm["ebitda_adjusted"] + terms.synergies
    return Merger(
        offer_price=offer, equity_purchase=equity_purchase, stock_consideration=stock,
        cash_consideration=cash, fees=fees, new_debt=new_debt, new_shares=new_shares,
        exchange_ratio=terms.stock_pct * offer / acquirer.quote.price,
        target_ownership=new_shares / pf_shares, acquirer_eps=eps_a, target_book_equity=book,
        target_goodwill=old_goodwill, excess_price=excess, intangibles_step_up=step_up, deferred_tax=deferred_tax,
        goodwill=goodwill, amortization=amortization, pro_forma_net_income=pf_ni,
        pro_forma_shares=pf_shares, pro_forma_eps=pf_eps,
        accretion=pf_eps / eps_a - 1 if eps_a > 0 else float("nan"),
        cash_eps=cash_eps, cash_accretion=cash_eps / eps_a - 1 if eps_a > 0 else float("nan"),
        breakeven_synergies=breakeven, pro_forma_net_debt=net_debt, pro_forma_ebitda=ebitda,
        pro_forma_leverage=net_debt / ebitda if ebitda > 0 else float("nan"),
        relative_size=equity_purchase / acquirer.market_cap,
    )
