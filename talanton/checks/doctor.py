"""`talanton doctor`: checks the installation and every data source, on your own computer.

Some things cannot be tested from a build server: the network access to the
SEC, Yahoo, FRED and Damodaran, a Bloomberg Terminal, the window mode, the
Python version of your machine. This command runs each one for real, with a
throw-away cache, and prints one line per check. Send the output when
something fails: it says what to fix.
"""

from __future__ import annotations

import importlib
import platform
import sys
import tempfile
import time
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from .. import __version__

OK, FAIL, WARN, SKIP = "OK", "FAIL", "WARN", "SKIP"
MIN_PYTHON = (3, 11)


@dataclass
class Check:
    status: str
    name: str
    detail: str
    fix: str = ""


def _timed(fn):
    start = time.perf_counter()
    out = fn()
    return out, time.perf_counter() - start


def _python() -> Check:
    v = sys.version_info
    where = sys.executable
    if (v.major, v.minor) < MIN_PYTHON:
        return Check(FAIL, "Python", f"{platform.python_version()} at {where}",
                     "Talanton needs Python 3.11 or later. On a Mac: brew install python@3.12, then recreate the "
                     "environment with scripts/setup.sh.")
    in_venv = sys.prefix != getattr(sys, "base_prefix", sys.prefix)
    return Check(OK if in_venv else WARN, "Python", f"{platform.python_version()} at {where}",
                 "" if in_venv else "Not in a virtual environment: run scripts/setup.sh to create .venv.")


def _packages() -> list[Check]:
    wanted = (("openpyxl", "the Excel workbook", True), ("requests", "online data", True),
              ("plotly", "charts of the app", True), ("xlrd", "Damodaran's regional tables", False),
              ("webview", "window mode (pywebview)", False), ("blpapi", "Bloomberg Terminal", False),
              ("streamlit", "classic interface", False))
    out = []
    for module, purpose, needed in wanted:
        try:
            mod = importlib.import_module(module)
            out.append(Check(OK, f"Package {module}", f"{getattr(mod, '__version__', 'installed')} ({purpose})"))
        except Exception:
            extra = {"requests": "market", "plotly": "app", "xlrd": "market", "webview": "window",
                     "streamlit": "classic"}.get(module, "")
            fix = (f'pip install -e ".[{extra}]"' if extra else f"pip install {module}") if module != "blpapi" else \
                "Only with a Bloomberg Terminal: pip install blpapi (see Bloomberg's API Library page)."
            out.append(Check(FAIL if needed else SKIP, f"Package {module}", f"not installed ({purpose})", fix))
    return out


def _engine(tmp: Path) -> list[Check]:
    from openpyxl import load_workbook

    from ..engine import compute
    from ..excel.workbook import build_workbook
    from ..inputs import read_input_file, write_template
    from .excel_compat import check_workbook
    from .recalc import find_libreoffice, recalculate, reconcile

    out = []
    try:
        example = write_template(tmp / "example.xlsx", example=True)
        res, seconds = _timed(lambda: compute(read_input_file(example).inputs))
        out.append(Check(OK, "Engine", f"worked example valued in {seconds:.1f} s: DCF {res.dcf.share_gordon:.2f} per share"))
        wb, registry = build_workbook(res, date.today())
        file = Path("output") / "doctor_AUR_model.xlsx"           # kept, to be opened in Excel (output/ is git-ignored)
        file.parent.mkdir(exist_ok=True)
        wb.save(file)
        problems = check_workbook(load_workbook(file))
        out.append(Check(OK if not problems else FAIL, "Excel compatibility",
                         "functions, prefixes and limits all accepted by Microsoft Excel" if not problems
                         else "; ".join(problems[:3]), "" if not problems else "Report this: it is a Talanton bug."))
        if find_libreoffice():
            if recalculate(file):
                rec = reconcile(file, registry, res.checkpoints())
                out.append(Check(OK if not rec.gaps and not rec.formula_errors else FAIL, "Excel = Python",
                                 f"{rec.n_formulas} formulas recomputed by LibreOffice, {len(rec.gaps)} gap(s)"))
        else:
            out.append(Check(SKIP, "Excel = Python", "LibreOffice not found: the Checks sheet does it when Excel opens the file",
                             "Optional: brew install --cask libreoffice"))
        out.append(Check(WARN, "Microsoft Excel", f"open {file.resolve()} in Excel once: the Checks sheet must say OK",
                         "Nothing to install: this is the one check only you can do."))
    except Exception as exc:                                   # pragma: no cover - reported, not raised
        out.append(Check(FAIL, "Engine", f"{exc.__class__.__name__}: {exc}", "Report this with the full output."))
    return out


def _online(tmp: Path) -> list[Check]:
    from .. import config
    from ..data import EdgarClient, FredClient
    from ..data import damodaran
    from ..data.market import YahooProvider

    out = []

    def run(name: str, fn, fix: str = ""):
        try:
            detail, seconds = _timed(fn)
            out.append(Check(OK, name, f"{detail} ({seconds:.1f} s)"))
        except Exception as exc:
            out.append(Check(FAIL, name, f"{exc.__class__.__name__}: {exc}"[:220], fix))

    contact_set = any(v.name == "TALANTON_CONTACT" and ok for v, ok in config.status())
    if not contact_set:
        out.append(Check(FAIL, "SEC EDGAR", "TALANTON_CONTACT is not set",
                         'The SEC asks for a contact: add TALANTON_CONTACT="First Last your@email" to .env'))
    else:
        edgar = EdgarClient(tmp, offline=False)
        run("SEC EDGAR", lambda: f"{len(edgar.facts('MAT').get('facts', {}).get('us-gaap', {}))} accounting lines for Mattel",
            "Check your connection; the SEC limits requests to 10 per second.")
    yahoo = YahooProvider()
    run("Yahoo Finance, price", lambda: f"MAT {yahoo.quote('MAT').price:.2f}",
        "Yahoo sometimes blocks automated requests: retry later, or set ALPHAVANTAGE_API_KEY / FINNHUB_API_KEY.")
    run("Yahoo Finance, history", lambda: f"{len(yahoo.monthly('MAT'))} monthly prices for the beta")
    fred = FredClient(tmp, offline=False)
    run("FRED (rates)", lambda: f"10-year Treasury {fred.latest('DGS10').fraction:.2%}",
        "FRED is free; a FRED_API_KEY makes it more reliable.")
    run("Damodaran, US sectors", lambda: f"{len(damodaran.refresh(tmp, 'US'))} industries")
    run("Damodaran, Europe sectors", lambda: f"{len(damodaran.refresh(tmp, 'Europe'))} industries",
        'Needs xlrd (pip install -e ".[market]"). If the columns changed, report the error.')
    return out


def _bloomberg() -> Check:
    try:
        import blpapi  # noqa: F401
    except Exception:
        return Check(SKIP, "Bloomberg Terminal", "blpapi not installed: only needed on a Terminal")
    from ..data.bloomberg import BloombergProvider

    try:
        q = BloombergProvider().quote("MAT")
        return Check(OK, "Bloomberg Terminal", f"MAT US Equity {q.price:.2f} ({q.source})")
    except Exception as exc:
        return Check(FAIL, "Bloomberg Terminal", f"{exc.__class__.__name__}: {exc}"[:220],
                     "The Terminal must be running and logged in on this computer (Desktop API on localhost:8194).")


def _window() -> Check:
    try:
        import webview
    except Exception:
        return Check(SKIP, "Window mode", "pywebview not installed: the app opens in the browser",
                     'Optional: pip install -e ".[window]", then talanton app --window')
    return Check(OK, "Window mode", f"pywebview {getattr(webview, '__version__', '')} importable: try talanton app --window")


def run_doctor(online: bool = True) -> list[Check]:
    with tempfile.TemporaryDirectory() as d:
        tmp = Path(d)
        checks = [Check(OK, "Talanton", f"version {__version__}, {platform.system()} {platform.machine()}"), _python()]
        checks += _packages()
        checks += _engine(tmp)
        checks += _online(tmp) if online else [Check(SKIP, "Online sources", "skipped (--offline)")]
        checks += [_bloomberg(), _window()]
    return checks


def print_report(checks: list[Check]) -> int:
    width = max(len(c.name) for c in checks)
    for c in checks:
        print(f"  [{c.status:<4}] {c.name:<{width}}  {c.detail}")
        if c.fix and c.status in (FAIL, WARN):
            print(f"  {'':6} {'':<{width}}  -> {c.fix}")
    fails = sum(c.status == FAIL for c in checks)
    print()
    print("Everything works." if not fails else f"{fails} check(s) failed: the lines marked FAIL say what to do.")
    return 1 if fails else 0
