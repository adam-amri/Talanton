# Talanton

[![tests](https://github.com/adam-amri/Talanton/actions/workflows/tests.yml/badge.svg)](https://github.com/adam-amri/Talanton/actions/workflows/tests.yml)

**Author: Adam Amri.** I am the sole author and maintainer of this project.

From a ticker, or from an Excel file of accounts, to an M&A / LBO valuation model in Excel with live formulas, and an interface where every block of the model can be moved, resized and edited.

## Why Talanton

I built Talanton after my first internship in corporate banking at Société Générale, where I spent two months working alongside the M&A teams. I saw how a valuation is built in practice: restating the published accounts, projecting the statements, running a DCF and comparables, then testing a leveraged buyout. Each step lives in an Excel file that someone assembles by hand, and the reasoning behind a figure is often hard to trace afterwards.

I wanted to see whether that workflow could be made transparent and reproducible. Talanton starts from a ticker, fetches the public filings, puts them in bank format, and writes a workbook in which every figure is a live formula. Every assumption is visible, comes with a reason, and can be changed. The model also exists twice, in Python and in Excel, and the tests require both to agree, so the numbers can be trusted before they are debated.

It is a learning project at the crossroads of corporate finance and programming, not a replacement for an analyst's judgment: the defaults are mechanical, and the analyst's work starts where they end.

Talanton fetches the published accounts of a listed company (or reads the ones you typed in an input workbook), puts them in bank format, projects its three financial statements, values it by DCF, trading comparables and precedent transactions, simulates its buyout by a fund (LBO), then writes everything into an Excel workbook where every figure is a formula: change one assumption and the model recalculates.

The name comes from the Greek τάλαντον: the talent, both a unit of weight and a unit of money. To value is to weigh.

> Version 0.5. Educational project: nothing Talanton produces is investment advice.

![The interface: key figures, valuation range, assumptions](docs/app_overview.png)

## What you get

Two examples ship with the repository and open in the interface with no network.

**Mattel (MAT)**, real SEC data recorded on 9 November 2026, accounts to 30 September 2026:

```
MATTEL INC /DE/ (MAT), share price $15.59, enterprise value $6,245m
  DCF, perpetual growth : $ 14.61 per share (WACC 7.50%, beta 1.03)
  DCF, exit multiple    : $ 20.11 per share
  Comps, median EV/EBITDA: $ 18.60 per share
  LBO at a 30% premium: IRR 9.5%, MOIC 1.57x
  Maximum price for a fund targeting a 20% IRR: $9.95 per share

  Scenario        DCF growth   DCF multiple   LBO IRR   Max price
  base                14.61          20.11      9.5%        9.95
  bull                21.59          27.42     18.4%       17.91
  bear                 8.09          13.27     -3.5%        5.42
  mezzanine           14.61          20.11      8.3%       10.64

Reconciliation: 1120 formulas recalculated without error, Excel = Python on 36 key figures.
```

Reading it: the perpetual-growth DCF sits 6% below the share price, the comparables 19% above. The answer depends on one question, which the workbook makes visible: what return will Mattel earn on new investment after the plan? If growth creates no value, the share is worth $13.52; if the last year's low reinvestment lasted for ever (a 34% return, the shortcut many models take), $17.56. The maximum price a fund can pay for a 20% return ($9.95) is far below the share price: a buyout does not work at today's market conditions. The 9.5% IRR even assumes that the next buyer also pays a 30% premium; without it, the IRR falls to 3.5%. The LBO IRR is net of a management incentive plan, and the debt schedule includes a revolving credit facility.

**Aurore Plein Air (AUR)**, a fictional French outdoor-equipment company with four fictional peers (one reporting in pounds sterling) and six fictional deals, typed in an input workbook (`examples/inputs/talanton_example.xlsx`). Every figure is invented, in euros, under IFRS. The base case is meant to be credible: growth slows from 9% to 3%, prices follow inflation, fixed costs keep rising with reinvestment, and the cost of capital uses a European equity risk premium. The DCF lands 8% below the share price (€43.06 against €46.97); a fund could not pay more than €32 for a 20% IRR.

The workbooks produced are in `examples/output/`. Each has ten sheets:

| Sheet | Content |
|---|---|
| Summary | Value per share by method (football field), LBO outcome, checks, data sources |
| Assumptions | Every editable cell, in blue on a coloured fill, with the reason for each proposed value |
| Historical | Five restated fiscal years and the last twelve months, with the source of each line |
| Projections | Revenue from volume and price, variable and fixed costs, income statement, cash flows and balance sheet over six to ten fiscal years |
| DCF | Free cash flows, two terminal values, reinvestment after the plan and what it changes, bridge to value per share |
| Comps | Peer multiples, statistics, sector reference, implied value; precedent transactions when there are any |
| LBO | Price, sources and uses, senior and subordinated debt, revolving credit facility, amortised financing fees, management incentive plan, net IRR, IRR without premium at exit, sources of the fund's gain, maximum price for a target IRR |
| Sensitivities | Four cross tables, in formulas |
| Merger | A peer buys the target: financing, purchase price allocation (intangibles, deferred tax, goodwill), reported and cash EPS accretion |
| Checks | Consistency of the model, points of judgment, reconciliation with the Python engine |

Colour conventions: blue for a hard-coded figure, black for a formula, green for a link to another sheet.

## Installation

Python 3.11 or later. On macOS, the system's Python is 3.9. The setup script finds a recent Python (and installs 3.12 with Homebrew if there is none), creates `.venv`, installs Talanton and checks everything:

```zsh
bash scripts/setup.sh
```

`talanton doctor` runs the same checks at any time: Python version, packages, the engine on the worked example, Excel compatibility of the workbook, the SEC, Yahoo, FRED and Damodaran downloads, a Bloomberg Terminal if there is one, the window mode. Each failing line says what to do.

By hand:

```zsh
python3.12 -m venv .venv
source .venv/bin/activate
pip install --upgrade pip
pip install -e ".[market,app,dev]"
```

On Windows (PowerShell): `py -3.12 -m venv .venv`, then `.\.venv\Scripts\Activate.ps1`, then the same `pip` commands.

LibreOffice (free) is optional: when installed, Talanton uses it to recalculate the workbook and check that Excel and Python agree. Without it, Excel computes everything on opening and the Checks sheet does the same comparison.

## The interface

```zsh
talanton app            # opens http://127.0.0.1:8765 in your browser
talanton app --window   # the same, in its own window (pip install pywebview)
```

The interface runs on your computer: a small local server computes the model, and the page shows it. Nothing is sent anywhere except the data downloads you ask for.

- **Blocks.** Every view is a block: key figures, valuation range, assumptions, the workbook, cost of capital, value bridge, sensitivity tables, comparables, precedents, what the terminal value assumes, LBO returns, where the fund's gain comes from, sources and uses, debt paydown, debt schedule, scenarios, Monte Carlo, merger, checks, data sources, the reason for every assumption. Drag a block by its title, resize it from its bottom-right corner, remove or duplicate it from its menu.
- **Your own blocks.** Add as many as you want from *Add block*: a single figure of your choice, a custom chart (pick the series), a notes block for your thesis. Organise them in pages (double-click a page name to rename it). The layout is kept in the browser and can be exported and imported.
- **The workbook, live.** The *Workbook* block shows the Excel model itself, computed by Talanton's own spreadsheet engine, with Excel's formats and colours. Click a cell to see its formula. Edit a blue assumption and every block recalculates. Edit any other cell to test an idea: the change is marked and goes into the exported workbook.
- **Sliders and settings.** Volume and price growth, margin, fixed costs, cost of capital, LBO structure, projected years, beta method, sector and its region, workbook colours. Double-click a label to reset it.
- **Getting started.** A four-step bar on top and a *How it works* panel (the ? button) explain the interface; hover a block title to see what it shows.
- **Scenarios.** Switch between the base case and the scenarios of the config or of the input file. Your live changes come on top.
- **Drop a file.** Drag an input workbook onto the page to value the company in it.
- **Export.** The Excel workbook with your assumptions and cell edits, your changes as a config file, or the layout.
- Light and dark themes. `talanton app --classic` still opens the previous Streamlit interface.

![The workbook inside the interface](docs/app_workbook.png)

## Value any company: input workbooks

Talanton reads the SEC data of US-listed companies by itself. For any other company (European, private, a case study, a fictional one) type its accounts in an input workbook:

```zsh
talanton template my_company.xlsx             # blank workbook, with instructions
talanton template example.xlsx --example      # the worked example, filled in
talanton run --input my_company.xlsx          # or drop the file into the interface
```

| Sheet | What goes in it | Required |
|---|---|---|
| Companies | One row per company: ID, name, role (Target or Peer), currency, accounting standard, share price and date, shares, options, RSUs, lease liabilities, pension deficit, equity investments, statutory tax rate, beta, sector | Yes |
| One sheet per company | Income statement, cash flows and balance sheet, fiscal years left to right, optional LTM column | Yes |
| Market | Risk-free rate, equity risk premium, base rate and credit spread for the LBO debt, inflation | Risk-free rate |
| Precedents | Past deals: date, target, acquirer, enterprise value, revenue, EBITDA, source | No |
| Assumptions | Your own values, for instance management guidance year by year | No |
| Scenarios | Named scenarios: shift, scale or replace any assumption | No |

The target needs at least two fiscal years; a peer only needs its last period. Problems are reported all at once, each with its sheet and cell (a text instead of a number, a missing line, dates out of order, two currencies...). The workbook produced is labelled in the file's currency.

An input workbook carries what SEC data does not give: precedent transactions, pension deficits and equity investments in the bridge to equity value, the tax rate of each country, IFRS 16 leases, management guidance.

## Usage from the command line

Replay the Mattel example, with no network:

```zsh
talanton run MAT --peers HAS,FNKO,JAKK,YETI,GOLF \
    --cache examples/cache --offline \
    --adjustments examples/adjustments/MAT.toml --config examples/configs/MAT.toml
```

On another US company, online. The SEC asks callers to identify themselves (name and e-mail): copy `.env.example` to `.env` and fill in `TALANTON_CONTACT`.

```zsh
talanton peers GIS                                  # suggest comparables from the SEC industry code
talanton run GIS --peers CPB,CAG,SJM,KHC,HRL
```

| Command | What it does |
|---|---|
| `talanton app` | The interface |
| `talanton run --input file.xlsx` | Model of the companies of an input workbook |
| `talanton template file.xlsx [--example]` | Blank input workbook, or the worked example |
| `talanton merger HAS MAT --stock 0.5 --synergies 150` | Accretion / dilution of an acquirer's earnings per share |
| `talanton sources` | The data sources and which API keys are set |
| `talanton industries [--refresh]` | Sector betas and multiples (Damodaran); `--refresh` downloads the current tables |
| `talanton run ... --scenario bull` | The workbook of one scenario |

## Data sources

Two editions share one code base, through interchangeable providers.

**Open edition** (free):

| Source | Used for | Key |
|---|---|---|
| SEC EDGAR | Accounts, company profile, industry code, peer suggestions | None (identification only) |
| FRED | Risk-free rate (10-year Treasury), SOFR, credit spreads, breakeven inflation | None (public CSV), or a free API key |
| Damodaran (NYU Stern) | Sector betas and EV multiples; a January 2026 snapshot is bundled | None |
| Yahoo Finance | Share prices, monthly history for the beta | None (`yfinance`) |
| Alpha Vantage, Finnhub | Backup prices; Finnhub also suggests peers | Free key |

Prices come from a chain of providers tried in order, and everything is cached locally. The Summary sheet and the app state which source served each input.

**Terminal edition** (experimental): with `TALANTON_BLOOMBERG=1` on a computer running a logged-in Bloomberg Terminal, prices and history are asked from Bloomberg first (`pip install blpapi`). With `bloomberg_formulas = true` in the config, share prices in the workbook become live `BDP` formulas that fall back on the recorded value without a Terminal. Bloomberg data is licensed: never commit it (the cache folder is git-ignored), and check your institution's rules on automated use.

API keys live in a `.env` file that is never committed (see `.env.example`).

## Customising a run

Judgment is not in the code. It lives in two text files, versioned with your work.

`adjustments/MAT.toml` corrects or completes published accounts, each line with its source:

```toml
[ebitda]
source = "Q3 2026 earnings release: $88m of tariff refunds"
"LTM" = -88.0
```

A config file customises the model:

```toml
acquisition_premium = 0.35                       # assumption overrides: a number,
ebitda_margin = [0.115, 0.12, 0.125, 0.13, 0.13, 0.13]   # or one value per projected year

[settings]
years = 8                  # 6 to 10 projected years; the LBO holding period is years - 1
beta_method = "sector"     # auto | regression | sector
industry = "Recreation"    # Damodaran industry, when the SEC code maps to none
include_leases = true      # add operating lease liabilities to net debt
theme = "midnight"         # classic | midnight | forest | slate
bloomberg_formulas = false

[theme]                    # any colour of the theme, in hex
ink = "0B3D2E"

[scenarios.bull]           # absolute values, or moves relative to the base case
revenue_growth = { shift = 0.01 }
senior_leverage = { scale = 1.1 }
```

## How it is built

```
talanton/
├── data/           SEC EDGAR, FRED, Damodaran, price providers, Bloomberg, peer suggestions
├── inputs/         input workbooks: template, worked example, reader and its checks
├── restatement/    raw facts -> bank-format statements, LTM, analyst adjustments
├── model/          default assumptions, settings, config and scenarios, projection
├── valuation/      DCF, comparables, precedents, LBO, sensitivities, Monte Carlo, merger
├── excel/          workbook and formulas, themes, and a spreadsheet engine that computes them
├── checks/         verifications and Python / Excel reconciliation
├── web/            the interface: local server and page (blocks, charts, live workbook)
├── app/            the previous interface (Streamlit)
├── engine.py       assembly, in pure Python
└── cli.py          command line
tests/              139 tests, no network
examples/           recorded data, Mattel adjustments and config, input workbooks, workbooks produced
scripts/publish.sh  publishes the local changes to GitHub in one command
```

The reliability principle: the model exists three times. The Python engine computes every figure; the workbook recomputes them with its formulas in LibreOffice; Talanton's own spreadsheet engine recomputes the same formulas for the interface. The tests require the three to agree, including after changing about thirty assumptions, with eight projected years, with options in the money, and on the input-file example.

```zsh
pytest
```

## Methods, in short

- **Last twelve months (LTM)**: last fiscal year + current year to date - same period one year earlier.
- **Adjusted EBITDA**: operating income + D&A + asset impairments + analyst adjustments.
- **Projections**: revenue = volume x price. Prices follow expected inflation; volume carries the rest of the growth, from the pace of the last twelve months to 2% in the last year. Costs are split into a variable part (a % of revenue) and fixed costs growing with inflation (their share is measured by a regression of costs on revenue when the published years allow it, 30% otherwise), so the margin is a result: it widens when revenue outgrows fixed costs (operating leverage). Year one reproduces LTM EBITDA. A revenue growth or a margin given directly (guidance, scenario) is translated into these drivers.
- **Cost of capital**: CAPM. Risk-free rate from FRED. Beta from a regression with Blume's adjustment, or, when its R² is below 0.15, the sector's unlevered beta re-levered at the company's own debt/equity. Sector references come from Damodaran's tables for the region you choose (US, Europe, Japan, emerging markets, global...).
- **Currencies**: each company of an input workbook is typed in its own currency and converted to the reporting currency: income statement and cash flows at the average rate, balance sheet, share price and deal values at the closing rate.
- **DCF**: free cash flows discounted at the WACC, mid-year convention, first year prorated, terminal value by perpetual growth and by exit multiple. Perpetual growth uses the value-driver formula: cash flow = NOPAT x (1 + g) x (1 - g / RONIC), where RONIC, the return on new investment, is the WACC plus a spread (2 points by default, 0 for the most prudent case).
- **Taxes**: losses are carried forward and offset at most 80% (US) or 50% (IFRS files, French rule) of a year's profit. In the LBO, interest is deductible up to 30% of EBITDA and the excess is carried forward.
- **Comparables**: EV/Revenue, EV/EBITDA, EV/EBIT, P/E on LTM figures; negative multiples and those above 40x are excluded.
- **Precedent transactions**: EV/Revenue and EV/EBITDA paid in past deals (entered in an input workbook), applied to the target's LTM figures. Their multiples include a control premium.
- **Leases**: under IFRS 16 rents are out of EBITDA, so lease liabilities count as debt; under US GAAP they stay out of net debt unless you include them.
- **Dilution**: treasury stock method for options, for the target and its comparables, at the share price for the DCF and at the offer price in the LBO.
- **LBO**: buyout at a premium at the end of the current fiscal year; a senior tranche (SOFR + single-B spread by default) repaid by amortisation and cash sweep, an optional subordinated tranche with cash and PIK interest, a revolving credit facility drawn only when cash runs short (commitment fee on the undrawn part); transaction fees expensed, financing fees capitalised and amortised (tax-deductible); sale at the end of the plan at the entry multiple; a management incentive plan takes a share of the gain above a hurdle, and the fund's IRR is net of it. The maximum price for a target IRR still comes from an exact formula. A second IRR assumes a resale without control premium, and the fund's gain is split between EBITDA growth, multiple, debt repaid, fees and management plan.
- **Monte Carlo**: correlated normal shocks (Cholesky) on volume growth, margin, WACC and perpetual growth: by default strong demand comes with a better margin (+0.5) and a higher WACC with higher expected growth (+0.3). Standard deviations and correlations are your inputs.
- **Merger**: pro forma EPS on LTM earnings, with stock and debt financing and pre-tax synergies; purchase price allocation (existing goodwill written off, a share of the excess price allocated to intangibles and amortised, deferred tax, new goodwill); reported and cash EPS; in the workbook as its own sheet.

## Known limits of version 0.5

- Banks, insurers and real-estate companies are not covered (their accounts do not fit the model).
- Peer suggestions come from coarse SEC industry codes and include micro-caps. Precedent transactions must be typed in: no free source publishes deal data.
- Volume and price are growth rates, not units and unit prices: a real driver model (stores x sales per store, subscribers x ARPU) is the next step.
- The fixed share of costs is a regression on five points at best, blurred by inflation, and a 30% convention when revenue is too flat (Mattel): compare it with the company's cost notes.
- The return on new investment after the plan is an assumption, not an estimate. Opening tax losses are not read from the accounts, and the interest cap applies to the LBO only.
- Multiples are on last-twelve-month figures: no forward multiples, because no free source gives consensus estimates.
- Options are valued at one average strike; the merger works on last-twelve-month earnings, without integration costs.
- Only US companies can be loaded online (SEC data); other companies go through an input workbook.
- What the development environment could not run, and `talanton doctor` checks on your computer: the SEC, Yahoo, FRED and Damodaran downloads (the Europe tables in particular), Microsoft Excel itself (the workbook passes static Excel-compatibility checks and LibreOffice's recalculation), a real Bloomberg Terminal (the provider is tested against a stand-in that follows the Desktop API), the `--window` mode.

## Credits and disclaimer

Sector data: Aswath Damodaran, NYU Stern (https://pages.stern.nyu.edu/~adamodar/). Rates: Federal Reserve Bank of St. Louis (FRED). Accounts: US Securities and Exchange Commission (EDGAR). Free market data is meant for personal use and carries no quality guarantee.

Educational project. Nothing produced by Talanton is investment advice, a forecast or a recommendation.

## Author and licence

Designed and developed by **Adam Amri**, sole author. Released under the [MIT licence](LICENSE), copyright (c) 2026 Adam Amri.

Third-party components keep their own licences. Interface: GridStack (MIT) for the blocks, Plotly (MIT) for the charts, IBM Plex fonts (SIL Open Font License).
