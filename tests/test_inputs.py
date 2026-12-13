"""Input workbooks: the template, the worked example, and the errors reported to the user."""

from datetime import date

import pytest
from openpyxl import load_workbook

from talanton.checks import find_libreoffice, recalculate, reconcile, verify
from talanton.engine import compute, compute_scenarios
from talanton.excel import build_workbook
from talanton.inputs import InputFileError, read_input_file, write_template
from talanton.model import ModelConfig, Settings

needs_libreoffice = pytest.mark.skipif(find_libreoffice() is None, reason="LibreOffice not installed")


@pytest.fixture(scope="module")
def example(tmp_path_factory):
    return write_template(tmp_path_factory.mktemp("inputs") / "example.xlsx", example=True)


@pytest.fixture(scope="module")
def loaded(example):
    return read_input_file(example)


def test_blank_template_has_every_sheet(tmp_path):
    wb = load_workbook(write_template(tmp_path / "blank.xlsx"))
    for name in ("Read me", "Companies", "Market", "_Company", "Precedents", "Assumptions", "Scenarios", "Lists"):
        assert name in wb.sheetnames
    keys = [wb["_Company"].cell(r, 1).value for r in range(5, 60)]
    assert "revenue" in keys and "total_liabilities_equity" in keys


def test_blank_template_says_what_is_missing(tmp_path):
    with pytest.raises(InputFileError) as err:
        read_input_file(write_template(tmp_path / "blank.xlsx"))
    text = str(err.value)
    assert "no company listed" in text and "risk-free rate" in text


def test_example_is_read(loaded):
    inputs = loaded.inputs
    assert inputs.target.ticker == "AUR" and inputs.target.currency == "EUR" and inputs.target.accounting == "IFRS"
    assert len(inputs.peers) == 4 and len(inputs.precedents) == 6
    assert len(inputs.target.fiscal_years) == 5 and inputs.target.ltm_date == date(2026, 9, 30)
    assert set(loaded.scenarios) == {"bear", "bull"}
    assert inputs.overrides["acquisition_premium"] == 0.30
    # the balance sheets of the example balance, and the IFRS leases go into the bridge
    for ta, tle in zip(inputs.target.hist["total_assets"], inputs.target.hist["total_liabilities_equity"]):
        assert abs(ta - tle) < 1e-6


def test_example_computes(loaded):
    results = compute_scenarios(loaded.inputs, ModelConfig(scenarios=loaded.scenarios))
    base, bear, sky = results["base"], results["bear"], results["bull"]
    assert [lvl for lvl, _ in verify(base)].count("ERROR") == 0
    assert bear.dcf.share_gordon < base.dcf.share_gordon < sky.dcf.share_gordon
    assert base.precedents is not None and base.precedents.stats["ev_ebitda"]["median"] > 10
    assert base.a.other_adjustments == pytest.approx(145.0 + 38.0 - 62.0)       # leases + pensions - associates
    assert base.a.tax_rate == pytest.approx(0.258)
    assert base.football[3][0].startswith("Precedent")


def test_more_projected_years_stretch_the_guidance(loaded):
    res = compute(loaded.inputs, ModelConfig(settings=Settings(years=8)))
    assert len(res.a.revenue_growth) == 8 and res.a.revenue_growth[-1] == res.a.revenue_growth[5]


def test_errors_point_to_the_cell(example, tmp_path):
    wb = load_workbook(example)
    wb["AUR"]["D7"] = "abc"
    wb["Companies"]["C6"] = "Buyer"
    wb["Market"]["C5"] = None
    wb.remove(wb["CED"])
    broken = tmp_path / "broken.xlsx"
    wb.save(broken)
    with pytest.raises(InputFileError) as err:
        read_input_file(broken)
    problems = err.value.problems
    assert any("AUR!D7" in p and "not a number" in p for p in problems)
    assert any("role must be 'Target' or 'Peer'" in p for p in problems)
    assert any("risk-free rate is required" in p for p in problems)
    assert any("No sheet named 'CED'" in p for p in problems)


def test_currencies_are_converted(loaded, example, tmp_path):
    dun = next(p for p in loaded.inputs.peers if p.company.ticker == "DUN")
    from talanton.inputs.example import EXAMPLE, GBP_AVERAGE, GBP_CLOSING
    typed_price = next(c["price"] for c in EXAMPLE["companies"] if c["id"] == "DUN")
    assert dun.company.currency == "EUR" and dun.quote.price == pytest.approx(typed_price * GBP_CLOSING)
    assert any("converted from GBP" in s for s in loaded.inputs.sources)
    # GBP figures x the rate give back the euro statements the example was generated from
    typed = EXAMPLE["statements"]["DUN"]["values"]["revenue"][-1]
    assert dun.company.ltm["revenue"] == pytest.approx(round(typed, 1) * GBP_AVERAGE, rel=1e-6)
    # a currency with no rate is reported, with what to add
    wb = load_workbook(example)
    wb["Companies"]["D6"] = "USD"
    wb.save(tmp_path / "fx.xlsx")
    with pytest.raises(InputFileError, match="no exchange rate for USD"):
        read_input_file(tmp_path / "fx.xlsx")


def test_values_typed_as_text_are_understood(example, tmp_path):
    wb = load_workbook(example)
    wb["Market"]["C5"] = "3,1%"
    wb["AUR"]["H7"] = "2,451.6"
    wb.save(tmp_path / "text.xlsx")
    f = read_input_file(tmp_path / "text.xlsx")
    assert f.inputs.market.risk_free == pytest.approx(0.031)
    assert f.inputs.target.ltm["revenue"] == pytest.approx(2451.6)


def test_workbook_is_relabelled_in_euros(loaded, tmp_path):
    wb, _ = build_workbook(compute(loaded.inputs), date(2026, 12, 13))
    assert "euros" in wb["Assumptions"]["A2"].value
    assert wb["Historical"]["A2"].value.startswith("Millions of euros. Source: input file")
    assert "€" in [wb["Assumptions"].cell(r, 2).value for r in range(5, 12)]


@needs_libreoffice
def test_excel_equals_python_for_an_input_file(loaded, tmp_path):
    res = compute(loaded.inputs, ModelConfig(scenarios=loaded.scenarios), "bull")
    wb, registry = build_workbook(res, date(2026, 12, 13))
    file = tmp_path / "aur.xlsx"
    wb.save(file)
    assert recalculate(file)
    rec = reconcile(file, registry, res.checkpoints())
    assert rec.gaps == {} and rec.formula_errors == [] and "precedents.median_ev_ebitda" in res.checkpoints()
