"""A computed model, as plain JSON for the blocks of the interface."""

from __future__ import annotations

import math
from dataclasses import fields, replace

from ..checks import verify
from ..engine import Inputs, Result
from ..excel.workbook import currency_symbol
from ..model.assumptions import Assumptions
from ..valuation import MergerTerms, compute_merger, simulate
from ..valuation.comps import LABELS, MULTIPLES
from ..valuation.merger import MAX_RELATIVE_SIZE

# The assumptions offered in the controls block: (key, label, group, kind, low, high, step)
CONTROLS = (
    ("revenue_growth", "Volume growth, every year", "Operations", "shift", -5.0, 5.0, 0.25),
    ("price_growth", "Price and mix growth, every year", "Operations", "shift", -3.0, 3.0, 0.25),
    ("ebitda_margin", "EBITDA margin, every year", "Operations", "shift", -5.0, 5.0, 0.25),
    ("fixed_cost_growth", "Growth of fixed costs, every year", "Operations", "shift", -3.0, 3.0, 0.25),
    ("capex_pct", "Capex, % of revenue", "Operations", "shiftpct", -3.0, 3.0, 0.1),
    ("tax_rate", "Tax rate", "Operations", "pct", 10.0, 40.0, 0.5),
    ("risk_free_rate", "Risk-free rate", "Cost of capital", "pct", 0.0, 8.0, 0.05),
    ("equity_risk_premium", "Equity risk premium", "Cost of capital", "pct", 2.0, 9.0, 0.05),
    ("raw_beta", "Raw beta", "Cost of capital", "num", 0.2, 2.5, 0.01),
    ("specific_premium", "Company-specific premium", "Cost of capital", "pct", 0.0, 5.0, 0.25),
    ("terminal_growth", "Perpetual growth", "Cost of capital", "pct", 0.0, 4.0, 0.25),
    ("ronic_spread", "Return on new investment, above WACC", "Cost of capital", "pct", 0.0, 15.0, 0.5),
    ("exit_multiple", "Exit multiple (DCF)", "Cost of capital", "x", 3.0, 25.0, 0.1),
    ("acquisition_premium", "Acquisition premium", "LBO", "pct", 0.0, 80.0, 1.0),
    ("senior_leverage", "Senior debt, x EBITDA", "LBO", "x", 0.0, 8.0, 0.25),
    ("senior_rate", "Senior interest rate", "LBO", "pct", 3.0, 14.0, 0.25),
    ("cash_sweep", "Cash sweep", "LBO", "pct", 0.0, 100.0, 5.0),
    ("sub_leverage", "Subordinated debt, x EBITDA", "LBO", "x", 0.0, 3.0, 0.25),
    ("sub_rate", "Subordinated cash rate", "LBO", "pct", 5.0, 16.0, 0.25),
    ("sub_pik_rate", "Subordinated PIK rate", "LBO", "pct", 0.0, 10.0, 0.25),
    ("rcf_size", "Revolving credit facility, x EBITDA", "LBO", "x", 0.0, 3.0, 0.25),
    ("exit_multiple_delta", "Exit minus entry multiple", "LBO", "x", -3.0, 3.0, 0.25),
    ("interest_cap", "Deductible interest cap, % EBITDA", "LBO", "pct", 0.0, 100.0, 5.0),
    ("target_irr", "Target IRR", "LBO", "pct", 10.0, 30.0, 0.5),
    ("mip_share", "Management plan, share of the gain", "LBO", "pct", 0.0, 25.0, 1.0),
)


def merger_choice(inputs: Inputs, options: dict) -> tuple[str | None, MergerTerms] | None:
    """Acquirer and deal terms chosen in the merger block (percentages as typed in the interface)."""
    if not inputs.peers:
        return None
    mo = options.get("merger") or {}
    num = lambda key, default: float(mo.get(key, default))      # noqa: E731
    return mo.get("acquirer"), MergerTerms(
        premium=num("premium", 30) / 100, stock_pct=num("stock", 50) / 100, synergies=num("synergies", 0.0),
        debt_rate=num("debt_rate", 6.5) / 100, intangible_pct=num("intangibles", 25) / 100,
        intangible_life=num("life", 10))


def _clean(v):
    """JSON-safe: no NaN or infinity, floats rounded to a sensible precision."""
    if isinstance(v, float):
        if math.isnan(v) or math.isinf(v):
            return None
        return round(v, 8)
    if isinstance(v, dict):
        return {str(k): _clean(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [_clean(x) for x in v]
    if hasattr(v, "isoformat"):
        return v.isoformat()
    return v


def _assumption_values(a: Assumptions) -> dict:
    out = {}
    for f in fields(a):
        if f.name in ("notes",):
            continue
        out[f.name] = getattr(a, f.name)
    out |= {"beta": a.beta, "cost_of_equity": a.cost_of_equity, "wacc": a.wacc, "diluted_shares": a.diluted_shares,
            "market_cap": a.market_cap, "net_debt": a.net_debt, "bridge": a.bridge, "enterprise_value": a.enterprise_value,
            "holding_period": a.holding_period}
    return out


def build_payload(inputs: Inputs, res: Result, scenarios: dict[str, Result], base: Result, options: dict) -> dict:
    a, c, p, d, lbo, s = res.a, res.target, res.proj, res.dcf, res.lbo, res.sens
    ltm_ebitda = c.ltm["ebitda_adjusted"]
    years_h = [f"{x.year}A" for x in c.fiscal_years]
    years_p = [f"{x.year}E" for x in p.ends]

    hist_lines = [("Revenue", "revenue"), ("Gross profit", "gross_profit"), ("Reported EBIT", "ebit"), ("D&A", "da"),
                  ("Impairments added back", "impairments"), ("Analyst adjustments", "ebitda_adj"),
                  ("Adjusted EBITDA", "ebitda_adjusted"), ("Net income", "net_income"),
                  ("Cash flow from operations", "cfo"), ("Capex", "capex"), ("Cash", "cash"),
                  ("Financial debt", "debt"), ("Net working capital", "nwc"), ("Shareholders' equity", "equity")]
    hist_rows = []
    for label, key in hist_lines:
        last = c.balance.get(key) if key in ("cash", "debt") else c.ltm.get(key)
        hist_rows.append({"label": label, "key": key, "values": list(c.hist.get(key, [])) + [last],
                          "strong": key in ("revenue", "ebitda_adjusted", "net_income")})
    proj_rows = [{"label": label, "key": key, "values": getattr(p, key), "strong": key in ("revenue", "ebitda", "net_income")}
                 for label, key in (("Revenue", "revenue"), ("Variable costs", "variable_costs"),
                                    ("Fixed costs", "fixed_costs"), ("EBITDA", "ebitda"), ("EBIT", "ebit"),
                                    ("Net income", "net_income"), ("Capex", "capex"), ("Change in NWC", "change_nwc"),
                                    ("Cash", "cash"), ("Equity", "equity"), ("Total assets", "total_assets"))]

    peers = [{"ticker": q.company.ticker, "name": q.company.short_name if q.company.data_source != "SEC EDGAR"
              else q.company.name.title(), "price": q.quote.price, "cap": q.market_cap, "ev": q.enterprise_value,
              "revenue": q.company.ltm["revenue"], "ebitda": q.company.ltm["ebitda_adjusted"],
              "multiples": {m: q.multiple(m, res.comps.cap) for m in MULTIPLES}} for q in res.comps.peers]
    target_multiples = {
        "ev_revenue": a.enterprise_value / c.ltm["revenue"] if c.ltm["revenue"] else None,
        "ev_ebitda": a.enterprise_value / ltm_ebitda if ltm_ebitda and ltm_ebitda > 0 else None,
        "ev_ebit": a.enterprise_value / c.ltm["ebit_adjusted"] if c.ltm["ebit_adjusted"] and c.ltm["ebit_adjusted"] > 0 else None,
        "pe": a.market_cap / c.ltm["net_income_adjusted"] if c.ltm["net_income_adjusted"] and c.ltm["net_income_adjusted"] > 0 else None,
    }

    precedents = None
    if res.precedents is not None:
        pr = res.precedents
        precedents = {"deals": [{"date": x.announced, "target": x.target, "acquirer": x.acquirer, "ev": x.enterprise_value,
                                 "revenue": x.revenue, "ebitda": x.ebitda, "source": x.source,
                                 "ev_revenue": x.multiple("ev_revenue", pr.cap), "ev_ebitda": x.multiple("ev_ebitda", pr.cap)}
                                for x in pr.deals],
                      "stats": pr.stats, "implied": pr.implied}

    mc_opt = options.get("montecarlo") or {}
    try:
        corr = float(mc_opt.get("corr", 50)) / 100
        mc = simulate(c, a, int(mc_opt.get("draws", 2000)), 7, float(mc_opt.get("growth", 1.0)) / 100,
                      float(mc_opt.get("margin", 1.0)) / 100, float(mc_opt.get("wacc", 0.5)) / 100,
                      float(mc_opt.get("terminal", 0.25)) / 100,
                      {("revenue_growth", "ebitda_margin"): corr, ("wacc", "terminal_growth"): 0.3})
        lo, hi = mc.values[0], mc.values[-1]
        bins = 40
        width = (hi - lo) / bins or 1.0
        counts = [0] * bins
        for v in mc.values:
            counts[min(bins - 1, int((v - lo) / width))] += 1
        montecarlo = {"edges": [lo + i * width for i in range(bins + 1)], "counts": counts, "median": mc.median,
                      "p5": mc.p5, "p25": mc.p25, "p75": mc.p75, "p95": mc.p95, "mean": mc.mean,
                      "above": mc.prob_above_price, "base": mc.base_case, "discarded": mc.discarded, "draws": mc.draws,
                      "corr": corr}
    except ValueError as exc:
        montecarlo = {"error": str(exc)}

    merger = None
    if inputs.peers:
        mo = options.get("merger") or {}
        candidates = [q.company.ticker for q in inputs.peers]
        case = res.merger
        if case is not None and (mo.get("acquirer") in (None, case.acquirer.company.ticker)):
            m, terms, acquirer = case.result, case.terms, case.acquirer
            mk = lambda stock: replace(terms, stock_pct=stock)      # noqa: E731
            merger = {"acquirer": acquirer.company.ticker, "candidates": candidates,
                      "terms": {k: v for k, v in mo.items()}, "offer_price": m.offer_price,
                      "equity_purchase": m.equity_purchase, "new_shares": m.new_shares,
                      "exchange_ratio": m.exchange_ratio, "target_ownership": m.target_ownership,
                      "new_debt": m.new_debt, "acquirer_eps": m.acquirer_eps, "pro_forma_eps": m.pro_forma_eps,
                      "accretion": m.accretion, "cash_eps": m.cash_eps, "cash_accretion": m.cash_accretion,
                      "breakeven": m.breakeven_synergies, "leverage": m.pro_forma_leverage,
                      "relative_size": m.relative_size, "too_small": m.relative_size > MAX_RELATIVE_SIZE,
                      "goodwill": m.goodwill, "step_up": m.intangibles_step_up, "deferred_tax": m.deferred_tax,
                      "amortization": m.amortization, "excess": m.excess_price, "book_equity": m.target_book_equity,
                      "curve": [[x / 10, compute_merger(acquirer, c, a, mk(x / 10)).accretion] for x in range(11)]}
        else:
            chosen = mo.get("acquirer") or candidates[0]
            merger = {"acquirer": chosen, "candidates": candidates,
                      "error": f"{chosen} has no positive LTM earnings: accretion is not meaningful."}

    controls = []
    asked = options.get("overrides") or {}
    for key, label, group, kind, low, high, step in CONTROLS:
        start = getattr(base.a, key)
        now = getattr(a, key)
        if kind in ("shift", "shiftpct"):
            move = asked.get(key)
            value = float(move.get("shift", 0.0)) * 100 if isinstance(move, dict) else 0.0
            controls.append({"key": key, "label": label, "group": group, "kind": kind, "low": low, "high": high,
                             "step": step, "value": round(value, 4), "default": 0.0, "note": a.notes.get(key, "")})
        else:
            scale = 100 if kind == "pct" else 1
            controls.append({"key": key, "label": label, "group": group, "kind": kind, "low": low, "high": high,
                             "step": step, "value": round(now * scale, 4), "default": round(start * scale, 4),
                             "note": a.notes.get(key, "")})

    issues = verify(res)
    out = {
        "company": {"name": c.short_name, "ticker": c.ticker, "currency": c.currency,
                    "symbol": currency_symbol(c.currency).strip(), "balance_date": c.balance_date,
                    "price_date": inputs.quote.date, "source": c.data_source, "accounting": c.accounting},
        "scenario": res.scenario, "scenario_names": list(scenarios), "overrides": res.overrides,
        "settings": {"years": res.settings.years, "beta_method": res.settings.beta_method, "region": res.settings.region,
                     "industry": res.settings.industry, "include_leases": res.settings.include_leases,
                     "theme": res.settings.theme},
        "assumptions": _assumption_values(a),
        "notes": a.notes,
        "controls": controls,
        "kpi": {"price": a.price, "ev": a.enterprise_value, "ev_ebitda": a.enterprise_value / ltm_ebitda if ltm_ebitda else None,
                "dcf_gordon": d.share_gordon, "dcf_multiple": d.share_multiple,
                "comps_median": res.comps.implied.get("ev_ebitda", {}).get("median"),
                "precedents_median": precedents["implied"]["ev_ebitda"]["median"] if precedents else None,
                "irr": lbo.irr, "moic": lbo.moic, "max_price": lbo.max_price[a.target_irr],
                "max_price_high": lbo.max_price[a.target_irr_high], "target_irr": a.target_irr,
                "target_irr_high": a.target_irr_high, "premium": a.acquisition_premium, "wacc": a.wacc,
                "market_cap": a.market_cap, "ltm_ebitda": ltm_ebitda, "ltm_revenue": c.ltm["revenue"]},
        "football": [{"label": label, "low": low, "high": high} for label, low, high in res.football],
        "history": {"years": years_h + ["LTM"], "rows": hist_rows},
        "projection": {"years": years_p, "rows": proj_rows,
                       "growth": a.revenue_growth, "margin": a.ebitda_margin},
        "series": {"years_h": years_h, "years_p": years_p,
                   "revenue_h": c.hist["revenue"], "ebitda_h": c.hist["ebitda_adjusted"],
                   "revenue_p": p.revenue, "ebitda_p": p.ebitda, "fcf": d.fcf, "cash_p": p.cash,
                   "margin_h": [e / r if r else None for e, r in zip(c.hist["ebitda_adjusted"], c.hist["revenue"])],
                   "margin_p": [e / r if r else None for e, r in zip(p.ebitda, p.revenue)],
                   "net_income_p": p.net_income, "capex_p": p.capex},
        "dcf": {"fcf": d.fcf, "weights": d.weights, "times": d.times, "factors": d.factors, "pv_fcf": d.pv_fcf,
                "tv_gordon": d.tv_gordon, "pv_tv_gordon": d.pv_tv_gordon, "ev_gordon": d.ev_gordon,
                "tv_multiple": d.tv_multiple, "pv_tv_multiple": d.pv_tv_multiple, "ev_multiple": d.ev_multiple,
                "equity_gordon": d.equity_gordon, "equity_multiple": d.equity_multiple,
                "share_gordon": d.share_gordon, "share_multiple": d.share_multiple,
                "tv_share_gordon": d.pv_tv_gordon / d.ev_gordon if d.ev_gordon else None,
                "tv_share_multiple": d.pv_tv_multiple / d.ev_multiple if d.ev_multiple else None,
                "ronic": a.terminal_ronic, "reinvestment": d.reinvestment, "terminal_fcf": d.terminal_fcf, "nopat": d.nopat,
                "reinvestment_last": 1 - d.fcf[-1] / d.nopat if d.nopat > 0 else None,
                "share_no_excess": d.share_no_excess, "share_last_year": d.share_last_year,
                "stub": d.stub},
        "wacc": {"risk_free": a.risk_free_rate, "erp": a.equity_risk_premium, "raw_beta": a.raw_beta,
                 "blume": a.blume_weight, "beta": a.beta, "specific": a.specific_premium, "cost_of_equity": a.cost_of_equity,
                 "cost_of_debt": a.cost_of_debt, "tax": a.tax_rate, "after_tax_debt": a.cost_of_debt * (1 - a.tax_rate),
                 "debt_weight": a.debt_weight, "wacc": a.wacc, "terminal_growth": a.terminal_growth,
                 "exit_multiple": a.exit_multiple},
        "sens": {"wacc": s.wacc, "growth": s.growth, "dcf_multiples": s.dcf_multiples, "lbo_multiples": s.lbo_multiples,
                 "premiums": s.premiums, "exit_years": list(s.exit_years), "dcf_gordon": s.dcf_gordon,
                 "dcf_multiple": s.dcf_multiple, "lbo_exit": s.lbo_exit, "lbo_premium": s.lbo_premium},
        "comps": {"peers": peers, "stats": res.comps.stats, "implied": res.comps.implied, "labels": LABELS,
                  "target": target_multiples, "cap": res.comps.cap,
                  "sector": ({"name": res.comps.industry.name, "ev_ebitda": res.comps.industry.ev_ebitda,
                              "ev_ebit": res.comps.industry.ev_ebit} if res.comps.industry else None)},
        "precedents": precedents,
        "lbo": {"offer_price": lbo.offer_price, "equity_purchase": lbo.equity_purchase, "refinanced": lbo.refinanced_debt,
                "closing_cash": lbo.closing_cash, "entry_ev": lbo.entry_ev, "entry_multiple": lbo.entry_multiple,
                "senior": lbo.senior_debt, "sub": lbo.sub_debt, "tx_fees": lbo.transaction_fees,
                "fin_fees": lbo.financing_fees, "uses": lbo.total_uses, "sponsor": lbo.sponsor_equity,
                "min_cash": a.min_cash, "leverage": lbo.new_debt / ltm_ebitda if ltm_ebitda else None,
                "years": [f"{x.year}E" for x in p.ends[1:a.holding_period + 1]],
                "senior_end": lbo.senior_end, "sub_end": lbo.sub_end, "cash_end": lbo.cash_end,
                "senior_interest": lbo.senior_interest, "sub_interest": lbo.sub_interest, "sub_pik": lbo.sub_pik,
                "fcf": lbo.fcf, "amortization": lbo.amortization, "sweep": lbo.sweep, "net_income": lbo.net_income,
                "rcf_end": lbo.rcf_end, "rcf_draw": lbo.rcf_draw, "rcf_limit": lbo.rcf_limit,
                "rcf_interest": lbo.rcf_interest, "fee_amortization": lbo.fee_amortization,
                "exit_multiple": lbo.exit_multiple, "exit_ev": lbo.exit_ev, "exit_equity": lbo.exit_equity,
                "tax": lbo.tax, "tax_interest": lbo.tax_interest, "interest_carry": lbo.interest_carry,
                "undisturbed_multiple": lbo.undisturbed_multiple, "irr_no_premium": lbo.irr_no_premium,
                "gain": {"ebitda": lbo.gain_ebitda, "multiple": lbo.gain_multiple, "debt": lbo.gain_debt,
                         "fees": lbo.gain_fees, "mip": lbo.gain_mip, "total": lbo.sponsor_proceeds - lbo.sponsor_equity},
                "mip": lbo.mip, "sponsor_proceeds": lbo.sponsor_proceeds, "irr_gross": lbo.irr_gross,
                "moic_gross": lbo.moic_gross, "irr": lbo.irr, "moic": lbo.moic, "max_price": {f"{k:.4f}": v for k, v in lbo.max_price.items()}},
        "scenarios": [{"name": name, "dcf_gordon": r.dcf.share_gordon, "dcf_multiple": r.dcf.share_multiple,
                       "irr": r.lbo.irr, "moic": r.lbo.moic, "max_price": r.lbo.max_price[r.a.target_irr],
                       "wacc": r.a.wacc, "revenue_end": r.proj.revenue[-1], "margin_end": r.a.ebitda_margin[-1],
                       "changed": r.overrides} for name, r in scenarios.items()],
        "montecarlo": montecarlo,
        "merger": merger,
        "issues": [{"level": level, "message": m} for level, m in issues],
        "notes_data": list(inputs.notes),
        "sources": list(res.sources),
    }
    return _clean(out)
