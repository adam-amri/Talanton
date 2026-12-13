# Changelog

## 0.3.0 (December 2026)

- New interface (`talanton app`): blocks that can be added, moved, resized, duplicated and removed, on pages you
  name; your own blocks (any figure, a custom chart, notes); light and dark themes; layout export and import.
- The workbook inside the interface: Talanton's own spreadsheet engine computes the Excel formulas (identical to
  LibreOffice on all 965 formulas of the examples). Edit a blue cell and everything recalculates; edit any other
  cell to test an idea, and the change goes into the exported workbook.
- Input workbooks: value any company (European, private, fictional) from accounts typed in Excel, by
  `talanton run --input` or by dropping the file into the interface. Blank template and worked example
  (`talanton template`). Every problem is reported with its sheet and cell.
- Precedent transactions, in the workbook, the football field and the reconciliation.
- Currencies other than the dollar in the workbook; IFRS 16 leases counted as debt; pension deficits and equity
  investments in the bridge to equity value; statutory tax rate per company.
- `scripts/publish.sh`: publishes the local changes to GitHub in one command.
- 121 tests.

## 0.2.0 (November 2026)

- Whole project in English: code, workbook, messages, documentation.
- Data: FRED (risk-free rate, SOFR, credit spreads, breakeven inflation), Damodaran sector betas and
  multiples, SEC industry codes and peer suggestions, a chain of price providers (Yahoo Finance,
  Alpha Vantage, Finnhub) with API keys in a `.env` file, experimental Bloomberg Terminal provider.
- Model: sector beta when the regression is unreliable, treasury stock method for options, two-tranche
  LBO (senior + subordinated with PIK), 6 to 10 projected years, optional lease liabilities.
- Customisation: one TOML config (overrides, settings, theme, scenarios with relative moves),
  four workbook themes, optional live Bloomberg formulas in Excel.
- New analyses: scenarios side by side, Monte Carlo on the DCF, merger accretion / dilution.
- Interactive app (Streamlit + Plotly). Commands: `peers`, `merger`, `sources`, `industries`, `app`.
- 76 tests; continuous integration with GitHub Actions.

## 0.1.0 (November 2026)

- First prototype, in French: SEC EDGAR accounts, three-statement projection, DCF, comparables,
  single-tranche LBO, Excel workbook with formulas, Python / Excel reconciliation.
