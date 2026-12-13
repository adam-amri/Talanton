"""Sector references published by Aswath Damodaran (NYU Stern): betas and EV multiples.

A snapshot of the US tables ships with Talanton (`reference/damodaran_us.csv`),
so the sector cross-checks work offline. `refresh` downloads the current HTML
tables and stores them in the cache, which then takes precedence. Damodaran
updates these tables once a year, in January.

Damodaran publishes the same industries for other regions (Europe, Japan,
emerging markets, global...) as Excel files. `refresh(cache, region)`
downloads them; until then a non-US region falls back on the US table, and
the source text says so.

Used for two things:
  - a sector beta, re-levered at the company's own debt/equity ratio, when the
    regression beta is unreliable;
  - a sector EV/EBITDA, shown next to the comparables as a sanity check.
"""

from __future__ import annotations

import csv
import re
from dataclasses import dataclass
from html.parser import HTMLParser
from pathlib import Path

from .base import DataError, http_get

URL_BETAS = "https://pages.stern.nyu.edu/~adamodar/New_Home_Page/datafile/Betas.html"
URL_MULTIPLES = "https://pages.stern.nyu.edu/~adamodar/New_Home_Page/datafile/vebitda.html"
URL_REGIONAL = "https://pages.stern.nyu.edu/~adamodar/pc/datasets/{table}{suffix}.xls"
REGIONS = {"US": "", "Europe": "Europe", "Japan": "Japan", "Emerging": "emerg", "Global": "Global",
           "China": "China", "India": "India"}
BUNDLED = Path(__file__).parent / "reference" / "damodaran_us.csv"
BUNDLED_AS_OF = "January 2026"
COLUMNS = ("industry", "firms", "beta", "debt_to_equity", "effective_tax_rate", "unlevered_beta",
           "cash_to_firm_value", "unlevered_beta_cash_corrected", "ev_ebitda", "ev_ebit")

# SIC code (or prefix) -> Damodaran industry. Best-effort and deliberately short:
# when a code is missing, choose the industry yourself (`industry = "..."` in the config).
SIC_TO_INDUSTRY = {
    "1311": "Oil/Gas (Production and Exploration)", "1531": "Homebuilding", "2086": "Beverage (Soft)",
    "2082": "Beverage (Alcoholic)", "2111": "Tobacco", "20": "Food Processing", "23": "Apparel",
    "26": "Paper/Forest Products", "2711": "Publishing & Newspapers", "2721": "Publishing & Newspapers",
    "2731": "Publishing & Newspapers", "2834": "Drugs (Pharmaceutical)", "2836": "Drugs (Biotechnology)",
    "284": "Household Products", "2911": "Oil/Gas (Integrated)", "3021": "Shoe", "314": "Shoe",
    "3312": "Steel", "3571": "Computers/Peripherals", "3572": "Computers/Peripherals",
    "3674": "Semiconductor", "3711": "Auto & Truck", "3714": "Auto Parts", "372": "Aerospace/Defense",
    "376": "Aerospace/Defense", "3841": "Healthcare Products", "3845": "Healthcare Products",
    "394": "Recreation", "4011": "Transportation (Railroads)", "4213": "Trucking", "4512": "Air Transport",
    "4812": "Telecom (Wireless)", "4813": "Telecom. Services", "4833": "Broadcasting", "4841": "Cable TV",
    "4941": "Utility (Water)", "5211": "Retail (Building Supply)", "5311": "Retail (General)",
    "5331": "Retail (General)", "5411": "Retail (Grocery and Food)", "5812": "Restaurant/Dining",
    "7011": "Hotel/Gaming", "7311": "Advertising", "7372": "Software (System & Application)",
    "7812": "Entertainment", "8062": "Hospitals/Healthcare Facilities", "82": "Education",
}


@dataclass(frozen=True)
class Industry:
    name: str
    firms: int
    beta: float | None
    debt_to_equity: float | None
    effective_tax_rate: float | None
    unlevered_beta: float | None
    cash_to_firm_value: float | None
    unlevered_beta_cash_corrected: float | None
    ev_ebitda: float | None
    ev_ebit: float | None
    as_of: str = BUNDLED_AS_OF
    region: str = "US"
    fallback_from: str = ""          # region asked for, when the US table stands in for it

    @property
    def source(self) -> str:
        text = (f"A. Damodaran (NYU Stern), {self.region} industry '{self.name}', {self.firms} firms, "
                f"data as of {self.as_of}")
        if self.fallback_from:
            text += (f" (the {self.fallback_from} table is not downloaded yet: run "
                     f"`talanton industries --refresh --region {self.fallback_from}`)")
        return text


def relever(unlevered_beta: float, debt_to_equity: float, tax_rate: float) -> float:
    """Hamada: levered beta = unlevered beta x (1 + (1 - tax) x D/E)."""
    return unlevered_beta * (1 + (1 - tax_rate) * max(0.0, debt_to_equity))


def _number(text: str) -> float | None:
    text = text.strip()
    return float(text) if text else None


def normalize_region(region: str | None) -> str:
    if not region:
        return "US"
    for name in REGIONS:
        if name.lower() == str(region).strip().lower() or REGIONS[name].lower() == str(region).strip().lower():
            return name
    raise ValueError(f"Unknown region {region!r}. Known: {', '.join(REGIONS)}.")


def _read_csv(file: Path, region: str = "US", fallback_from: str = "") -> dict[str, Industry]:
    lines = file.read_text(encoding="utf-8").splitlines()
    as_of = BUNDLED_AS_OF
    for line in lines:
        match = re.search(r"as of ([A-Z][a-z]+ \d{4})", line) if line.startswith("#") else None
        if match:
            as_of = match.group(1)
    table: dict[str, Industry] = {}
    for row in csv.DictReader(line for line in lines if not line.startswith("#")):
        table[row["industry"]] = Industry(
            row["industry"], int(float(row["firms"])), *(_number(row[c]) for c in COLUMNS[2:]), as_of=as_of,
            region=region, fallback_from=fallback_from)
    return table


def _cache_file(cache: Path, region: str) -> Path:
    return Path(cache) / "damodaran" / f"damodaran_{region.lower()}.csv"


def load_industries(cache: Path | None = None, region: str | None = "US") -> dict[str, Industry]:
    """Industry table of a region: the refreshed copy in the cache if there is one, else the bundled US snapshot."""
    region = normalize_region(region)
    refreshed = _cache_file(cache, region) if cache else None
    if refreshed and refreshed.exists():
        return _read_csv(refreshed, region)
    if region != "US":
        us = _cache_file(cache, "US") if cache else None
        return _read_csv(us if us and us.exists() else BUNDLED, "US", fallback_from=region)
    return _read_csv(BUNDLED)


def industry_for_sic(sic: str, table: dict[str, Industry]) -> Industry | None:
    """Longest matching SIC prefix wins (four digits, then three, then two)."""
    for length in (4, 3, 2):
        name = SIC_TO_INDUSTRY.get(sic[:length]) if len(sic) >= length else None
        if name and name in table:
            return table[name]
    return None


# -- online refresh -----------------------------------------------------------
class _Table(HTMLParser):
    """Collects the rows of every table of a page as lists of cell texts."""

    def __init__(self):
        super().__init__()
        self.rows: list[list[str]] = []
        self._row: list[str] | None = None
        self._cell: list[str] | None = None

    def handle_starttag(self, tag, attrs):
        if tag == "tr":
            self._row = []
        elif tag in ("td", "th") and self._row is not None:
            self._cell = []

    def handle_endtag(self, tag):
        if tag in ("td", "th") and self._cell is not None and self._row is not None:
            self._row.append(" ".join("".join(self._cell).split()))
            self._cell = None
        elif tag == "tr" and self._row is not None:
            self.rows.append(self._row)
            self._row = None

    def handle_data(self, data):
        if self._cell is not None:
            self._cell.append(data)


def parse_page(text: str) -> tuple[list[str], list[list[str]], str]:
    """Returns (header row, data rows, "as of" text) of a Damodaran HTML table."""
    parser = _Table()
    parser.feed(text)
    start = next((i for i, r in enumerate(parser.rows) if r and r[0] == "Industry Name"), None)
    if start is None:
        raise DataError("Damodaran page: table header 'Industry Name' not found (layout changed?).")
    match = re.search(r"as of\s+([A-Z][a-z]+\s+\d{4})", " ".join(text.split()))
    data = [r for r in parser.rows[start + 1:] if r and r[0]]
    return parser.rows[start], data, " ".join(match.group(1).split()) if match else "unknown date"


def _ratio(text: str) -> str:
    text = text.strip()
    if text in ("", "NA"):
        return ""
    return f"{float(text.rstrip('%')) / 100:.4f}" if text.endswith("%") else text


def parse_workbook(content: bytes) -> tuple[list[str], list[list[str]], str]:
    """Header row, data rows and "as of" text of a Damodaran Excel file (.xls, or .xlsx)."""
    rows: list[list] = []
    try:
        import xlrd

        book = xlrd.open_workbook(file_contents=content)
        for sheet in book.sheets():
            rows += [[sheet.cell_value(r, c) for c in range(sheet.ncols)] for r in range(sheet.nrows)]
    except ImportError as exc:
        raise DataError("Reading Damodaran's regional files needs the xlrd package: pip install xlrd.") from exc
    except Exception:                                     # not an .xls: try .xlsx
        import io

        from openpyxl import load_workbook
        wb = load_workbook(io.BytesIO(content), read_only=True, data_only=True)
        for ws in wb.worksheets:
            rows += [list(r) for r in ws.iter_rows(values_only=True)]
    text = lambda v: "" if v is None else (f"{v:g}" if isinstance(v, float) else str(v)).strip()   # noqa: E731
    rows = [[text(v) for v in r] for r in rows]
    start = next((i for i, r in enumerate(rows) if r and r[0] == "Industry Name"), None)
    if start is None:
        raise DataError("Damodaran file: table header 'Industry Name' not found (layout changed?).")
    match = re.search(r"([A-Z][a-z]+ \d{4})", " ".join(" ".join(r) for r in rows[:start]))
    data = [r for r in rows[start + 1:] if r and r[0] and not r[0].lower().startswith("total")]
    return rows[start], data, match.group(1) if match else "unknown date"


def _merge(head_b, rows_b, head_m, rows_m, as_of: str, region: str, cache: Path) -> dict[str, Industry]:
    """Joins the beta table and the multiples table by industry and stores the result in the cache."""
    clean = lambda h: [" ".join(x.split()).lower() for x in h]       # noqa: E731
    hb, hm = clean(head_b), clean(head_m)
    wanted = {"beta": "beta", "debt_to_equity": "d/e ratio", "effective_tax_rate": "effective tax rate",
              "unlevered_beta": "unlevered beta", "cash_to_firm_value": "cash/firm value",
              "unlevered_beta_cash_corrected": "unlevered beta corrected for cash"}
    try:
        at = {k: hb.index(v) for k, v in wanted.items()}
        firms_at = hb.index("number of firms")
        ev_ebitda_at, ev_ebit_at = hm.index("ev/ebitda"), hm.index("ev/ebit")   # first block: positive EBITDA
    except ValueError as exc:
        raise DataError(f"Damodaran table: expected column missing ({exc}).") from exc
    multiples = {r[0]: r for r in rows_m}
    file = _cache_file(cache, region)
    file.parent.mkdir(parents=True, exist_ok=True)
    with file.open("w", newline="", encoding="utf-8") as f:
        f.write(f"# Source: Aswath Damodaran (NYU Stern), {region} sector tables. Data as of {as_of}.\n")
        writer = csv.writer(f)
        writer.writerow(COLUMNS)
        for r in rows_b:
            m = multiples.get(r[0], [])
            writer.writerow([r[0], r[firms_at]] + [_ratio(r[at[c]]) for c in COLUMNS[2:8]]
                            + [_ratio(m[ev_ebitda_at]) if len(m) > ev_ebitda_at else "",
                               _ratio(m[ev_ebit_at]) if len(m) > ev_ebit_at else ""])
    return _read_csv(file, region)


def refresh(cache: Path, region: str | None = "US") -> dict[str, Industry]:
    """Downloads both tables of a region, merges them by industry and stores the result in the cache."""
    region = normalize_region(region)
    headers = {"User-Agent": "Mozilla/5.0 (Talanton, educational use)"}
    if region != "US":
        parsed = {}
        for table in ("beta", "vebitda"):
            url = URL_REGIONAL.format(table=table, suffix=REGIONS[region])
            parsed[table] = parse_workbook(http_get(url, headers=headers, what=f"Damodaran {region} ({table})").content)
        (head_b, rows_b, as_of), (head_m, rows_m, _) = parsed["beta"], parsed["vebitda"]
        return _merge(head_b, rows_b, head_m, rows_m, as_of, region, cache)
    pages = {}
    for key, url in (("betas", URL_BETAS), ("multiples", URL_MULTIPLES)):
        raw = http_get(url, headers=headers, what=f"Damodaran ({key})").content
        pages[key] = parse_page(raw.decode("cp1252", errors="replace"))
    head_b, rows_b, as_of = pages["betas"]
    head_m, rows_m, _ = pages["multiples"]
    return _merge(head_b, rows_b, head_m, rows_m, as_of, "US", cache)
