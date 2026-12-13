"""The local server of the interface: `talanton app`.

A small HTTP server from the standard library. It serves the page and answers
the page's requests: compute a model, show a sheet of the workbook, read a
dropped input file, export the workbook. Nothing leaves the computer except the
data downloads you ask for (SEC, FRED, prices).
"""

from __future__ import annotations

import io
import json
import mimetypes
import os
import secrets
import threading
import webbrowser
from collections import OrderedDict
from datetime import date
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from .. import __version__, config
from ..data import DataError, EdgarClient, load_industries, suggest_peers
from ..data.damodaran import REGIONS
from ..engine import BASE, Inputs, collect, compute, compute_scenarios
from ..excel import build_workbook
from ..excel.evaluator import SpreadsheetModel, parse_ref
from ..excel.styles import THEMES
from ..inputs import InputFileError, read_input_file, write_template
from ..model import ModelConfig, Settings, load_config
from ..restatement import RestatementError
from .payload import build_payload, merger_choice
from .sheets import sheet_grid

STATIC = Path(__file__).parent / "static"
ROOT = Path(__file__).resolve().parents[2]
EXAMPLES = ROOT / "examples"
MAX_UPLOAD = 20 * 1024 * 1024
FAILURES = (DataError, RestatementError, ValueError, InputFileError, ZeroDivisionError, KeyError)


class Source:
    def __init__(self, sid: str, label: str, kind: str, inputs: Inputs, config: ModelConfig, detail: str = ""):
        self.id, self.label, self.kind, self.inputs, self.config, self.detail = sid, label, kind, inputs, config, detail
        self.warnings: list[str] = []


class State:
    """Everything the server keeps in memory: loaded sources and the last computed models."""

    def __init__(self, cache: Path):
        self.cache = cache
        self.lock = threading.RLock()
        self.sources: dict[str, Source] = {}
        self.models: OrderedDict[str, dict] = OrderedDict()
        self._examples()

    def _examples(self) -> None:
        if (EXAMPLES / "cache").exists():
            try:
                cfg = load_config(EXAMPLES / "configs" / "MAT.toml")
                inputs = collect("MAT", ["HAS", "FNKO", "JAKK", "YETI", "GOLF"], EXAMPLES / "cache", True,
                                 EXAMPLES / "adjustments" / "MAT.toml", cfg.settings, log=lambda *a: None)
                self.sources["example:MAT"] = Source("example:MAT", "Mattel", "SEC data recorded on 9 Nov. 2026",
                                                     inputs, cfg, "MAT with HAS, FNKO, JAKK, YETI, GOLF")
            except FAILURES:
                pass
        path = self.cache / "_example_input.xlsx"
        path.parent.mkdir(parents=True, exist_ok=True)
        write_template(path, example=True)
        data = path.read_bytes()
        loaded = read_input_file(data, "talanton_example.xlsx", self.cache)
        self.sources["example:AUR"] = Source("example:AUR", loaded.inputs.target.name, "Fictional, from an input file",
                                             loaded.inputs, ModelConfig(scenarios=loaded.scenarios),
                                             "5 invented companies, 6 invented deals")

    def add_file(self, data: bytes, name: str) -> Source:
        loaded = read_input_file(data, name, self.cache)
        sid = f"file:{secrets.token_hex(4)}"
        src = Source(sid, loaded.inputs.target.name, f"Input file {name}", loaded.inputs,
                     ModelConfig(scenarios=loaded.scenarios), f"{len(loaded.inputs.peers)} peer(s)")
        src.warnings = loaded.warnings
        with self.lock:
            self.sources[sid] = src
        return src

    def add_live(self, ticker: str, peers: list[str]) -> Source:
        inputs = collect(ticker, peers, self.cache, False, None, Settings(), log=lambda *a: None)
        sid = f"live:{ticker}:{','.join(peers)}"
        src = Source(sid, inputs.target.short_name, "SEC and market data, downloaded today", inputs, ModelConfig(),
                     f"{ticker} with {', '.join(peers) or 'no peer'}")
        with self.lock:
            self.sources[sid] = src
        return src

    def describe(self) -> list[dict]:
        return [{"id": s.id, "label": s.label, "kind": s.kind, "detail": s.detail, "currency": s.inputs.target.currency,
                 "scenarios": [BASE, *s.config.scenarios]} for s in self.sources.values()]

    # -- models ----------------------------------------------------------------
    def compute(self, req: dict) -> dict:
        src = self.sources.get(req.get("source", ""))
        if src is None:
            raise ValueError("Unknown data source: pick one in the list.")
        st = req.get("settings") or {}
        base_cfg = src.config
        settings = Settings(years=int(st.get("years", base_cfg.settings.years)),
                            history_years=base_cfg.settings.history_years,
                            beta_method=st.get("beta_method", base_cfg.settings.beta_method),
                            industry=st.get("industry") or base_cfg.settings.industry,
                            include_leases=bool(st.get("include_leases", base_cfg.settings.include_leases)),
                            theme=st.get("theme", base_cfg.settings.theme),
                            theme_overrides=base_cfg.settings.theme_overrides,
                            bloomberg_formulas=bool(st.get("bloomberg", False)))
        settings.validate()
        inputs = src.inputs
        current = inputs.market.industry
        region = st.get("region") or (current.fallback_from or current.region if current else "US")
        settings.region = region
        settings.validate()
        wanted = st.get("industry") or (current.name if current else None)
        same = current is not None and wanted == current.name and region == (current.fallback_from or current.region)
        if wanted and not same:
            table = load_industries(self.cache, region)
            if wanted not in table:
                raise ValueError(f"Unknown sector {wanted!r}.")
            inputs = Inputs(**{**inputs.__dict__, "market": type(inputs.market)(**{**inputs.market.__dict__,
                                                                                     "industry": table[wanted]})})
        cfg = ModelConfig(base_cfg.overrides, settings, base_cfg.scenarios, base_cfg.origin)
        scenario = req.get("scenario") or BASE
        if scenario != BASE and scenario not in cfg.scenarios:
            scenario = BASE
        overrides = req.get("overrides") or {}
        merger = merger_choice(inputs, req)
        base = compute(inputs, cfg, scenario, merger=merger)
        res = compute(inputs, cfg, scenario, overrides, merger=merger) if overrides else base
        every = compute_scenarios(inputs, cfg)
        if overrides:
            every[f"{scenario} + your changes"] = res
        payload = build_payload(inputs, res, every, base, req)

        wb, registry = build_workbook(res, date.today())
        inputs_map = {(sheet, cell): key for key, (sheet, cell) in registry.items() if key.startswith("input.")}
        model = SpreadsheetModel(wb)
        applied = []
        for edit in req.get("sheet_edits") or []:
            try:
                sheet, cell, value = edit["sheet"], edit["cell"].upper(), edit.get("value")
                parse_ref(cell, sheet)
                value = _cell_value(value)
                model.set(sheet, cell, value)
                wb[sheet][cell].value = value
                applied.append(edit)
            except (KeyError, ValueError):
                continue
        model_id = secrets.token_hex(6)
        with self.lock:
            self.models[model_id] = {"wb": wb, "model": model, "inputs": inputs_map, "res": res,
                                     "name": f"{res.target.ticker}_model" + ("" if scenario == BASE else f"_{scenario}")}
            while len(self.models) > 12:
                self.models.popitem(last=False)
        payload["model_id"] = model_id
        payload["sheets"] = wb.sheetnames
        payload["sheet_edits"] = applied
        payload["source"] = {"id": src.id, "label": src.label, "kind": src.kind, "warnings": src.warnings}
        return payload

    def sheet(self, model_id: str, name: str) -> dict:
        m = self.models.get(model_id)
        if m is None:
            raise ValueError("This model has expired: recompute.")
        if name not in m["wb"].sheetnames:
            raise ValueError(f"No sheet named {name!r}.")
        return sheet_grid(m["wb"], m["model"], name, m["inputs"])

    def export(self, model_id: str) -> tuple[bytes, str]:
        m = self.models.get(model_id)
        if m is None:
            raise ValueError("This model has expired: recompute.")
        buf = io.BytesIO()
        m["wb"].save(buf)
        return buf.getvalue(), m["name"] + ".xlsx"


def _cell_value(value):
    """Text typed in a cell -> number, formula or text, as Excel reads it."""
    if value is None:
        return None
    if isinstance(value, (int, float)):
        return value
    text = str(value).strip()
    if not text:
        return None
    if text.startswith("="):
        return text
    t = text.replace(",", "").replace(" ", "")
    try:
        return float(t[:-1]) / 100 if t.endswith("%") else float(t)
    except ValueError:
        return text


def _toml(overrides: dict) -> str:
    lines = ["# Assumptions changed in the Talanton app. Pass this file with --config."]
    for key, value in overrides.items():
        if isinstance(value, dict):
            inner = ", ".join(f"{k} = {v!r}" for k, v in value.items())
            lines.append(f"{key} = {{ {inner} }}")
        elif isinstance(value, list):
            lines.append(f"{key} = [{', '.join(repr(float(v)) for v in value)}]")
        else:
            lines.append(f"{key} = {value!r}")
    return "\n".join(lines) + "\n"


def make_handler(state: State):
    class Handler(BaseHTTPRequestHandler):
        server_version = f"Talanton/{__version__}"

        def log_message(self, fmt, *args):     # quiet
            if os.environ.get("TALANTON_DEBUG"):
                super().log_message(fmt, *args)

        # -- responses
        def _send(self, code: int, body: bytes, ctype: str, extra: dict | None = None):
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            for k, v in (extra or {}).items():
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(body)

        def _json(self, data, code: int = 200):
            self._send(code, json.dumps(data, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")

        def _error(self, exc: Exception, code: int = 400):
            problems = getattr(exc, "problems", None)
            self._json({"error": str(exc).split("\n")[0] if problems else str(exc), "problems": problems or []}, code)

        def _body(self) -> bytes:
            n = int(self.headers.get("Content-Length") or 0)
            if n > MAX_UPLOAD:
                raise ValueError("File too large (20 MB at most).")
            return self.rfile.read(n) if n else b""

        # -- routes
        def do_GET(self):
            url = urlparse(self.path)
            q = {k: v[0] for k, v in parse_qs(url.query).items()}
            try:
                if url.path in ("/", "/index.html"):
                    return self._static("index.html")
                if url.path.startswith("/static/"):
                    return self._static(url.path[len("/static/"):])
                if url.path == "/api/sources":
                    return self._json({"sources": state.describe(), "version": __version__,
                                       "industries": list(load_industries(state.cache)), "regions": list(REGIONS), "themes": list(THEMES),
                                       "keys": [{"name": v.name, "set": ok, "purpose": v.purpose}
                                                for v, ok in config.status()]})
                if url.path == "/api/sheet":
                    return self._json(state.sheet(q.get("model", ""), q.get("name", "")))
                if url.path == "/api/export":
                    data, name = state.export(q.get("model", ""))
                    return self._send(200, data, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                                      {"Content-Disposition": f'attachment; filename="{name}"'})
                if url.path == "/api/template":
                    example = q.get("example") == "1"
                    path = state.cache / ("_example_input.xlsx" if example else "_blank_input.xlsx")
                    write_template(path, example=example)
                    name = "talanton_example.xlsx" if example else "talanton_input.xlsx"
                    return self._send(200, path.read_bytes(),
                                      "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                                      {"Content-Disposition": f'attachment; filename="{name}"'})
                self._json({"error": "Not found"}, 404)
            except FAILURES as exc:
                self._error(exc)

        def do_POST(self):
            url = urlparse(self.path)
            try:
                if url.path == "/api/model":
                    req = json.loads(self._body() or b"{}")
                    with state.lock:
                        return self._json(state.compute(req))
                if url.path == "/api/upload":
                    name = self.headers.get("X-Filename") or "uploaded.xlsx"
                    data = self._body()
                    if not data[:2] == b"PK":
                        raise ValueError("This is not an Excel workbook (.xlsx).")
                    src = state.add_file(data, name)
                    return self._json({"source": src.id, "label": src.label, "warnings": src.warnings,
                                       "sources": state.describe()})
                if url.path == "/api/live":
                    req = json.loads(self._body() or b"{}")
                    if req.get("contact"):
                        os.environ[config.CONTACT] = req["contact"]
                    ticker = str(req.get("ticker", "")).strip().upper()
                    peers = [t.strip().upper() for t in str(req.get("peers", "")).split(",") if t.strip()]
                    if not ticker:
                        raise ValueError("Enter a ticker.")
                    src = state.add_live(ticker, peers)
                    return self._json({"source": src.id, "label": src.label, "sources": state.describe()})
                if url.path == "/api/peers":
                    req = json.loads(self._body() or b"{}")
                    found, notes = suggest_peers(EdgarClient(state.cache), str(req.get("ticker", "")).upper(), 15)
                    return self._json({"peers": [{"ticker": s.ticker, "name": s.name, "reason": s.reason} for s in found],
                                       "notes": notes})
                if url.path == "/api/config":
                    req = json.loads(self._body() or b"{}")
                    return self._send(200, _toml(req.get("overrides") or {}).encode(), "text/plain; charset=utf-8",
                                      {"Content-Disposition": 'attachment; filename="talanton_config.toml"'})
                self._json({"error": "Not found"}, 404)
            except json.JSONDecodeError:
                self._json({"error": "Malformed request."}, 400)
            except FAILURES as exc:
                self._error(exc)
            except Exception as exc:          # keep the server alive, say what happened
                self._json({"error": f"Unexpected error: {exc.__class__.__name__}: {exc}"}, 500)

        def _static(self, rel: str):
            if rel == "vendor/plotly.min.js":
                import plotly
                path = Path(plotly.__file__).parent / "package_data" / "plotly.min.js"
            else:
                path = (STATIC / rel).resolve()
                if STATIC.resolve() not in path.parents and path != STATIC.resolve():
                    return self._json({"error": "Not found"}, 404)
            if not path.is_file():
                return self._json({"error": "Not found"}, 404)
            ctype = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
            if ctype.startswith("text/") or ctype.endswith("javascript"):
                ctype += "; charset=utf-8"
            self._send(200, path.read_bytes(), ctype)

    return Handler


def make_server(port: int = 8765, cache: Path | None = None) -> tuple[ThreadingHTTPServer, State]:
    config.load_env(ROOT / ".env")
    config.load_env()
    state = State(cache or Path.cwd() / "data_cache")
    server = ThreadingHTTPServer(("127.0.0.1", port), make_handler(state))
    return server, state


def serve(port: int = 8765, window: bool = False, open_browser: bool = True) -> int:
    try:
        server, _ = make_server(port)
    except OSError:
        print(f"Port {port} is busy: Talanton may already be running. Try --port {port + 1}.")
        return 1
    url = f"http://127.0.0.1:{port}/"
    print(f"Talanton is running at {url}  (Ctrl+C to stop)")
    if window:
        try:
            import webview
        except ImportError:
            print("The window mode needs pywebview: pip install pywebview. Opening the browser instead.")
            window = False
        else:
            threading.Thread(target=server.serve_forever, daemon=True).start()
            try:
                webview.create_window("Talanton", url, width=1440, height=900, min_size=(900, 600))
                webview.start()
            except Exception as exc:              # no GUI backend (e.g. missing system libraries)
                print(f"The window could not open ({exc.__class__.__name__}: {exc}). Opening the browser instead.")
                server.shutdown()
                server, _ = make_server(port)
            else:
                server.shutdown()
                return 0
    if open_browser:
        threading.Timer(0.6, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")
    finally:
        server.server_close()
    return 0
