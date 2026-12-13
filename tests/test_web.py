"""The local server of the interface, called like the page calls it."""

import json
import threading
import urllib.request
from pathlib import Path

import pytest

from talanton.inputs import write_template
from talanton.web.server import make_server


@pytest.fixture(scope="module")
def server(tmp_path_factory):
    srv, state = make_server(port=0, cache=tmp_path_factory.mktemp("cache"))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_address[1]}", state
    srv.shutdown()
    srv.server_close()


def call(base, path, body=None, raw=None, headers=None):
    data = raw if raw is not None else (json.dumps(body).encode() if body is not None else None)
    req = urllib.request.Request(base + path, data=data, headers=headers or {}, method="POST" if data is not None else "GET")
    try:
        with urllib.request.urlopen(req) as r:
            return r.status, r.read(), r.headers
    except urllib.error.HTTPError as e:
        return e.code, e.read(), e.headers


def test_page_and_assets(server):
    base, _ = server
    for path in ("/", "/static/app.js", "/static/app.css", "/static/vendor/gridstack-all.js", "/static/vendor/plotly.min.js",
                 "/static/fonts/ibm-plex-sans-latin-600-normal.woff2"):
        status, body, _ = call(base, path)
        assert status == 200 and len(body) > 100, path
    assert call(base, "/static/../server.py")[0] == 404


def test_sources_list_both_examples(server):
    base, _ = server
    data = json.loads(call(base, "/api/sources")[1])
    ids = [s["id"] for s in data["sources"]]
    assert "example:MAT" in ids and "example:AUR" in ids and data["industries"]


def test_model_payload_and_live_change(server, result):
    base, _ = server
    d = json.loads(call(base, "/api/model", {"source": "example:MAT"})[1])
    assert d["company"]["ticker"] == "MAT" and abs(d["kpi"]["dcf_gordon"] - result.dcf.share_gordon) < 0.01
    assert {"kpis", "football", "lbo", "sens", "montecarlo", "merger", "controls"} - set(d) == {"kpis"}
    moved = json.loads(call(base, "/api/model", {"source": "example:MAT", "overrides": {"terminal_growth": 0.025}})[1])
    assert moved["kpi"]["dcf_gordon"] > d["kpi"]["dcf_gordon"]
    assert any(s["name"].endswith("your changes") for s in moved["scenarios"])


def test_sheet_grid_and_cell_edits(server):
    base, _ = server
    d = json.loads(call(base, "/api/model", {"source": "example:MAT", "sheet_edits": [
        {"sheet": "Assumptions", "cell": "C6", "value": "20"}]})[1])
    grid = json.loads(call(base, f"/api/sheet?model={d['model_id']}&name=Assumptions")[1])
    cells = {(c[0], c[1]): c for c in grid["cells"]}
    assert cells[(6, 3)][2] == "20.00"                        # the edited share price
    assert any(c[5] == "input.terminal_growth" for c in grid["cells"])
    dcf = json.loads(call(base, f"/api/sheet?model={d['model_id']}&name=DCF")[1])
    assert any(c[4] and c[4].startswith("=") for c in dcf["cells"])
    status, body, headers = call(base, f"/api/export?model={d['model_id']}")
    assert status == 200 and body[:2] == b"PK" and "MAT_model.xlsx" in headers["Content-Disposition"]


def test_upload_good_and_bad_files(server, tmp_path):
    base, _ = server
    good = write_template(tmp_path / "ex.xlsx", example=True).read_bytes()
    status, body, _ = call(base, "/api/upload", raw=good, headers={"X-Filename": "ex.xlsx"})
    assert status == 200 and json.loads(body)["label"] == "Aurore Plein Air SA"
    blank = write_template(tmp_path / "blank.xlsx").read_bytes()
    status, body, _ = call(base, "/api/upload", raw=blank, headers={"X-Filename": "blank.xlsx"})
    assert status == 400 and json.loads(body)["problems"]
    status, body, _ = call(base, "/api/upload", raw=b"not a workbook", headers={"X-Filename": "x.xlsx"})
    assert status == 400


def test_bad_requests_are_answered_not_crashed(server):
    base, _ = server
    assert call(base, "/api/model", {"source": "nope"})[0] == 400
    assert call(base, "/api/model", {"source": "example:MAT", "overrides": {"not_an_assumption": 1}})[0] == 400
    assert call(base, "/api/model", raw=b"{oops", headers={"Content-Type": "application/json"})[0] == 400
    assert call(base, "/api/sheet?model=zzz&name=DCF")[0] == 400
