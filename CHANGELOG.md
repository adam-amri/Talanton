# Changelog

## 0.5.0 (December 2026)

- DCF: the terminal value now pays for its growth. Cash flow after the plan = NOPAT x (1 + g) x (1 - g / RONIC), with
  RONIC = WACC + a spread you choose. The previous version extended the last year's low reinvestment for ever, which
  implied returns of 34% to 40% on new investment. Mattel goes from $17.56 to $14.61 per share, the example company
  from EUR 50.76 to EUR 43.06. The DCF sheet shows the prudent and the flattering cases side by side.
- LBO: IRR without control premium at exit (Mattel: 3.5% against 9.5%); the fund's gain split between EBITDA growth,
  multiple, debt repaid, fees and management plan; interest deductible up to 30% of EBITDA, excess carried forward.
- Taxes: losses carried forward, in the standalone projections and in the LBO.
- Fixed costs: their share is measured on the published years when the data allow it, with the reason when they do not.
- Comparables and acquirers are diluted like the target (options by the treasury stock method, RSUs).
- Merger: warning when the price paid exceeds half of the acquirer's market value; the example now has a credible
  acquirer (18% dilution of reported EPS, instead of a meaningless 50%).
- Interface: blocks "What the terminal value assumes" and "Where the fund's gain comes from"; a saved layout is kept
  and receives the new blocks.
- MIT licence and author information.
- 139 tests; Excel = Python on 36 (Mattel) and 38 (example) key figures, over 1,120 and 1,162 formulas.

## 0.4.0 (December 2026)

- Driver-based projections: revenue = volume x price; costs split into variable and fixed, so the margin follows
  operating leverage. Revenue growth or margin given directly (guidance, scenarios, sliders) are translated into
  drivers. New lines in the Assumptions and Projections sheets.
- LBO: revolving credit facility (drawn on cash shortfalls, commitment fee), financing fees capitalised and
  amortised, management incentive plan with a hurdle; the fund's IRR is net of it and the maximum price stays exact.
- Merger: purchase price allocation (intangibles step-up, deferred tax, goodwill), reported and cash EPS, and a new
  Merger sheet in the workbook, reconciled with Python like the rest.
- Monte Carlo with correlated shocks (Cholesky); the growth / margin correlation is a slider.
- Input workbooks: companies in several currencies, converted at closing and average rates; regional sector
  references (Damodaran Europe, Japan, emerging markets, global...) with `talanton industries --refresh --region`.
- Worked example recalibrated: credible base case (DCF 8% above the price), European equity risk premium, a peer
  in pounds sterling, scenarios bear and bull.
- `talanton doctor` checks the installation and every data source on your computer; `scripts/setup.sh` finds or
  installs Python 3.12 and sets everything up; static Excel-compatibility checks of every workbook; Bloomberg
  provider tested against a stand-in of the Desktop API; window mode falls back to the browser.
- Interface: neutral light and dark themes (no more paper background), one sans-serif typeface, a getting-started
  bar, a "How it works" panel, block descriptions on hover, a "Revenue and cost drivers" block, revolver and
  management plan in the LBO blocks, PPA in the merger block, sector region in the settings.
- 128 tests. Python, LibreOffice and the app's own engine agree on all 1,041 + 1,084 formulas of the examples.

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
