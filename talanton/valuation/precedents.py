"""Precedent transactions: multiples paid in past acquisitions of similar companies.

Unlike trading comparables, these prices include a control premium: they show
what a buyer has paid for the whole company. Free sources do not publish deal
data, so the list comes from the analyst (the "Precedents" sheet of an input
workbook), each deal with its source.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date

from ..model.assumptions import Assumptions
from ..restatement.statements import Company
from .comps import quartile

PRECEDENT_MULTIPLES = ("ev_revenue", "ev_ebitda")


@dataclass
class Transaction:
    announced: date | None
    target: str
    acquirer: str
    enterprise_value: float          # in millions, at the offer price
    revenue: float | None            # LTM of the target at announcement
    ebitda: float | None
    source: str = ""

    def multiple(self, name: str, cap: float) -> float | None:
        den = self.revenue if name == "ev_revenue" else self.ebitda
        if den is None or den <= 0 or self.enterprise_value <= 0:
            return None
        m = self.enterprise_value / den
        return m if m <= cap else None


@dataclass
class Precedents:
    deals: list[Transaction]
    cap: float
    stats: dict[str, dict[str, float | None]] = field(default_factory=dict)
    implied: dict[str, dict[str, float | None]] = field(default_factory=dict)   # value per share

    def values(self, name: str) -> list[float]:
        return [m for d in self.deals if (m := d.multiple(name, self.cap)) is not None]


def compute_precedents(deals: list[Transaction], target: Company, a: Assumptions) -> Precedents:
    p = Precedents(deals=deals, cap=a.multiple_cap)
    aggregates = {"ev_revenue": target.ltm["revenue"], "ev_ebitda": target.ltm["ebitda_adjusted"]}
    for name in PRECEDENT_MULTIPLES:
        v = p.values(name)
        p.stats[name] = {"min": min(v) if v else None, "q1": quartile(v, 0.25), "median": quartile(v, 0.5),
                         "q3": quartile(v, 0.75), "max": max(v) if v else None}
        p.implied[name] = {}
        for level in ("q1", "median", "q3"):
            m = p.stats[name][level]
            agg = aggregates[name]
            p.implied[name][level] = None if m is None or agg is None else (m * agg - a.bridge) / a.diluted_shares
    return p
