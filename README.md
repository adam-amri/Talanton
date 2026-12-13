# Talanton

From a ticker, or from an Excel file of accounts, to an M&A / LBO valuation model in Excel with live formulas, and an interface where every block of the model can be moved, resized and edited.

## Why Talanton

I built Talanton after my first internship in corporate banking at Société Générale, where I spent two months working alongside the M&A teams. I saw how a valuation is built in practice: restating the published accounts, projecting the statements, running a DCF and comparables, then testing a leveraged buyout. Each step lives in an Excel file that someone assembles by hand, and the reasoning behind a figure is often hard to trace afterwards.

I wanted to see whether that workflow could be made transparent and reproducible. Talanton starts from a ticker, fetches the public filings, puts them in bank format, and writes a workbook in which every figure is a live formula. Every assumption is visible, comes with a reason, and can be changed. The model also exists twice, in Python and in Excel, and the tests require both to agree, so the numbers can be trusted before they are debated.

It is a learning project at the crossroads of corporate finance and programming, not a replacement for an analyst's judgment: the defaults are mechanical, and the analyst's work starts where they end.

Talanton fetches the published accounts of a listed company (or reads the ones you typed in an input workbook), puts them in bank format, projects its three financial statements, values it by DCF, trading comparables and precedent transactions, simulates its buyout by a fund (LBO), then writes everything into an Excel workbook where every figure is a formula: change one assumption and the model recalculates.

The name comes from the Greek τάλαντον: the talent, both a unit of weight and a unit of money. To value is to weigh.

> Version 0.3. Educational project: nothing Talanton produces is investment advice.

![The interface: key figures, valuation range, assumptions](docs/app_overview.png)

## What you get

Two examples ship with the repository and open in the interface with no network.

**Mattel (MAT)**, real SEC data recorded on 9 November 2026, accounts to 30 September 2026:

```
MATTEL INC /DE/ (MAT), share price $15.59, enterprise value $6,245m
  DCF, perpetual growth : $ 23.61 per share (WACC 7.50%, beta 1.03)
  DCF, exit multiple    : $ 25.06 per share
  Comps, median EV/EBITDA: $ 18.60 per share
  LBO at a 30% premium: IRR 15.6%, MOIC 2.07x
  Maximum price for a fund targeting a 20% IRR: $14.56 per share

  Scenario        DCF growth   DCF multiple   LBO IRR   Max price
  base                23.61          25.06     15.6%       14.56
  bull                28.00          29.29     21.1%       22.20
  bear                19.57          21.15      9.7%        9.75
  mezzanine           23.61          25.06     16.1%       15.87

Reconciliation: 922 formulas recalculated without error, Excel = Python on 23 key figures.
```

Reading it: the maximum price a fund can pay for a 20% return ($14.56) is below the share price, so a buyout does not work at today's market conditions, while the DCF sits well above the price. The defaults behind that DCF are mechanical: the analyst's work starts on the Assumptions sheet.

**Aurore Plein Air (AUR)**, a fictional French outdoor-equipment company with four fictional peers and six fictional deals, typed in an input workbook (`examples/inputs/talanton_example.xlsx`). Every figure is invented, in euros, under IFRS. It is a deliberately rosy case, with fast growth, rising margins and falling debt, made to show what an input file looks like.

The workbooks produced are in `examples/output/`. Each has nine sheets:

| Sheet | Content |
|---|---|
| Summary | Value per share by method (football field), LBO outcome, checks, data sources |
| Assumptions | Every editable cell, in blue on a coloured fill, with the reason for each proposed value |
| Historical | Five restated fiscal years and the last twelve months, with the source of each line |
| Projections | Income statement, cash flows and balance sheet over six to ten fiscal years |
| DCF | Free cash flows, two terminal values, bridge to value per share |
| Comps | Peer multiples, statistics, sector reference, implied value; precedent transactions when there are any |
| LBO | Price, sources and uses, two-tranche debt schedule, IRR, maximum price for a target IRR |
| Sensitivities | Four cross tables, in formulas |
| Checks | Consistency of the model, points of judgment, reconciliation with the Python engine |

Colour conventions: blue for a hard-coded figure, black for a formula, green for a link to another sheet.

## Installation

Python 3.11 or later. On macOS, the system's Python is 3.9: install a recent one first (`brew install python@3.12`).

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

- **Blocks.** Every view is a block: key figures, valuation range, assumptions, the workbook, cost of capital, value bridge, sensitivity tables, comparables, precedents, LBO returns, sources and uses, debt paydown, debt schedule, scenarios, Monte Carlo, merger, checks, data sources, the reason for every assumption. Drag a block by its title, resize it from its bottom-right corner, remove or duplicate it from its menu.
- **Your own blocks.** Add as many as you want from *Add block*: a single figure of your choice, a custom chart (pick the series), a notes block for your thesis. Organise them in pages (double-click a page name to rename it). The layout is kept in the browser and can be exported and imported.
- **The workbook, live.** The *Workbook* block shows the Excel model itself, computed by Talanton's own spreadsheet engine, with Excel's formats and colours. Click a cell to see its formula. Edit a blue assumption and every block recalculates. Edit any other cell to test an idea: the change is marked and goes into the exported workbook.
- **Sliders and settings.** Growth, margin, cost of capital, LBO structure, projected years, beta method, sector, workbook colours. Double-click a label to reset it.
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
tests/              121 tests, no network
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
- **Projections**: year one starts from the pace and margin of the last twelve months, then converges to 2% growth and the three-year average margin.
- **Cost of capital**: CAPM. Risk-free rate from FRED. Beta from a regression with Blume's adjustment, or, when its R² is below 0.15, the sector's unlevered beta re-levered at the company's own debt/equity.
- **DCF**: free cash flows discounted at the WACC, mid-year convention, first year prorated, terminal value by perpetual growth and by exit multiple.
- **Comparables**: EV/Revenue, EV/EBITDA, EV/EBIT, P/E on LTM figures; negative multiples and those above 40x are excluded.
- **Precedent transactions**: EV/Revenue and EV/EBITDA paid in past deals (entered in an input workbook), applied to the target's LTM figures. Their multiples include a control premium.
- **Leases**: under IFRS 16 rents are out of EBITDA, so lease liabilities count as debt; under US GAAP they stay out of net debt unless you include them.
- **Dilution**: treasury stock method for options, at the share price for the DCF and at the offer price in the LBO.
- **LBO**: buyout at a premium at the end of the current fiscal year; a senior tranche (SOFR + single-B spread by default) repaid by amortisation and cash sweep, an optional subordinated tranche with cash and PIK interest; sale at the end of the plan at the entry multiple. The maximum price for a target IRR comes from an exact formula.
- **Monte Carlo**: independent normal shocks on growth, margin, WACC and perpetual growth; the standard deviations are your inputs.
- **Merger**: pro forma EPS on LTM earnings, with stock and debt financing and pre-tax synergies.

## Known limits of version 0.3

- No exchange-rate conversion: every company of an input workbook must report in the same currency.
- Banks, insurers and real-estate companies are not covered (their accounts do not fit the model).
- Peer suggestions come from coarse SEC industry codes and include micro-caps. Precedent transactions must be typed in: no free source publishes deal data.
- The merger model has no purchase price allocation, and exists in the interface and the command line, not in the workbook.
- LBO fees are expensed, there is no management package nor revolving credit, and options are valued at one average strike.
- Sector references are Damodaran's US tables, also for European companies.
- Not verified from this development environment, which has no direct internet access:
  - the online download code runs only against a simulated network in the tests; the example data was read from the same sources (SEC, FRED, Yahoo, Damodaran) through a browser;
  - the Alpha Vantage, Finnhub and Bloomberg providers were written from their documentation and never run against the real services;
  - the workbook was recalculated with LibreOffice, not with Microsoft Excel;
  - the `--window` mode (pywebview) was not run.

## Credits and disclaimer

Sector data: Aswath Damodaran, NYU Stern (https://pages.stern.nyu.edu/~adamodar/). Rates: Federal Reserve Bank of St. Louis (FRED). Accounts: US Securities and Exchange Commission (EDGAR). Free market data is meant for personal use and carries no quality guarantee.

Educational project. Nothing produced by Talanton is investment advice, a forecast or a recommendation.

Interface: GridStack (MIT) for the blocks, Plotly (MIT) for the charts, IBM Plex and Newsreader fonts (SIL Open Font License).
