"""Monte Carlo on the DCF: a distribution of values instead of a single figure.

Each draw moves four assumptions at once: the volume growth path and the
margin (through the variable cost ratio), both shifted in parallel, the WACC
and the perpetual growth rate. The model is projected again and valued with the
perpetual-growth DCF.

The shocks are correlated normals (Cholesky factor of a correlation matrix):
by default a year of strong demand also carries a better margin (+0.5), and a
higher WACC comes with higher expected growth, both driven by inflation (+0.3).
Standard deviations and correlations are inputs: they state how uncertain you
think each assumption is, they are not estimated from data.
"""

from __future__ import annotations

import random
from dataclasses import dataclass, replace

from ..model.assumptions import Assumptions
from ..model.projections import project
from ..restatement.statements import Company
from .comps import quartile
from .dcf import ev_gordon, free_cash_flows, last_nopat, timeline, value_per_share

MIN_SPREAD = 0.005          # a draw where WACC - g falls below this is discarded
FACTORS = ("revenue_growth", "ebitda_margin", "wacc", "terminal_growth")
DEFAULT_CORRELATIONS = {("revenue_growth", "ebitda_margin"): 0.5, ("wacc", "terminal_growth"): 0.3}


def cholesky(matrix: list[list[float]]) -> list[list[float]]:
    """Lower-triangular L with L x L' = matrix. Raises if the matrix is not positive definite."""
    n = len(matrix)
    low = [[0.0] * n for _ in range(n)]
    for i in range(n):
        for j in range(i + 1):
            s = matrix[i][j] - sum(low[i][k] * low[j][k] for k in range(j))
            if i == j:
                if s <= 0:
                    raise ValueError("Monte Carlo: these correlations are not consistent with each other "
                                     "(the matrix is not positive definite).")
                low[i][i] = s ** 0.5
            else:
                low[i][j] = s / low[j][j]
    return low


def correlation_matrix(correlations: dict | None) -> list[list[float]]:
    pairs = DEFAULT_CORRELATIONS if correlations is None else correlations
    m = [[1.0 if i == j else 0.0 for j in range(len(FACTORS))] for i in range(len(FACTORS))]
    for (x, y), rho in pairs.items():
        if not -1 < rho < 1:
            raise ValueError(f"Monte Carlo: correlation {x} / {y} must be strictly between -1 and 1.")
        i, j = FACTORS.index(x), FACTORS.index(y)
        m[i][j] = m[j][i] = float(rho)
    return m


@dataclass
class MonteCarlo:
    values: list[float]              # value per share, sorted
    draws: int
    discarded: int
    mean: float
    p5: float
    p25: float
    median: float
    p75: float
    p95: float
    prob_above_price: float          # share of draws worth more than the current share price
    base_case: float
    shocks: dict[str, float]
    correlations: dict = None


def simulate(company: Company, a: Assumptions, draws: int = 2000, seed: int = 7, growth_sd: float = 0.01,
             margin_sd: float = 0.01, wacc_sd: float = 0.005, terminal_growth_sd: float = 0.0025,
             correlations: dict | None = None) -> MonteCarlo:
    rng = random.Random(seed)
    low = cholesky(correlation_matrix(correlations))
    sds = (growth_sd, margin_sd, wacc_sd, terminal_growth_sd)
    values, discarded = [], 0
    for _ in range(draws):
        z = [rng.gauss(0, 1) for _ in FACTORS]
        dg, dm, dw, dt = (sd * sum(low[i][k] * z[k] for k in range(i + 1)) for i, sd in enumerate(sds))
        wacc = a.wacc + dw
        g = a.terminal_growth + dt
        if wacc - g < MIN_SPREAD:
            discarded += 1
            continue
        shocked = replace(a, volume_growth=[(1 + x + dg) / (1 + p) - 1 for x, p in zip(a.revenue_growth, a.price_growth)],
                          variable_cost_pct=[v - dm for v in a.variable_cost_pct])
        proj = project(company, shocked)
        _, weights, times, _ = timeline(proj, shocked)
        values.append(value_per_share(ev_gordon(free_cash_flows(proj, shocked), weights, times, wacc, g,
                                                last_nopat(proj, shocked), a.ronic_spread), a))
    if not values:
        raise ValueError("Monte Carlo: every draw was discarded (WACC too close to the perpetual growth rate).")
    values.sort()
    base = project(company, a)
    _, weights, times, _ = timeline(base, a)
    base_case = value_per_share(ev_gordon(free_cash_flows(base, a), weights, times, a.wacc, a.terminal_growth,
                                          last_nopat(base, a), a.ronic_spread), a)
    return MonteCarlo(
        values=values, draws=draws, discarded=discarded, mean=sum(values) / len(values),
        p5=quartile(values, 0.05), p25=quartile(values, 0.25), median=quartile(values, 0.5),
        p75=quartile(values, 0.75), p95=quartile(values, 0.95),
        prob_above_price=sum(v > a.price for v in values) / len(values), base_case=base_case,
        shocks={"revenue_growth": growth_sd, "ebitda_margin": margin_sd, "wacc": wacc_sd,
                "terminal_growth": terminal_growth_sd},
        correlations=dict(DEFAULT_CORRELATIONS if correlations is None else correlations),
    )
