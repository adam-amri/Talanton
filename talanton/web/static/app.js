/* Talanton interface: blocks on a grid, fed by the local Python engine. */
"use strict";

// ============================================================== state
const S = {
  sources: [], industries: [], themes: [], keys: [], version: "",
  data: null,                  // last payload from /api/model
  req: { source: null, scenario: "base", overrides: {}, settings: {}, sheet_edits: [], montecarlo: {}, merger: {} },
  layout: null, grid: null, sheets: {}, pending: null, seq: 0,
};
const LS = {
  get(k, d) { try { const v = localStorage.getItem(k); return v ? JSON.parse(v) : d; } catch (e) { return d; } },
  set(k, v) { try { localStorage.setItem(k, JSON.stringify(v)); } catch (e) { /* private mode */ } },
};
const $ = (sel, root = document) => root.querySelector(sel);
const h = (tag, attrs = {}, ...kids) => {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v == null || v === false) continue;
    if (k === "class") el.className = v;
    else if (k === "style") el.style.cssText = v;
    else if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
    else if (k === "html") el.innerHTML = v;
    else el.setAttribute(k, v === true ? "" : v);
  }
  for (const kid of kids.flat(Infinity)) if (kid != null && kid !== false) el.append(kid.nodeType ? kid : document.createTextNode(kid));
  return el;
};
const css = (name) => getComputedStyle(document.documentElement).getPropertyValue(name).trim();

// ============================================================== formatting
const isNum = (v) => typeof v === "number" && isFinite(v);
const sym = () => (S.data && S.data.company.symbol) || "$";
const F = {
  n(v, d = 1) { return isNum(v) ? v.toLocaleString("en-US", { minimumFractionDigits: d, maximumFractionDigits: d }) : "n.m."; },
  m(v, d = 0) { return isNum(v) ? (v < 0 ? "(" + F.n(-v, d) + ")" : F.n(v, d)) : "–"; },
  money(v, d = 0) { return isNum(v) ? `${sym()}${F.n(v, d)}m` : "n.m."; },
  ps(v) { return isNum(v) ? `${sym()}${F.n(v, 2)}` : "n.m."; },
  pct(v, d = 1) { return isNum(v) ? `${F.n(v * 100, d)}%` : "n.m."; },
  x(v, d = 1) { return isNum(v) ? `${F.n(v, d)}x` : "n.m."; },
  gap(v, ref) { if (!isNum(v) || !isNum(ref) || !ref) return ""; const g = v / ref - 1; return `${g >= 0 ? "+" : "−"}${F.n(Math.abs(g) * 100, 0)}% vs price`; },
  cls(v, ref) { return !isNum(v) || !isNum(ref) ? "" : v >= ref ? "up" : "down"; },
};

// ============================================================== api
async function api(path, body, raw) {
  const opt = body === undefined ? {} : { method: "POST", body: raw ? body : JSON.stringify(body),
    headers: raw ? { "X-Filename": raw } : { "Content-Type": "application/json" } };
  const r = await fetch(path, opt);
  const j = await r.json().catch(() => ({ error: `HTTP ${r.status}` }));
  if (!r.ok || j.error) { const e = new Error(j.error || `HTTP ${r.status}`); e.problems = j.problems || []; throw e; }
  return j;
}
function toast(text, ms = 2600) {
  const t = $("#toast"); t.textContent = text; t.classList.add("show");
  clearTimeout(t._h); t._h = setTimeout(() => t.classList.remove("show"), ms);
}
function busy(on, text = "computing") { $("#busy").textContent = on ? text + "…" : ""; }
function download(url, name) { const a = h("a", { href: url, download: name || "" }); document.body.append(a); a.click(); a.remove(); }

// ============================================================== charts
function plot(el, traces, layout = {}, opts = {}) {
  const ink = css("--ink"), ink3 = css("--ink-3"), rule = css("--rule");
  const base = {
    paper_bgcolor: "rgba(0,0,0,0)", plot_bgcolor: "rgba(0,0,0,0)",
    font: { family: "Plex Sans, sans-serif", size: 11.5, color: css("--ink-2") },
    margin: { l: 44, r: 14, t: 10, b: 30 }, showlegend: false, bargap: 0.32, bargroupgap: 0.08,
    hoverlabel: { bgcolor: css("--surface"), bordercolor: rule, font: { family: "Plex Sans, sans-serif", size: 12, color: ink } },
    xaxis: { showgrid: false, zeroline: false, linecolor: rule, tickcolor: rule, ticks: "", automargin: true, fixedrange: true },
    yaxis: { gridcolor: rule, zeroline: false, linecolor: rule, ticks: "", automargin: true, fixedrange: true,
             tickfont: { family: "Plex Sans, sans-serif", size: 11, color: ink3 } },
    legend: { orientation: "h", x: 0, xanchor: "left", y: 1, yanchor: "bottom", font: { size: 11.5 }, bgcolor: "rgba(0,0,0,0)" },
  };
  const merged = deepMerge(base, layout);
  Plotly.react(el, traces, merged, { displayModeBar: false, responsive: true, ...opts });
}
function deepMerge(a, b) {
  const out = { ...a };
  for (const [k, v] of Object.entries(b || {})) out[k] = v && typeof v === "object" && !Array.isArray(v) && a[k] && typeof a[k] === "object" ? deepMerge(a[k], v) : v;
  return out;
}
const C = () => [css("--c1"), css("--c2"), css("--c3"), css("--c4")];
function mix(hex, t, toward) {          // t in [0,1]: share of the colour over the surface
  const p = (x) => [1, 3, 5].map((i) => parseInt(x.slice(i, i + 2), 16));
  const a = p(hex), b = p(toward || css("--surface"));
  return `rgb(${a.map((v, i) => Math.round(b[i] + (v - b[i]) * t)).join(",")})`;
}

// ============================================================== blocks
// Each block: title, group, description, default size, render(body, data, block) and optional menu(block).
const B = {};
function chartBody(body) { body.classList.add("chart"); let p = body.querySelector(".plot"); if (!p) { p = h("div", { class: "plot" }); body.replaceChildren(p); } return p; }
function table(head, rows, opts = {}) {
  return h("table", { class: "t" },
    h("thead", {}, h("tr", {}, head.map((x) => h("th", {}, x)))),
    h("tbody", {}, rows.map((r) => h("tr", { class: r.cls || "" }, r.cells.map((c, i) =>
      h("td", { class: i === 0 ? (opts.wrapFirst ? "l" : "") : (typeof c === "string" && /^[A-Za-z]/.test(c) && !opts.allNum ? "l" : "n") }, c))))));
}
function setSub(body, text) { const s = body.closest(".block").querySelector(".block-sub"); if (s) s.textContent = text || ""; }

B.kpis = {
  title: "Key figures", group: "Overview", w: 12, h: 3, desc: "Share price, enterprise value, each method's value, LBO returns.",
  render(body, d) {
    const k = d.kpi, p = k.price;
    const tiles = [
      ["Share price", F.ps(p), `${d.company.ticker} · ${d.company.price_date}`],
      ["Enterprise value", F.money(k.ev), `${F.x(k.ev_ebitda)} LTM EBITDA`],
      ["DCF · perpetual growth", F.ps(k.dcf_gordon), F.gap(k.dcf_gordon, p), F.cls(k.dcf_gordon, p)],
      ["DCF · exit multiple", F.ps(k.dcf_multiple), F.gap(k.dcf_multiple, p), F.cls(k.dcf_multiple, p)],
      ["Comps · median EV/EBITDA", F.ps(k.comps_median), F.gap(k.comps_median, p), F.cls(k.comps_median, p)],
    ];
    if (isNum(k.precedents_median)) tiles.push(["Precedents · median", F.ps(k.precedents_median), F.gap(k.precedents_median, p), F.cls(k.precedents_median, p)]);
    tiles.push([`LBO IRR · ${F.pct(k.premium, 0)} premium`, F.pct(k.irr), `${F.x(k.moic, 2)} MOIC`, isNum(k.irr) ? (k.irr >= k.target_irr ? "up" : "down") : ""]);
    tiles.push([`Max price · ${F.pct(k.target_irr, 0)} IRR`, F.ps(k.max_price), F.gap(k.max_price, p), F.cls(k.max_price, p)]);
    body.replaceChildren(h("div", { class: "kpis" }, tiles.map(([l, v, n, c]) =>
      h("div", { class: "kpi" }, h("div", { class: "kpi-label" }, l), h("div", { class: "kpi-value" }, v), h("div", { class: "kpi-note " + (c || "") }, n || "")))));
  },
};

B.football = {
  title: "Valuation range", group: "Overview", w: 7, h: 6, desc: "Value per share by method, against the share price (football field).",
  render(body, d) {
    setSub(body, `${sym()} per share`);
    const rows = d.football.filter((r) => !r.label.startsWith("Current") && isNum(r.low) && isNum(r.high)).reverse();
    const [c1] = C(), price = d.kpi.price;
    const labels = rows.map((r) => r.label.replace("Comps: ", "Comps · ").replace("DCF: ", "DCF · ").replace("LBO: maximum price for a fund", "LBO · max price").replace("Precedent transactions: ", "Precedents · "));
    const el = chartBody(body);
    plot(el, [{
      type: "bar", orientation: "h", y: labels, base: rows.map((r) => r.low), x: rows.map((r) => Math.max(r.high - r.low, price * 0.006)),
      marker: { color: rows.map((r) => r.label.startsWith("LBO") ? C()[3] : r.label.startsWith("DCF") ? c1 : r.label.startsWith("Precedent") ? C()[2] : mix(c1, 0.55)), line: { width: 0 } },
      width: 0.46, customdata: rows.map((r) => [r.low, r.high]),
      hovertemplate: `%{y}<br>${sym()}%{customdata[0]:.2f} to ${sym()}%{customdata[1]:.2f}<extra></extra>`,
      text: rows.map((r) => `${F.n(r.low, 1)} – ${F.n(r.high, 1)}`), textposition: "outside", cliponaxis: false,
      textfont: { family: "Plex Sans, sans-serif", size: 11, color: css("--ink-3") },
    }], {
      margin: { l: 10, r: 70, t: 24, b: 28 }, xaxis: { showgrid: true, gridcolor: css("--rule"), tickprefix: sym(), tickfont: { family: "Plex Sans", size: 11, color: css("--ink-3") } },
      yaxis: { gridcolor: "rgba(0,0,0,0)", tickfont: { family: "Plex Sans", size: 11.5, color: css("--ink-2") } },
      shapes: [{ type: "line", x0: price, x1: price, y0: -0.6, y1: rows.length - 0.4, line: { color: css("--ink"), width: 1.5, dash: "dot" } }],
      annotations: [{ x: price, y: rows.length - 0.35, yanchor: "bottom", text: `Share price ${F.ps(price)}`, showarrow: false, font: { size: 11, color: css("--ink") } }],
    });
  },
};

B.revenue = {
  title: "Revenue and EBITDA", group: "Financials", w: 7, h: 6, desc: "Published years, then the projection.",
  render(body, d) {
    const s = d.series, x = [...s.years_h, ...s.years_p], nh = s.years_h.length, [c1, c2] = C(), ctx = css("--context");
    setSub(body, `${sym()} millions · grey: published`);
    const xh = s.years_h, xp = s.years_p;
    plot(chartBody(body), [
      { type: "bar", name: "Revenue, published", x: xh, y: s.revenue_h, offsetgroup: "r", marker: { color: ctx }, showlegend: false, hovertemplate: "Revenue %{x}: %{y:,.0f}<extra></extra>" },
      { type: "bar", name: "EBITDA, published", x: xh, y: s.ebitda_h, offsetgroup: "e", marker: { color: mix(ctx, 0.55) }, showlegend: false, hovertemplate: "EBITDA %{x}: %{y:,.0f}<extra></extra>" },
      { type: "bar", name: "Revenue", x: xp, y: s.revenue_p, offsetgroup: "r", marker: { color: c1 }, hovertemplate: "Revenue %{x}: %{y:,.0f}<extra></extra>" },
      { type: "bar", name: "Adjusted EBITDA", x: xp, y: s.ebitda_p, offsetgroup: "e", marker: { color: c2 }, hovertemplate: "EBITDA %{x}: %{y:,.0f}<extra></extra>" },
    ], { showlegend: true, barmode: "group", margin: { t: 34 }, xaxis: { categoryorder: "array", categoryarray: x },
         shapes: [{ type: "line", xref: "x", x0: nh - 0.5, x1: nh - 0.5, yref: "paper", y0: 0, y1: 1, line: { color: css("--rule-2"), width: 1 } }] });
  },
};

B.margins = {
  title: "Growth and margin", group: "Financials", w: 6, h: 5, desc: "Revenue growth and EBITDA margin, published and projected.",
  render(body, d) {
    const s = d.series, x = [...s.years_h, ...s.years_p], [c1, c2] = C(), nh = s.years_h.length;
    const rev = [...s.revenue_h, ...s.revenue_p];
    const growth = rev.map((v, i) => i === 0 ? null : v / rev[i - 1] - 1);
    plot(chartBody(body), [
      { type: "scatter", mode: "lines+markers", name: "Revenue growth", x, y: growth, line: { color: c1, width: 2 }, marker: { size: 6 }, hovertemplate: "Growth %{x}: %{y:.1%}<extra></extra>" },
      { type: "scatter", mode: "lines+markers", name: "EBITDA margin", x, y: [...s.margin_h, ...s.margin_p], line: { color: c2, width: 2 }, marker: { size: 6 }, hovertemplate: "Margin %{x}: %{y:.1%}<extra></extra>" },
    ], { showlegend: true, margin: { t: 34 }, yaxis: { tickformat: ".0%" },
         shapes: [{ type: "line", x0: nh - 0.5, x1: nh - 0.5, yref: "paper", y0: 0, y1: 1, line: { color: css("--rule-2"), width: 1 } }] });
  },
};

B.drivers = {
  title: "Revenue and cost drivers", group: "Financials", w: 12, h: 5,
  desc: "Revenue = volume x price; costs split into variable and fixed, so the margin follows operating leverage.",
  render(body, d) {
    const a = d.assumptions, p = d.projection, row = (k) => (p.rows.find((r) => r.key === k) || { values: [] }).values;
    setSub(body, "blue in the workbook: change them in the Assumptions block or the Workbook");
    const pct = (label, v, cls = "") => ({ cls, cells: [label, ...v.map((x) => F.pct(x))] });
    body.replaceChildren(table(["", ...p.years], [
      pct("Volume growth", a.volume_growth), pct("Price and mix growth", a.price_growth),
      pct("Revenue growth", p.growth, "strong"),
      pct("Variable costs, % of revenue", a.variable_cost_pct),
      { cls: "", cells: ["Fixed costs", ...row("fixed_costs").map((x) => F.m(x, 1))] },
      pct("Growth of fixed costs", a.fixed_cost_growth),
      pct("EBITDA margin (result)", p.margin, "strong sep")]));
  },
};

B.financials = {
  title: "Published accounts", group: "Financials", w: 12, h: 7, desc: "Restated history and the last twelve months.",
  render(body, d) {
    setSub(body, `${sym()} millions · ${d.company.source}`);
    body.replaceChildren(table(["", ...d.history.years], d.history.rows.map((r) => ({ cls: r.strong ? "strong" : "", cells: [r.label, ...r.values.map((v) => F.m(v, 1))] }))));
  },
};

B.projection = {
  title: "Projection", group: "Financials", w: 12, h: 6, desc: "Income statement, cash and balance sheet over the plan.",
  render(body, d) {
    setSub(body, `${sym()} millions · standalone, before any deal`);
    const p = d.projection;
    const rows = [{ cls: "muted", cells: ["Revenue growth", ...p.growth.map((v) => F.pct(v))] },
      { cls: "muted", cells: ["EBITDA margin", ...p.margin.map((v) => F.pct(v))] },
      ...p.rows.map((r) => ({ cls: r.strong ? "strong" : "", cells: [r.label, ...r.values.map((v) => F.m(v, 1))] }))];
    body.replaceChildren(table(["", ...p.years], rows));
  },
};

B.wacc = {
  title: "Cost of capital", group: "DCF", w: 4, h: 7, desc: "From the risk-free rate to the WACC, line by line.",
  render(body, d) {
    const w = d.wacc;
    const L = (label, v, cls = "") => [h("div", { class: cls }, label), h("div", { class: "v " + cls }, v)];
    body.replaceChildren(
      h("div", { class: "metric", style: "height:auto;padding:2px 0 10px" }, h("div", { class: "big" }, F.pct(w.wacc, 2)), h("div", { class: "kpi-note" }, `Perpetual growth ${F.pct(w.terminal_growth, 2)} · exit ${F.x(w.exit_multiple)}`)),
      h("div", { class: "ledger" },
        L("Risk-free rate", F.pct(w.risk_free, 2)),
        L(`Beta (raw ${F.n(w.raw_beta, 2)}${w.blume < 1 ? ", Blume" : ""})`, F.n(w.beta, 2)),
        L("× equity risk premium", F.pct(w.erp, 2), "op"),
        L("+ company-specific premium", F.pct(w.specific, 2), "op"),
        L("Cost of equity", F.pct(w.cost_of_equity, 2), "total"),
        L("Pre-tax cost of debt", F.pct(w.cost_of_debt, 2)),
        L(`× (1 − tax ${F.pct(w.tax, 1)})`, F.pct(w.after_tax_debt, 2), "op"),
        L("Weight of debt", F.pct(w.debt_weight, 1)),
        L("WACC", F.pct(w.wacc, 2), "total")),
      h("p", { style: "color:var(--ink-3);font-size:12px;margin:10px 0 0" }, d.notes.raw_beta || ""));
  },
};

B.bridge = {
  title: "From cash flows to value per share", group: "DCF", w: 8, h: 7, desc: "Discounted cash flows, terminal value, net debt, equity value.",
  options: { method: "gordon" },
  render(body, d, blk) {
    const m = blk.opts.method || "gordon", g = m === "gordon", x = d.dcf, a = d.assumptions;
    setSub(body, `${g ? "perpetual growth" : "exit multiple"} · ${sym()} millions`);
    const ev = g ? x.ev_gordon : x.ev_multiple, pvtv = g ? x.pv_tv_gordon : x.pv_tv_multiple, eq = g ? x.equity_gordon : x.equity_multiple;
    const [c1, c2] = C();
    plot(chartBody(body), [{
      type: "waterfall", orientation: "v", measure: ["relative", "relative", "total", "relative", "total"],
      x: ["Discounted cash flows", "Discounted terminal value", "Enterprise value", "Net debt and other", "Equity value"],
      y: [x.pv_fcf, pvtv, ev, -a.bridge, eq], connector: { line: { color: css("--rule-2"), width: 1 } },
      increasing: { marker: { color: c1 } }, decreasing: { marker: { color: c2 } }, totals: { marker: { color: css("--ink-2") } },
      text: [x.pv_fcf, pvtv, ev, -a.bridge, eq].map((v) => F.m(v)), textposition: "outside", cliponaxis: false,
      textfont: { family: "Plex Sans", size: 11, color: css("--ink-2") }, hovertemplate: "%{x}: %{y:,.0f}<extra></extra>",
    }], { margin: { t: 26, b: 34 }, annotations: [{ xref: "paper", yref: "paper", x: 1, y: 1.08, xanchor: "right", showarrow: false,
      text: `÷ ${F.n(a.diluted_shares, 1)}m shares = <b>${F.ps(g ? x.share_gordon : x.share_multiple)}</b> · terminal value ${F.pct(g ? x.tv_share_gordon : x.tv_share_multiple, 0)} of EV`, font: { size: 12, color: css("--ink") } }] });
  },
  menu: (blk) => [{ header: "Terminal value" }, { label: "Perpetual growth", checked: blk.opts.method !== "multiple", run: () => setOpt(blk, { method: "gordon" }) },
    { label: "Exit multiple", checked: blk.opts.method === "multiple", run: () => setOpt(blk, { method: "multiple" }) }],
};

B.fcf = {
  title: "Free cash flows", group: "DCF", w: 6, h: 5, desc: "Unlevered free cash flow per year, and its discounted value.",
  render(body, d) {
    const x = d.series.years_p, f = d.dcf.fcf, pv = f.map((v, i) => v * d.dcf.weights[i] * d.dcf.factors[i]), [c1] = C();
    setSub(body, `${sym()} millions`);
    plot(chartBody(body), [
      { type: "bar", name: "Free cash flow", x, y: f, marker: { color: c1 }, hovertemplate: "FCF %{x}: %{y:,.0f}<extra></extra>" },
      { type: "bar", name: "Discounted (part of year counted)", x, y: pv, marker: { color: mix(c1, 0.4) }, hovertemplate: "Discounted %{x}: %{y:,.0f}<extra></extra>" },
    ], { showlegend: true, barmode: "group", margin: { t: 34 } });
  },
};

const SENS = {
  dcf_gordon: { label: "DCF · WACC and perpetual growth", rows: "wacc", cols: "growth", rf: (v) => F.pct(v, 2), cf: (v) => F.pct(v, 2), vf: (v) => F.n(v, 2), ref: (d) => d.kpi.price, corner: "WACC \\ g" },
  dcf_multiple: { label: "DCF · WACC and exit multiple", rows: "wacc", cols: "dcf_multiples", rf: (v) => F.pct(v, 2), cf: (v) => F.x(v), vf: (v) => F.n(v, 2), ref: (d) => d.kpi.price, corner: "WACC \\ multiple" },
  lbo_premium: { label: "LBO IRR · premium and exit multiple", rows: "premiums", cols: "lbo_multiples", rf: (v) => F.pct(v, 0), cf: (v) => F.x(v), vf: (v) => F.pct(v), ref: (d) => d.kpi.target_irr, corner: "Premium \\ exit" },
  lbo_exit: { label: "LBO IRR · exit multiple and exit year", rows: "lbo_multiples", cols: "exit_years", rf: (v) => F.x(v), cf: (v) => `Year ${v}`, vf: (v) => F.pct(v), ref: (d) => d.kpi.target_irr, corner: "Exit \\ year" },
};
B.sens = {
  title: "Sensitivity", group: "DCF", w: 6, h: 6, desc: "Two assumptions moved at once: DCF values or LBO IRRs.", options: { table: "dcf_gordon" },
  render(body, d, blk) {
    const k = blk.opts.table || "dcf_gordon", t = SENS[k], s = d.sens, vals = s[k], ref = t.ref(d), [c1, c2] = C();
    setSub(body, t.label);
    const all = vals.flat().filter(isNum), span = Math.max(...all.map((v) => Math.abs(v - ref)), 1e-9);
    const shade = (v) => !isNum(v) ? "" : `background:${v >= ref ? mix(c1, 0.08 + 0.42 * Math.min(1, (v - ref) / span)) : mix(c2, 0.08 + 0.42 * Math.min(1, (ref - v) / span))}`;
    body.replaceChildren(
      h("table", { class: "sens" },
        h("tr", {}, h("th", { class: "corner" }, t.corner), s[t.cols].map((c) => h("th", {}, t.cf(c)))),
        vals.map((row, i) => h("tr", {}, h("th", {}, t.rf(s[t.rows][i])), row.map((v, j) => h("td", { class: i === 2 && j === (s[t.cols].length === 3 ? 2 : 2) ? "base" : "", style: shade(v) }, isNum(v) ? t.vf(v) : "n.m."))))),
      h("div", { class: "legend-line" }, h("span", {}, h("i", { style: `background:${mix(c1, 0.45)}` }), k.startsWith("dcf") ? "above the share price" : "above the target IRR"),
        h("span", {}, h("i", { style: `background:${mix(c2, 0.45)}` }), "below"), h("span", {}, "framed: the case shown")));
  },
  menu: (blk) => [{ header: "Table" }, ...Object.entries(SENS).map(([k, t]) => ({ label: t.label, checked: (blk.opts.table || "dcf_gordon") === k, run: () => setOpt(blk, { table: k }) }))],
};

B.comps = {
  title: "Trading comparables", group: "Comparables", w: 8, h: 6, desc: "Peers' multiples, statistics and the value they imply.",
  render(body, d) {
    const c = d.comps, ms = ["ev_revenue", "ev_ebitda", "ev_ebit", "pe"];
    if (!c.peers.length) { body.replaceChildren(h("div", { class: "empty" }, "No peer loaded.")); return; }
    setSub(body, `LTM · multiples above ${F.x(c.cap, 0)} ignored`);
    const rows = c.peers.map((p) => ({ cells: [`${p.ticker} · ${p.name}`, F.ps(p.price), F.m(p.ev), ...ms.map((m) => F.x(p.multiples[m]))] }));
    rows.push({ cls: "strong sep", cells: ["Median", "", "", ...ms.map((m) => F.x(c.stats[m].median))] });
    rows.push({ cls: "muted", cells: ["1st – 3rd quartile", "", "", ...ms.map((m) => isNum(c.stats[m].q1) ? `${F.n(c.stats[m].q1)}–${F.x(c.stats[m].q3)}` : "n.m.")] });
    rows.push({ cls: "sep", cells: [`${d.company.ticker} today`, F.ps(d.kpi.price), F.m(d.kpi.ev), ...ms.map((m) => F.x(c.target[m]))] });
    rows.push({ cls: "strong", cells: ["Value per share at the median", "", "", "", ...["ev_ebitda", "ev_ebit", "pe"].map((m) => F.ps(c.implied[m] && c.implied[m].median))] });
    if (c.sector) rows.push({ cls: "muted", cells: [`Sector: ${c.sector.name}`, "", "", "", F.x(c.sector.ev_ebitda), F.x(c.sector.ev_ebit), ""] });
    body.replaceChildren(table(["Company", "Price", "EV", "EV/Rev.", "EV/EBITDA", "EV/EBIT", "P/E"], rows));
  },
};

B.comps_chart = {
  title: "Multiples of the peers", group: "Comparables", w: 4, h: 6, desc: "One multiple, peer by peer, against the target.", options: { multiple: "ev_ebitda" },
  render(body, d, blk) {
    const m = blk.opts.multiple || "ev_ebitda", c = d.comps, [c1, c2] = C();
    setSub(body, c.labels[m]);
    const pts = c.peers.map((p) => [p.ticker, p.multiples[m]]).filter((x) => isNum(x[1])).sort((a, b) => a[1] - b[1]);
    if (!pts.length) { body.replaceChildren(h("div", { class: "empty" }, "No meaningful multiple.")); return; }
    const y = [...pts.map((x) => x[0]), d.company.ticker], vals = [...pts.map((x) => x[1]), c.target[m]];
    plot(chartBody(body), [{ type: "bar", orientation: "h", y, x: vals, marker: { color: y.map((t, i) => i === y.length - 1 ? c2 : c1) },
      text: vals.map((v) => F.x(v)), textposition: "outside", cliponaxis: false, textfont: { family: "Plex Sans", size: 11, color: css("--ink-2") },
      hovertemplate: "%{y}: %{x:.1f}x<extra></extra>" }],
      { margin: { l: 10, r: 46, t: 20, b: 24 }, xaxis: { showgrid: true, gridcolor: css("--rule"), ticksuffix: "x" },
        shapes: isNum(c.stats[m].median) ? [{ type: "line", x0: c.stats[m].median, x1: c.stats[m].median, yref: "paper", y0: 0, y1: 1, line: { color: css("--ink"), width: 1, dash: "dot" } }] : [],
        annotations: isNum(c.stats[m].median) ? [{ x: c.stats[m].median, yref: "paper", y: 1, yanchor: "bottom", text: "median", showarrow: false, font: { size: 10.5, color: css("--ink-3") } }] : [] });
  },
  menu: (blk) => [{ header: "Multiple" }, ...["ev_revenue", "ev_ebitda", "ev_ebit", "pe"].map((m) => ({ label: S.data ? S.data.comps.labels[m] : m, checked: (blk.opts.multiple || "ev_ebitda") === m, run: () => setOpt(blk, { multiple: m }) }))],
};

B.precedents = {
  title: "Precedent transactions", group: "Comparables", w: 8, h: 6, desc: "Multiples paid for whole companies (from an input file).",
  render(body, d) {
    const p = d.precedents;
    if (!p) { body.replaceChildren(h("div", { class: "empty" }, "No precedent transaction for this company. Add deals in the 'Precedents' sheet of an input workbook.")); return; }
    setSub(body, `${p.deals.length} deals · control premium included`);
    const rows = p.deals.map((x) => ({ cells: [`${x.target}`, x.date || "", x.acquirer || "", F.m(x.ev), F.x(x.ev_revenue), F.x(x.ev_ebitda)] }));
    rows.push({ cls: "strong sep", cells: ["Median", "", "", "", F.x(p.stats.ev_revenue.median), F.x(p.stats.ev_ebitda.median)] });
    rows.push({ cls: "strong", cells: [`Value per share of ${d.company.ticker} at the median`, "", "", "", F.ps(p.implied.ev_revenue.median), F.ps(p.implied.ev_ebitda.median)] });
    body.replaceChildren(table(["Target", "Date", "Acquirer", "EV", "EV/Rev.", "EV/EBITDA"], rows));
  },
};

B.lbo = {
  title: "LBO returns", group: "LBO", w: 4, h: 7, desc: "Offer price, leverage, IRR, MOIC, maximum price.",
  render(body, d) {
    const l = d.lbo, k = d.kpi, a = d.assumptions;
    const L = (label, v, cls = "") => [h("div", { class: cls }, label), h("div", { class: "v " + cls }, v)];
    body.replaceChildren(
      h("div", { style: "display:flex;gap:26px;padding:2px 0 10px" },
        h("div", {}, h("div", { class: "kpi-label", title: "Net of the management incentive plan" }, "Fund IRR"), h("div", { class: "big" }, F.pct(l.irr))),
        h("div", {}, h("div", { class: "kpi-label" }, "MOIC"), h("div", { class: "big" }, F.x(l.moic, 2)))),
      h("div", { class: "ledger" },
        L(`Offer price (${F.pct(a.acquisition_premium, 0)} premium)`, F.ps(l.offer_price)),
        L("Entry multiple, LTM EBITDA", F.x(l.entry_multiple)),
        L("Acquisition debt / EBITDA", F.x(l.leverage)),
        L("Fund equity", `${F.money(l.sponsor)} · ${F.pct(l.sponsor / l.uses, 0)}`),
        L(`Exit after ${a.holding_period} years at`, F.x(l.exit_multiple)),
        L(`IRR if resold at ${F.x(l.undisturbed_multiple)}, without premium`, F.pct(l.irr_no_premium)),
        L(`Management plan (${F.pct(a.mip_share, 0)} above ${F.pct(a.mip_hurdle, 0)})`, `${F.money(l.mip)} · IRR before ${F.pct(l.irr_gross)}`),
        L("Revolver drawn at most", `${F.money(Math.max(0, ...l.rcf_end))} of ${F.money(l.rcf_limit)}`),
        L(`Max price for ${F.pct(k.target_irr, 0)} IRR`, F.ps(k.max_price), "total"),
        L(`Max price for ${F.pct(k.target_irr_high, 0)} IRR`, F.ps(k.max_price_high))));
  },
};

B.value_creation = {
  title: "Where the fund's gain comes from", group: "LBO", w: 6, h: 6, desc: "EBITDA growth, multiple, debt repaid, less fees and the management plan.",
  render(body, d) {
    const g = d.lbo.gain, [c1, c2] = C(), pct = (v) => g.total > 0 ? ` · ${F.pct(v / g.total, 0)}` : "";
    setSub(body, `${sym()} millions · fund equity ${F.money(d.lbo.sponsor)} becomes ${F.money(d.lbo.sponsor_proceeds)}`);
    const y = [g.ebitda, g.multiple, g.debt, g.fees, g.mip, g.total];
    plot(chartBody(body), [{
      type: "waterfall", orientation: "v", measure: ["relative", "relative", "relative", "relative", "relative", "total"],
      x: ["EBITDA growth", "Multiple", "Debt repaid", "Fees", "Management plan", "Gain of the fund"],
      y, connector: { line: { color: css("--rule-2"), width: 1 } },
      increasing: { marker: { color: c1 } }, decreasing: { marker: { color: c2 } }, totals: { marker: { color: css("--ink-2") } },
      text: y.map((v, i) => F.m(v) + (i < 3 && v ? pct(v) : "")), textposition: "outside", cliponaxis: false,
      textfont: { family: "Plex Sans", size: 11, color: css("--ink-2") }, hovertemplate: "%{x}: %{y:,.0f}<extra></extra>",
    }], { margin: { t: 26, b: 34 } });
  },
};

B.terminal = {
  title: "What the terminal value assumes", group: "DCF", w: 6, h: 5, desc: "Growth after the plan has to be paid for: how much is reinvested, and what it changes.",
  render(body, d) {
    const x = d.dcf, a = d.assumptions, p = d.kpi.price;
    const row = (label, ronic, share, strong) => ({ cls: strong ? "strong" : "", cells: [label, ronic, F.ps(share), F.gap(share, p)] });
    setSub(body, `perpetual growth ${F.pct(a.terminal_growth, 1)} · ${F.pct(x.reinvestment, 0)} of operating profit reinvested`);
    body.replaceChildren(table(["", "Return on new investment", "Per share", ""], [
      row("Growth creates no value", F.pct(a.wacc, 1), x.share_no_excess),
      row("Base case", F.pct(x.ronic, 1), x.share_gordon, true),
      row("Last year's reinvestment, for ever", isNum(x.reinvestment_last) && x.reinvestment_last > 0 ? F.pct(a.terminal_growth / x.reinvestment_last, 0) : "n.m.", x.share_last_year)]),
      h("p", { style: "color:var(--ink-3);font-size:12px;margin:10px 0 0" }, "The last line is the shortcut many models take. It assumes a return on new investment that few companies keep for ever."));
  },
};

B.sources_uses = {
  title: "Sources and uses", group: "LBO", w: 4, h: 7, desc: "How the buyout is paid for.",
  render(body, d) {
    const l = d.lbo, [c1, c2, c3, c4] = C(), total = l.uses;
    const bar = (label, v, color) => h("div", { class: "bar-row" }, h("span", {}, label), h("span", { class: "num" }, `${F.m(v)} · ${F.pct(v / total, 0)}`),
      h("div", { class: "track" }, h("div", { class: "fill", style: `width:${Math.max(0, v / total * 100)}%;background:${color}` })));
    body.replaceChildren(
      h("div", { class: "kpi-label", style: "margin:2px 0 6px" }, "Uses"),
      h("div", { class: "bars-h" }, bar("Purchase of the shares", l.equity_purchase, css("--ink-2")), bar("Debt refinanced", l.refinanced, css("--context")),
        bar("Fees", l.tx_fees + l.fin_fees, css("--context")), bar("Minimum cash", l.min_cash, css("--context"))),
      h("div", { class: "kpi-label", style: "margin:14px 0 6px" }, "Sources"),
      h("div", { class: "bars-h" }, bar("Senior debt", l.senior, c1), bar("Subordinated debt", l.sub, c4), bar("Company cash", l.closing_cash, c3), bar("Fund equity", l.sponsor, c2)),
      h("div", { class: "kpi-note", style: "margin-top:10px" }, `Total ${F.money(total)}`));
  },
};

B.debt = {
  title: "Debt paydown", group: "LBO", w: 6, h: 6, desc: "Senior and subordinated debt over the holding period.",
  render(body, d) {
    const l = d.lbo, [c1, , c3, c4] = C(), x = ["Closing", ...l.years];
    setSub(body, `${sym()} millions · debt / EBITDA at entry ${F.x(l.leverage)}`);
    plot(chartBody(body), [
      { type: "bar", name: "Senior", x, y: [l.senior, ...l.senior_end], marker: { color: c1, line: { color: css("--surface"), width: 1 } }, hovertemplate: "Senior %{x}: %{y:,.0f}<extra></extra>" },
      { type: "bar", name: "Subordinated", x, y: [l.sub, ...l.sub_end], marker: { color: c4, line: { color: css("--surface"), width: 1 } }, hovertemplate: "Subordinated %{x}: %{y:,.0f}<extra></extra>" },
      { type: "bar", name: "Revolver", x, y: [0, ...l.rcf_end], marker: { color: C()[1], line: { color: css("--surface"), width: 1 } }, hovertemplate: "Revolver %{x}: %{y:,.0f}<extra></extra>" },
      { type: "scatter", mode: "lines+markers", name: "Cash", x, y: [l.min_cash, ...l.cash_end], line: { color: c3, width: 2 }, marker: { size: 6 }, hovertemplate: "Cash %{x}: %{y:,.0f}<extra></extra>" },
    ], { showlegend: true, barmode: "stack", margin: { t: 34 } });
  },
};

B.schedule = {
  title: "Debt schedule", group: "LBO", w: 8, h: 7, desc: "Year-by-year cash available for debt, repayments and balances.",
  render(body, d) {
    const l = d.lbo;
    const r = (label, v, cls) => ({ cls, cells: [label, ...v.map((x) => F.m(x, 1))] });
    body.replaceChildren(table(["", ...l.years], [r("Cash available for debt", l.fcf, "strong"), r("Senior interest", l.senior_interest), r("Subordinated cash interest", l.sub_interest),
      r("PIK interest", l.sub_pik), r("Revolver interest and fee", l.rcf_interest), r("Interest above the tax cap, carried forward", l.interest_carry), r("Income tax", l.tax), r("Financing fees amortised (non-cash)", l.fee_amortization),
      r("Mandatory amortisation", l.amortization), r("Revolver drawn (+) / repaid (-)", l.rcf_end.map((v, i) => v - (i ? l.rcf_end[i - 1] : 0))),
      r("Cash sweep", l.sweep), r("Senior debt, end", l.senior_end, "sep strong"),
      r("Subordinated debt, end", l.sub_end), r("Revolver, end", l.rcf_end), r("Cash, end", l.cash_end)]));
  },
};

B.scenarios = {
  title: "Scenarios", group: "Analysis", w: 6, h: 6, desc: "Every scenario side by side, plus your live changes.",
  render(body, d) {
    const sc = d.scenarios, [c1, c2, , c4] = C();
    const wrap = h("div", { style: "display:flex;flex-direction:column;height:100%" }); const pl = h("div", { style: "flex:1;min-height:150px" });
    wrap.append(pl, table(["", "WACC", "LBO IRR", "MOIC", "Max price"], sc.map((s) => ({ cls: s.name === d.scenario ? "strong" : "", cells: [s.name, F.pct(s.wacc, 2), F.pct(s.irr), F.x(s.moic, 2), F.ps(s.max_price)] }))));
    body.replaceChildren(wrap); body.classList.remove("chart");
    plot(pl, [
      { type: "bar", name: "DCF · growth", x: sc.map((s) => s.name), y: sc.map((s) => s.dcf_gordon), marker: { color: c1 } },
      { type: "bar", name: "DCF · multiple", x: sc.map((s) => s.name), y: sc.map((s) => s.dcf_multiple), marker: { color: mix(c1, 0.5) } },
      { type: "bar", name: "LBO max price", x: sc.map((s) => s.name), y: sc.map((s) => s.max_price), marker: { color: c4 } },
    ], { showlegend: true, barmode: "group", margin: { t: 34, b: 24 }, yaxis: { tickprefix: sym() },
      shapes: [{ type: "line", xref: "paper", x0: 0, x1: 1, y0: d.kpi.price, y1: d.kpi.price, line: { color: css("--ink"), width: 1.2, dash: "dot" } }] });
  },
};

B.montecarlo = {
  title: "Monte Carlo", group: "Analysis", w: 6, h: 7, desc: "A distribution of DCF values instead of one figure.",
  render(body, d) {
    const m = d.montecarlo, o = S.req.montecarlo, [c1] = C();
    const slider = (key, label, min, max, step, def, fmt) => {
      const v = o[key] ?? def;
      return h("label", {}, label, h("input", { type: "range", min, max, step, value: v, oninput: (e) => { e.target.nextSibling.textContent = fmt(+e.target.value); },
        onchange: (e) => { S.req.montecarlo = { ...S.req.montecarlo, [key]: +e.target.value }; schedule(); } }), h("span", { class: "v" }, fmt(+v)));
    };
    const ctl = h("div", { class: "inline-controls" }, slider("growth", "Growth σ", 0, 3, 0.25, 1, (v) => v.toFixed(2) + "pt"),
      slider("margin", "Margin σ", 0, 3, 0.25, 1, (v) => v.toFixed(2) + "pt"), slider("wacc", "WACC σ", 0, 2, 0.25, 0.5, (v) => v.toFixed(2) + "pt"),
      slider("terminal", "g σ", 0, 1, 0.05, 0.25, (v) => v.toFixed(2) + "pt"),
      slider("corr", "Growth / margin ρ", -90, 90, 10, 50, (v) => (v / 100).toFixed(1)));
    if (m.error) { body.replaceChildren(ctl, h("div", { class: "empty" }, m.error)); return; }
    setSub(body, `${m.draws} correlated draws · ${F.pct(m.above, 0)} above the share price`);
    const pl = h("div", { style: "flex:1;min-height:120px" });
    const stats = h("div", { class: "legend-line" }, h("span", {}, `Median ${F.ps(m.median)}`), h("span", {}, `5th percentile ${F.ps(m.p5)}`),
      h("span", {}, `95th percentile ${F.ps(m.p95)}`), h("span", {}, `Base case ${F.ps(m.base)}`));
    body.replaceChildren(h("div", { style: "display:flex;flex-direction:column;height:100%" }, ctl, pl, stats)); body.classList.remove("chart");
    const mids = m.counts.map((_, i) => (m.edges[i] + m.edges[i + 1]) / 2);
    plot(pl, [{ type: "bar", x: mids, y: m.counts, marker: { color: mids.map((v) => v >= d.kpi.price ? c1 : mix(c1, 0.45)) }, width: (m.edges[1] - m.edges[0]) * 0.86,
      hovertemplate: `${sym()}%{x:.2f}: %{y} draws<extra></extra>` }],
      { margin: { t: 14, b: 26 }, xaxis: { tickprefix: sym() },
        shapes: [{ type: "line", x0: d.kpi.price, x1: d.kpi.price, yref: "paper", y0: 0, y1: 1, line: { color: css("--ink"), width: 1.5, dash: "dot" } }],
        annotations: [{ x: d.kpi.price, yref: "paper", y: 1, yanchor: "bottom", showarrow: false, text: "share price", font: { size: 10.5, color: css("--ink-3") } }] });
  },
};

B.merger = {
  title: "Merger: accretion or dilution", group: "Analysis", w: 6, h: 7, desc: "A peer buys the target: effect on its earnings per share.",
  render(body, d) {
    const m = d.merger, o = S.req.merger;
    if (!m) { body.replaceChildren(h("div", { class: "empty" }, "Needs at least one peer: it plays the acquirer.")); return; }
    const set = (k, v) => { S.req.merger = { ...S.req.merger, [k]: v }; schedule(); };
    const rng = (k, label, min, max, step, def, fmt) => h("label", {}, label, h("input", { type: "range", min, max, step, value: o[k] ?? def,
      oninput: (e) => { e.target.nextSibling.textContent = fmt(+e.target.value); }, onchange: (e) => set(k, +e.target.value) }), h("span", { class: "v" }, fmt(+(o[k] ?? def))));
    const ctl = h("div", { class: "inline-controls" },
      h("label", {}, "Acquirer", h("select", { class: "sel", onchange: (e) => set("acquirer", e.target.value) }, m.candidates.map((t) => h("option", { value: t, selected: t === m.acquirer }, t)))),
      rng("premium", "Premium", 0, 80, 1, 30, (v) => v + "%"), rng("stock", "In stock", 0, 100, 5, 50, (v) => v + "%"),
      rng("synergies", "Synergies", 0, 1000, 10, 0, (v) => sym() + v + "m"), rng("debt_rate", "Debt cost", 3, 12, 0.25, 6.5, (v) => v.toFixed(2) + "%"),
      rng("intangibles", "PPA: intangibles", 0, 60, 5, 25, (v) => v + "% of excess"), rng("life", "amortised over", 3, 20, 1, 10, (v) => v + " years"));
    if (m.error) { body.replaceChildren(ctl, h("div", { class: "empty" }, m.error)); return; }
    setSub(body, `${m.acquirer} buys ${d.company.ticker}`);
    const [c1, c2] = C();
    const pl = h("div", { style: "flex:1;min-height:110px" });
    body.replaceChildren(h("div", { style: "display:flex;flex-direction:column;height:100%" }, ctl,
      h("div", { class: "kpis", style: "padding-bottom:6px" },
        h("div", { class: "kpi" }, h("div", { class: "kpi-label" }, "EPS, pro forma (reported)"), h("div", { class: "kpi-value" }, `${sym()}${F.n(m.pro_forma_eps, 2)}`), h("div", { class: "kpi-note " + (m.accretion >= 0 ? "up" : "down") }, `${m.accretion >= 0 ? "+" : "−"}${F.n(Math.abs(m.accretion) * 100, 1)}% ${m.accretion >= 0 ? "accretive" : "dilutive"}`)),
        h("div", { class: "kpi" }, h("div", { class: "kpi-label" }, "Cash EPS (before PPA)"), h("div", { class: "kpi-value" }, `${sym()}${F.n(m.cash_eps, 2)}`), h("div", { class: "kpi-note " + (m.cash_accretion >= 0 ? "up" : "down") }, `${m.cash_accretion >= 0 ? "+" : "−"}${F.n(Math.abs(m.cash_accretion) * 100, 1)}%`)),
        h("div", { class: "kpi" }, h("div", { class: "kpi-label" }, "New goodwill"), h("div", { class: "kpi-value" }, F.money(m.goodwill)), h("div", { class: "kpi-note" }, `step-up ${F.money(m.step_up)}, ${F.money(m.amortization)}/yr`)),
        h("div", { class: "kpi" }, h("div", { class: "kpi-label" }, "Break-even synergies"), h("div", { class: "kpi-value" }, F.money(m.breakeven)), h("div", { class: "kpi-note" }, "pre-tax, run rate")),
        h("div", { class: "kpi" }, h("div", { class: "kpi-label" }, "Pro forma leverage"), h("div", { class: "kpi-value" }, F.x(m.leverage)), h("div", { class: "kpi-note" }, `${F.n(m.new_shares, 1)}m new shares`))),
      m.too_small ? h("div", { class: "kpi-note down", style: "padding-bottom:6px" }, `The price paid is ${F.pct(m.relative_size, 0)} of the acquirer's market value: pick a larger acquirer, or read this as a merger of equals.`) : null,
      pl)); body.classList.remove("chart");
    plot(pl, [{ type: "scatter", mode: "lines+markers", x: m.curve.map((p) => p[0]), y: m.curve.map((p) => p[1]), line: { color: c1, width: 2 }, marker: { size: 6, color: m.curve.map((p) => p[1] >= 0 ? c1 : c2) },
      hovertemplate: "%{x:.0%} in stock: %{y:+.1%}<extra></extra>" }],
      { margin: { t: 8, b: 30 }, xaxis: { tickformat: ".0%", title: { text: "share of the price paid in stock", font: { size: 11, color: css("--ink-3") } } }, yaxis: { tickformat: "+.0%" },
        shapes: [{ type: "line", xref: "paper", x0: 0, x1: 1, y0: 0, y1: 0, line: { color: css("--ink-3"), width: 1 } }] });
  },
};

B.checks = {
  title: "Checks", group: "Data", w: 4, h: 6, desc: "Consistency checks, warnings and data notes.",
  render(body, d) {
    const items = [...d.issues.map((i) => [i.level, i.message]), ...d.notes_data.map((n) => ["NOTE", n]), ...(d.source.warnings || []).map((n) => ["NOTE", n])];
    setSub(body, items.length ? `${items.length} item(s)` : "nothing to report");
    body.replaceChildren(items.length ? h("div", {}, items.map(([l, m]) => h("div", { class: "issue" }, h("span", { class: "lvl " + l }, l), h("span", {}, m))))
      : h("div", { class: "empty" }, "No anomaly: balance sheets balance, sources cover uses, the WACC exceeds growth."));
  },
};

B.sources = {
  title: "Data sources", group: "Data", w: 4, h: 6, desc: "Where every input comes from, and which API keys are set.",
  render(body, d) {
    body.replaceChildren(h("div", {}, d.sources.map((s) => h("div", { class: "issue" }, h("span", {}, s)))),
      h("div", { class: "kpi-label", style: "margin:12px 0 4px" }, "API keys (in the .env file)"),
      h("div", {}, S.keys.map((k) => h("div", { class: "issue" }, h("span", { class: "lvl " + (k.set ? "NOTE" : "WARNING") }, k.set ? "set" : "not set"), h("span", {}, `${k.name} · ${k.purpose}`)))));
  },
};

B.why = {
  title: "Why these assumptions", group: "Data", w: 6, h: 7, desc: "Every assumption with the reason for its value.",
  render(body, d) {
    const a = d.assumptions, fmt = (v) => Array.isArray(v) ? v.map((x) => F.n(x * (Math.abs(x) < 1.5 ? 100 : 1), 1)).join(" · ") : isNum(v) ? (Math.abs(v) < 1.5 ? F.n(v, 4) : F.n(v, 2)) : String(v);
    body.replaceChildren(h("dl", { class: "why" }, Object.entries(d.notes).filter(([k]) => k in a).map(([k, why]) => [h("dt", {}, k.replace(/_/g, " ")), h("dd", {}, h("span", { class: "num" }, fmt(a[k])), " · ", why)])));
  },
};

B.notes = {
  title: "Notes", group: "Free blocks", w: 4, h: 4, desc: "Your own text, kept with the layout.", options: { text: "" },
  render(body, d, blk) {
    if (body.querySelector("textarea")) return;
    const ta = h("textarea", { class: "notes-area", placeholder: "Thesis, questions for management, sources to check…" });
    ta.value = blk.opts.text || "";
    ta.addEventListener("input", () => { blk.opts.text = ta.value; saveLayout(); });
    body.replaceChildren(ta);
  },
};

const METRICS = {
  price: ["Share price", (d) => F.ps(d.kpi.price)], ev: ["Enterprise value", (d) => F.money(d.kpi.ev)], ev_ebitda: ["EV / LTM EBITDA", (d) => F.x(d.kpi.ev_ebitda)],
  market_cap: ["Market capitalisation", (d) => F.money(d.kpi.market_cap)], net_debt: ["Net financial debt", (d) => F.money(d.assumptions.net_debt)],
  ltm_revenue: ["LTM revenue", (d) => F.money(d.kpi.ltm_revenue)], ltm_ebitda: ["LTM adjusted EBITDA", (d) => F.money(d.kpi.ltm_ebitda)],
  wacc: ["WACC", (d) => F.pct(d.kpi.wacc, 2)], coe: ["Cost of equity", (d) => F.pct(d.wacc.cost_of_equity, 2)], beta: ["Beta", (d) => F.n(d.wacc.beta, 2)],
  dcf_gordon: ["DCF · perpetual growth", (d) => F.ps(d.kpi.dcf_gordon), (d) => F.gap(d.kpi.dcf_gordon, d.kpi.price)],
  dcf_multiple: ["DCF · exit multiple", (d) => F.ps(d.kpi.dcf_multiple), (d) => F.gap(d.kpi.dcf_multiple, d.kpi.price)],
  tv_share: ["Terminal value share of EV", (d) => F.pct(d.dcf.tv_share_gordon, 0)],
  comps: ["Comps · median EV/EBITDA", (d) => F.ps(d.kpi.comps_median), (d) => F.gap(d.kpi.comps_median, d.kpi.price)],
  precedents: ["Precedents · median", (d) => F.ps(d.kpi.precedents_median), (d) => F.gap(d.kpi.precedents_median, d.kpi.price)],
  irr: ["LBO IRR", (d) => F.pct(d.kpi.irr)], moic: ["LBO MOIC", (d) => F.x(d.kpi.moic, 2)], max_price: ["LBO max price", (d) => F.ps(d.kpi.max_price), (d) => F.gap(d.kpi.max_price, d.kpi.price)],
  entry: ["LBO entry multiple", (d) => F.x(d.lbo.entry_multiple)], sponsor: ["Fund equity", (d) => F.money(d.lbo.sponsor)],
  revenue_end: ["Revenue, last projected year", (d) => F.money(d.series.revenue_p.at(-1))], margin_end: ["EBITDA margin, last year", (d) => F.pct(d.series.margin_p.at(-1))],
  mc_median: ["Monte Carlo median", (d) => F.ps(d.montecarlo.median)], mc_above: ["Draws above the price", (d) => F.pct(d.montecarlo.above, 0)],
};
B.metric = {
  title: "Figure", group: "Free blocks", w: 2, h: 2, desc: "One figure of your choice: add as many as you like.", options: { metric: "wacc" },
  render(body, d, blk) {
    const m = METRICS[blk.opts.metric] || METRICS.wacc;
    const head = body.closest(".block").querySelector(".block-title"); head.textContent = m[0];
    const note = m[2] ? m[2](d) : "";
    body.replaceChildren(h("div", { class: "metric" }, h("div", { class: "kpi-value" }, m[1](d)), h("div", { class: "kpi-note" }, note)));
  },
  menu: (blk) => [{ header: "Figure shown" }, ...Object.entries(METRICS).map(([k, m]) => ({ label: m[0], checked: blk.opts.metric === k, run: () => setOpt(blk, { metric: k }) }))],
};

const SERIES = {
  revenue: ["Revenue", "m", (d) => [...d.series.revenue_h, ...d.series.revenue_p]], ebitda: ["Adjusted EBITDA", "m", (d) => [...d.series.ebitda_h, ...d.series.ebitda_p]],
  net_income: ["Net income (projected)", "m", (d) => [...d.series.years_h.map(() => null), ...d.series.net_income_p]],
  fcf: ["Free cash flow (projected)", "m", (d) => [...d.series.years_h.map(() => null), ...d.dcf.fcf]],
  capex: ["Capex (projected)", "m", (d) => [...d.series.years_h.map(() => null), ...d.series.capex_p]],
  cash: ["Cash (projected)", "m", (d) => [...d.series.years_h.map(() => null), ...d.series.cash_p]],
  margin: ["EBITDA margin", "%", (d) => [...d.series.margin_h, ...d.series.margin_p]],
  growth: ["Revenue growth", "%", (d) => { const r = [...d.series.revenue_h, ...d.series.revenue_p]; return r.map((v, i) => i ? v / r[i - 1] - 1 : null); }],
};
B.chart = {
  title: "Custom chart", group: "Free blocks", w: 6, h: 5, desc: "Pick up to four series of the same unit.", options: { series: ["revenue", "ebitda"], kind: "bar" },
  render(body, d, blk) {
    const sel = (blk.opts.series || []).filter((k) => SERIES[k]).slice(0, 4), x = [...d.series.years_h, ...d.series.years_p], cols = C();
    if (!sel.length) { body.replaceChildren(h("div", { class: "empty" }, "Choose series in the block menu (⋯).")); return; }
    const unit = SERIES[sel[0]][1];
    setSub(body, sel.map((k) => SERIES[k][0]).join(" · "));
    plot(chartBody(body), sel.map((k, i) => ({ type: blk.opts.kind === "line" ? "scatter" : "bar", mode: "lines+markers", name: SERIES[k][0], x, y: SERIES[k][2](d),
      marker: { color: cols[i], size: 6 }, line: { color: cols[i], width: 2 }, hovertemplate: `${SERIES[k][0]} %{x}: %{y:${unit === "%" ? ".1%" : ",.0f"}}<extra></extra>` })),
      { showlegend: sel.length > 1, barmode: "group", margin: { t: sel.length > 1 ? 30 : 10 }, yaxis: unit === "%" ? { tickformat: ".0%" } : {} });
  },
  menu: (blk) => {
    const cur = blk.opts.series || [], unit = cur.length ? SERIES[cur[0]][1] : null;
    return [{ header: "Series (one unit per chart)" }, ...Object.entries(SERIES).map(([k, s]) => ({ label: s[0] + (s[1] === "%" ? " (%)" : ""), checked: cur.includes(k),
      disabled: unit && s[1] !== unit && !cur.includes(k), run: () => setOpt(blk, { series: cur.includes(k) ? cur.filter((x) => x !== k) : [...cur, k].slice(0, 4) }) })),
      { sep: true }, { header: "Marks" }, { label: "Bars", checked: blk.opts.kind !== "line", run: () => setOpt(blk, { kind: "bar" }) }, { label: "Lines", checked: blk.opts.kind === "line", run: () => setOpt(blk, { kind: "line" }) }];
  },
};

// ------------------------------------------------------------- assumptions block
B.assumptions = {
  title: "Assumptions", group: "Overview", w: 5, h: 13, desc: "Sliders and settings: everything recomputes as you move them.",
  render(body, d) {
    const keep = body.scrollTop;
    const groups = {};
    for (const c of d.controls) (groups[c.group] ||= []).push(c);
    const changed = (c) => Math.abs(c.value - c.default) > 1e-9;
    const fmt = (c, v) => c.kind === "pct" ? `${(+v).toFixed(2)}%` : c.kind === "x" ? `${(+v).toFixed(2)}x` : c.kind.startsWith("shift") ? `${v >= 0 ? "+" : ""}${(+v).toFixed(2)}pt` : (+v).toFixed(2);
    const open = S.openGroups || (S.openGroups = { Operations: true, "Cost of capital": true, LBO: false, Settings: false });
    const el = h("div", { class: "controls" });
    for (const [g, list] of Object.entries(groups)) {
      const n = list.filter(changed).length;
      const det = h("details", { class: "ctl-group", open: open[g] }, h("summary", {}, g, h("span", { class: "count" }, n ? `${n} changed` : "")));
      det.addEventListener("toggle", () => { open[g] = det.open; });
      for (const c of list) {
        const val = h("input", { class: "val", value: fmt(c, c.value), title: "Type a value" });
        const range = h("input", { type: "range", min: c.low, max: c.high, step: c.step, value: Math.min(c.high, Math.max(c.low, c.value)) });
        range.addEventListener("input", () => { val.value = fmt(c, range.value); });
        range.addEventListener("change", () => setControl(c, +range.value));
        val.addEventListener("change", () => { const v = parseFloat(val.value.replace(/[^0-9.\-]/g, "")); if (isFinite(v)) setControl(c, v); });
        const lab = h("label", { title: (c.note || "") + "\nDouble-click to reset." }, c.label);
        lab.addEventListener("dblclick", () => resetControl(c));
        det.append(h("div", { class: "ctl" + (changed(c) ? " changed" : "") }, lab, val, range));
      }
      el.append(det);
    }
    const st = S.req.settings, cur = d.settings;
    const sel = (key, opts, value) => h("select", { class: "sel", onchange: (e) => { S.req.settings = { ...S.req.settings, [key]: e.target.value === "" ? null : e.target.value }; schedule(); } },
      opts.map(([v, l]) => h("option", { value: v, selected: String(v) === String(value) }, l)));
    const det = h("details", { class: "ctl-group", open: open.Settings }, h("summary", {}, "Settings", h("span", { class: "count" }, "")),
      h("div", { class: "row-ctl" }, "Projected years", sel("years", [6, 7, 8, 9, 10].map((y) => [y, y]), cur.years)),
      h("div", { class: "row-ctl" }, "Beta", sel("beta_method", [["auto", "auto"], ["regression", "regression"], ["sector", "sector"]], cur.beta_method)),
      h("div", { class: "row-ctl" }, "Sector", sel("industry", [["", "(from the data)"], ...S.industries.map((i) => [i, i])], st.industry || "")),
      h("div", { class: "row-ctl", title: "Region of Damodaran's sector betas and multiples" }, "Sector region", sel("region", (S.regions || ["US"]).map((r) => [r, r]), cur.region || "US")),
      h("div", { class: "row-ctl" }, "Leases in net debt (US GAAP)", h("input", { type: "checkbox", checked: !!cur.include_leases, onchange: (e) => { S.req.settings = { ...S.req.settings, include_leases: e.target.checked }; schedule(); } })),
      h("div", { class: "row-ctl" }, "Workbook colours", sel("theme", S.themes.map((t) => [t, t]), cur.theme)),
      h("div", { class: "row-ctl" }, "Bloomberg formulas in the workbook", h("input", { type: "checkbox", checked: !!st.bloomberg, onchange: (e) => { S.req.settings = { ...S.req.settings, bloomberg: e.target.checked }; schedule(); } })));
    det.addEventListener("toggle", () => { open.Settings = det.open; });
    el.append(det);
    const nChanged = Object.keys(S.req.overrides).length;
    setSub(body, nChanged ? `${nChanged} changed` : "scenario defaults");
    body.replaceChildren(el);
    body.scrollTop = keep;
  },
};
function setControl(c, v) {
  const o = { ...S.req.overrides };
  if (c.kind === "shift" || c.kind === "shiftpct") { if (Math.abs(v) < 1e-9) delete o[c.key]; else o[c.key] = { shift: v / 100 }; }
  else { const val = c.kind === "pct" ? v / 100 : v; if (Math.abs(v - c.default) < 1e-9) delete o[c.key]; else o[c.key] = val; }
  S.req.overrides = o; schedule();
}
function resetControl(c) { const o = { ...S.req.overrides }; delete o[c.key]; S.req.overrides = o; schedule(); }

// ------------------------------------------------------------- spreadsheet block
B.sheet = {
  title: "Workbook", group: "Workbook", w: 12, h: 13, desc: "The Excel model itself, computed live. Edit a cell and everything follows.", options: { sheet: "DCF" },
  render(body, d, blk) { renderSheetBlock(body, d, blk); },
  menu: (blk) => [{ header: "Sheet" }, ...((S.data && S.data.sheets) || []).map((n) => ({ label: n, checked: (blk.opts.sheet || "DCF") === n, run: () => setOpt(blk, { sheet: n }) })),
    { sep: true }, { label: "Undo every cell edit", disabled: !S.req.sheet_edits.length, run: () => { S.req.sheet_edits = []; schedule(); } }],
};

function colName(c) { let s = ""; while (c > 0) { const m = (c - 1) % 26; s = String.fromCharCode(65 + m) + s; c = Math.floor((c - 1) / 26); } return s; }
async function getSheet(name) {
  const key = S.data.model_id + "|" + name;
  if (!S.sheets[key]) S.sheets[key] = api(`/api/sheet?model=${S.data.model_id}&name=${encodeURIComponent(name)}`);
  return S.sheets[key];
}
async function renderSheetBlock(body, d, blk) {
  const name = d.sheets.includes(blk.opts.sheet) ? blk.opts.sheet : "DCF";
  body.classList.add("flush");
  setSub(body, `${name} · blue: inputs, black: formulas`);
  let root = body.querySelector(".sheet");
  if (!root) {
    root = h("div", { class: "sheet" },
      h("div", { class: "fx" }, h("span", { class: "ref" }, ""), h("span", { class: "fx-sign" }, "fx"), h("input", { class: "fx-input", spellcheck: "false" }), h("span", { class: "hint" }, "")),
      h("div", { class: "grid-wrap", tabindex: "0" }), h("div", { class: "tabs", role: "tablist" }));
    body.replaceChildren(root);
  }
  const wrap = $(".grid-wrap", root), tabs = $(".tabs", root);
  tabs.replaceChildren(...d.sheets.map((n) => h("button", { role: "tab", "aria-selected": n === name ? "true" : "false", onclick: () => setOpt(blk, { sheet: n }) }, n)));
  let g;
  try { g = await getSheet(name); } catch (e) { wrap.replaceChildren(h("div", { class: "empty", style: "padding:14px" }, e.message)); return; }
  const tabBtn = [...tabs.children].find((b) => b.textContent === name); if (tabBtn && g.tab) tabBtn.style.setProperty("--tab", g.tab);
  const keep = [wrap.scrollLeft, wrap.scrollTop];
  const edited = new Set(S.req.sheet_edits.filter((e) => e.sheet === name).map((e) => e.cell));
  const map = new Map(g.cells.map((c) => [c[0] + ":" + c[1], c]));
  const [fr, fc] = g.freeze ? [parseInt(g.freeze.replace(/^[A-Z]+/, "")) - 1, g.freeze.replace(/\d+$/, "").split("").reduce((a, ch) => a * 26 + ch.charCodeAt(0) - 64, 0) - 1] : [0, 0];
  const tbl = h("table", { class: "xl" });
  const colg = h("colgroup", {}, h("col", { style: "width:38px" }), g.cols.map((w) => h("col", { style: `width:${w}px` })));
  tbl.append(colg);
  const head = h("tr", {}, h("th", { class: "rh" }, ""), g.cols.map((_, i) => h("th", {}, colName(i + 1))));
  tbl.append(h("thead", {}, head));
  const tb = h("tbody");
  const left = [38]; for (let i = 0; i < g.cols.length; i++) left.push(left[i] + g.cols[i]);
  for (let r = 1; r <= g.rows; r++) {
    const tr = h("tr", {}, h("td", { class: "rh" }, String(r)));
    for (let c = 1; c <= g.cols.length; c++) {
      const cell = map.get(r + ":" + c), td = h("td");
      td.dataset.r = r; td.dataset.c = c;
      if (cell) {
        const st = g.styles[cell[3]];
        td.textContent = cell[2];
        let s = "";
        if (st.b) s += "font-weight:600;"; if (st.i) s += "font-style:italic;";
        if (st.color && !cell[5]) s += `color:${st.color};`;
        if (st.bg) s += `background:${themedFill(st.bg)};`;
        if (st.size > 11.5) s += `font-size:${st.size + 1}px;`;
        if (st.align) s += `text-align:${st.align === "centerContinuous" ? "center" : st.align};`;
        if (st.top) s += "border-top:1px solid var(--ink-3);";
        td.style.cssText = s;
        if (cell[6] === 1) td.classList.add("num"); if (cell[6] === 2) td.classList.add("err");
        if (cell[5] || (st.color && /^#0000FF$/i.test(st.color))) td.classList.add("in");
        if (!cell[4]) td.classList.add("editable");
        if (cell[2] && cell[2].length * 6.2 > g.cols[c - 1] && cell[6] === 0) td.style.overflow = "visible";
      }
      if (edited.has(colName(c) + r)) td.classList.add("edited");
      if (r <= fr) { td.style.position = "sticky"; td.style.top = `${22 * r}px`; td.style.zIndex = 2; }
      if (c <= fc) { td.style.position = "sticky"; td.style.left = `${left[c - 1]}px`; td.style.zIndex = r <= fr ? 3 : 2; }
      tr.append(td);
    }
    tb.append(tr);
  }
  tbl.append(tb);
  wrap.replaceChildren(tbl);
  wrap.scrollLeft = keep[0]; wrap.scrollTop = keep[1];
  wireSheet(root, wrap, g, map, name, blk);
}
function themedFill(hex) {          // light fills of the workbook, toned down in the dark theme
  const dark = css("--paper").toLowerCase() === "#121211";
  if (!dark) return hex;
  return mix(hex, 0.12, css("--surface"));
}
function wireSheet(root, wrap, g, map, name, blk) {
  const ref = $(".ref", root), fx = $(".fx-input", root), hint = $(".hint", root);
  let sel = blk._sel && blk._sel.sheet === name ? blk._sel : { r: 6, c: 3, sheet: name };
  const cellAt = (r, c) => wrap.querySelector(`td[data-r="${r}"][data-c="${c}"]`);
  const show = () => {
    wrap.querySelectorAll("td.sel").forEach((t) => t.classList.remove("sel"));
    const td = cellAt(sel.r, sel.c); if (td) td.classList.add("sel");
    const cell = map.get(sel.r + ":" + sel.c);
    ref.textContent = colName(sel.c) + sel.r;
    fx.value = cell ? (cell[4] || (cell[7] != null ? String(cell[7]) : cell[2])) : "";
    fx.readOnly = !!(cell && cell[4]);
    hint.textContent = cell && cell[5] ? "assumption · edit to recompute everything" : cell && cell[4] ? "formula" : cell ? "value · edit to test" : "";
    blk._sel = sel;
  };
  const commit = (text) => {
    const cell = map.get(sel.r + ":" + sel.c);
    if (cell && cell[4]) return;
    const addr = colName(sel.c) + sel.r;
    let v = parseTyped(text, cell ? cell[2] : "");
    if (cell && cell[5]) {
      const key = cell[5].slice(6);               // "input.revenue_growth.2" -> "revenue_growth.2"
      const [k, idx] = key.split(".");
      if (v === null || v === "") return;
      const o = { ...S.req.overrides };
      if (idx !== undefined) { const arr = [...S.data.assumptions[k]]; arr[+idx] = +v; o[k] = arr; } else o[k] = typeof v === "number" ? v : v;
      S.req.overrides = o;
    } else {
      S.req.sheet_edits = [...S.req.sheet_edits.filter((e) => !(e.sheet === name && e.cell === addr)), { sheet: name, cell: addr, value: v }];
    }
    schedule(0);
  };
  const startEdit = (initial) => {
    const td = cellAt(sel.r, sel.c), cell = map.get(sel.r + ":" + sel.c);
    if (!td || (cell && cell[4])) { if (cell && cell[4]) toast("Formula cell: edit the blue inputs it depends on."); return; }
    const inp = h("input", { class: "cell-edit", value: initial != null ? initial : (cell ? (cell[7] != null ? String(cell[7]) : cell[2]) : "") });
    td.replaceChildren(inp); inp.focus();
    if (initial == null) inp.select(); else inp.setSelectionRange(inp.value.length, inp.value.length);
    let done = false;
    const end = (save) => { if (done) return; done = true; if (save) commit(inp.value); else { td.textContent = cell ? cell[2] : ""; wrap.focus(); } };
    inp.addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); end(true); } if (e.key === "Escape") { e.preventDefault(); end(false); } e.stopPropagation(); });
    inp.addEventListener("blur", () => end(true));
  };
  wrap.onclick = (e) => { const td = e.target.closest("td[data-r]"); if (!td) return; sel = { r: +td.dataset.r, c: +td.dataset.c, sheet: name }; show(); wrap.focus({ preventScroll: true }); };
  wrap.ondblclick = (e) => { const td = e.target.closest("td[data-r]"); if (td) startEdit(); };
  wrap.onkeydown = (e) => {
    const mv = { ArrowUp: [-1, 0], ArrowDown: [1, 0], ArrowLeft: [0, -1], ArrowRight: [0, 1], Tab: [0, e.shiftKey ? -1 : 1] }[e.key];
    if (mv) { e.preventDefault(); sel = { r: Math.max(1, Math.min(g.rows, sel.r + mv[0])), c: Math.max(1, Math.min(g.cols.length, sel.c + mv[1])), sheet: name }; show(); const td = cellAt(sel.r, sel.c); td && td.scrollIntoView({ block: "nearest", inline: "nearest" }); return; }
    if (e.key === "Enter" || e.key === "F2") { e.preventDefault(); startEdit(); return; }
    if ((e.key === "Delete" || e.key === "Backspace")) { const cell = map.get(sel.r + ":" + sel.c); if (cell && !cell[4] && !cell[5]) commit(""); return; }
    if (e.key.length === 1 && !e.metaKey && !e.ctrlKey) { e.preventDefault(); startEdit(e.key); }
  };
  fx.onkeydown = (e) => { if (e.key === "Enter") { e.preventDefault(); commit(fx.value); } };
  show();
}
function parseTyped(text, shown) {
  const t = String(text).trim();
  if (t === "") return null;
  if (t.startsWith("=")) return t;
  const clean = t.replace(/[,\s€$£]/g, "");
  if (/^-?\d*\.?\d+%$/.test(clean)) return parseFloat(clean) / 100;
  if (/^\(?-?\d*\.?\d+\)?x?$/.test(clean)) {
    let v = parseFloat(clean.replace(/[()x]/g, "")); if (/^\(.*\)$/.test(clean)) v = -v;
    if (String(shown).trim().endsWith("%") && Math.abs(v) > 1) v /= 100;        // Excel's automatic percent entry
    return v;
  }
  if (/^\d{4}-\d{2}-\d{2}$/.test(t)) return t;
  return t;
}

// ============================================================== layout: pages of blocks
const DEFAULT_PAGES = () => [
  { name: "Overview", blocks: [["kpis", 0, 0, 12, 3], ["football", 0, 3, 7, 6], ["assumptions", 7, 3, 5, 13], ["revenue", 0, 9, 7, 7], ["drivers", 0, 16, 12, 5], ["scenarios", 0, 21, 6, 7], ["checks", 6, 21, 6, 7]] },
  { name: "Valuation", blocks: [["wacc", 0, 0, 4, 8], ["bridge", 4, 0, 8, 8], ["sens", 0, 8, 6, 6, { table: "dcf_gordon" }], ["sens", 6, 8, 6, 6, { table: "dcf_multiple" }], ["comps", 0, 14, 8, 7], ["comps_chart", 8, 14, 4, 7], ["terminal", 0, 21, 6, 6], ["fcf", 6, 21, 6, 6], ["precedents", 0, 27, 12, 6]] },
  { name: "LBO", blocks: [["lbo", 0, 0, 4, 9], ["sources_uses", 4, 0, 4, 9], ["debt", 8, 0, 4, 9], ["value_creation", 0, 9, 12, 6], ["sens", 0, 15, 6, 6, { table: "lbo_premium" }], ["sens", 6, 15, 6, 6, { table: "lbo_exit" }], ["schedule", 0, 21, 12, 9]] },
  { name: "Workbook", blocks: [["sheet", 0, 0, 9, 15, { sheet: "DCF" }], ["assumptions", 9, 0, 3, 15], ["metric", 0, 15, 3, 2, { metric: "dcf_gordon" }], ["metric", 3, 15, 3, 2, { metric: "wacc" }], ["metric", 6, 15, 3, 2, { metric: "irr" }], ["metric", 9, 15, 3, 2, { metric: "max_price" }]] },
  { name: "Analysis", blocks: [["montecarlo", 0, 0, 6, 8], ["merger", 6, 0, 6, 8], ["margins", 0, 8, 6, 6], ["chart", 6, 8, 6, 6], ["financials", 0, 14, 12, 9], ["projection", 0, 23, 12, 8], ["why", 0, 31, 6, 8], ["sources", 6, 31, 6, 8], ["notes", 0, 39, 6, 4]] },
].map((p, i) => ({ id: "p" + i, name: p.name, blocks: p.blocks.map((b, j) => ({ id: `b${i}_${j}`, type: b[0], x: b[1], y: b[2], w: b[3], h: b[4], opts: { ...(B[b[0]].options || {}), ...(b[5] || {}) } })) }));
const LAYOUT_KEY = "talanton.layout.v2";
const NEW_BLOCKS = { "0.5": [["Valuation", "terminal"], ["LBO", "value_creation"]] };
function addNewBlocks(l) {          // a saved layout keeps its arrangement; new blocks go at the bottom of their page, once
  l.seen = l.seen || [];
  for (const [version, blocks] of Object.entries(NEW_BLOCKS)) {
    if (l.seen.includes(version)) continue;
    l.seen.push(version);
    for (const [name, type] of blocks) {
      const p = l.pages.find((x) => x.name === name);
      if (!p || p.blocks.some((b) => b.type === type)) continue;
      const y = Math.max(0, ...p.blocks.map((b) => (b.y || 0) + (b.h || 0)));
      p.blocks.push({ id: `n${version}_${type}`.replace(".", ""), type, x: 0, y, w: 12, h: B[type].h, opts: {} });
    }
  }
}
function loadLayout() {
  const l = LS.get(LAYOUT_KEY, null);
  if (l && Array.isArray(l.pages) && l.pages.length) { addNewBlocks(l); l.pages.forEach((p) => p.blocks = p.blocks.filter((b) => B[b.type])); return l; }
  return { pages: DEFAULT_PAGES(), active: "p0" };
}
function saveLayout() { LS.set(LAYOUT_KEY, S.layout); }
const page = () => S.layout.pages.find((p) => p.id === S.layout.active) || S.layout.pages[0];

function buildGrid() {
  if (S.grid) { S.grid.getGridItems().forEach((el) => { const p = el.querySelector(".js-plotly-plot"); p && Plotly.purge(p); }); S.grid.destroy(false); }
  const host = $("#grid"); host.replaceChildren();
  S.grid = GridStack.init({ column: 12, cellHeight: 50, margin: 7, handle: ".block-head", float: false, animate: true,
    resizable: { handles: "se" }, columnOpts: { breakpoints: [{ w: 760, c: 1 }] }, draggable: { cancel: ".block-tools,button,select,input,textarea" } }, host);
  S.grid.batchUpdate();
  for (const b of page().blocks) addWidget(b);
  S.grid.batchUpdate(false);
  S.grid.on("change", () => {
    for (const el of S.grid.getGridItems()) { const b = page().blocks.find((x) => x.id === el.gridstackNode.id); if (b) Object.assign(b, { x: el.gridstackNode.x, y: el.gridstackNode.y, w: el.gridstackNode.w, h: el.gridstackNode.h }); }
    saveLayout();
  });
  S.grid.on("resizestop", (_, el) => { const p = el.querySelector(".js-plotly-plot"); p && Plotly.Plots.resize(p); });
  renderPages();
}
function addWidget(b) {
  const def = B[b.type];
  const tools = h("span", { class: "block-tools" },
    h("button", { type: "button", title: "Options", "aria-label": "Block options", onclick: (e) => blockMenu(e.currentTarget, b), html: '<svg viewBox="0 0 16 16"><circle cx="3.5" cy="8" r="1" class="fill"/><circle cx="8" cy="8" r="1" class="fill"/><circle cx="12.5" cy="8" r="1" class="fill"/></svg>' }));
  const content = h("div", { class: "grid-stack-item-content" }, h("section", { class: "block", "data-type": b.type },
    h("header", { class: "block-head" }, h("span", { class: "block-title", title: def.desc }, def.title), h("span", { class: "block-sub" }), tools),
    h("div", { class: "block-body" })));
  const item = h("div", { class: "grid-stack-item" }, content);
  S.grid.addWidget(item, { id: b.id, x: b.x, y: b.y, w: b.w, h: b.h, minW: 2, minH: 2 });
  const body = item.querySelector(".block-body");
  new ResizeObserver(() => { const p = body.querySelector(".js-plotly-plot"); if (p && p.offsetParent) Plotly.Plots.resize(p); }).observe(body);
  if (S.data) renderBlock(b, body);
  return item;
}
function renderBlock(b, body) {
  try { B[b.type].render(body, S.data, b); }
  catch (e) { console.error(b.type, e); body.replaceChildren(h("div", { class: "empty" }, `This block could not be drawn: ${e.message}`)); }
}
function renderAll() {
  if (!S.grid) return;
  for (const el of S.grid.getGridItems()) {
    const b = page().blocks.find((x) => x.id === el.gridstackNode.id);
    if (b) renderBlock(b, el.querySelector(".block-body"));
  }
}
function setOpt(b, opts) {
  b.opts = { ...b.opts, ...opts }; saveLayout();
  const el = S.grid.getGridItems().find((x) => x.gridstackNode.id === b.id);
  if (el) renderBlock(b, el.querySelector(".block-body"));
}
function blockMenu(anchor, b) {
  const def = B[b.type];
  const items = [...(def.menu ? def.menu(b) : []), ...(def.menu ? [{ sep: true }] : []),
    { label: "Duplicate", run: () => { const nb = { ...b, id: "b" + Date.now(), opts: { ...b.opts }, y: b.y + b.h }; page().blocks.push(nb); addWidget(nb); saveLayout(); } },
    { label: "Remove", run: () => { const el = S.grid.getGridItems().find((x) => x.gridstackNode.id === b.id); const p = el && el.querySelector(".js-plotly-plot"); p && Plotly.purge(p); S.grid.removeWidget(el); page().blocks = page().blocks.filter((x) => x.id !== b.id); saveLayout(); } }];
  openMenu(anchor, items);
}
function renderPages() {
  const nav = $("#pages");
  nav.replaceChildren(...S.layout.pages.map((p) => {
    const btn = h("button", { type: "button", "aria-current": p.id === S.layout.active ? "page" : null, title: "Double-click to rename" }, p.name);
    btn.onclick = () => { if (S.layout.active !== p.id) { S.layout.active = p.id; saveLayout(); buildGrid(); } };
    btn.ondblclick = () => renamePage(btn, p);
    btn.oncontextmenu = (e) => { e.preventDefault(); pageMenu(btn, p); };
    return btn;
  }), h("button", { type: "button", class: "add-page", title: "New page", onclick: () => { const id = "p" + Date.now(); S.layout.pages.push({ id, name: "New page", blocks: [] }); S.layout.active = id; saveLayout(); buildGrid(); toggleDrawer(true); } }, "+"));
}
function renamePage(btn, p) {
  const inp = h("input", { value: p.name });
  btn.replaceWith(inp); inp.focus(); inp.select();
  const done = () => { p.name = inp.value.trim() || p.name; saveLayout(); renderPages(); };
  inp.addEventListener("blur", done); inp.addEventListener("keydown", (e) => { if (e.key === "Enter") inp.blur(); if (e.key === "Escape") { inp.value = p.name; inp.blur(); } });
}
function pageMenu(anchor, p) {
  openMenu(anchor, [{ label: "Rename", run: () => renamePage(anchor, p) },
    { label: "Delete this page", disabled: S.layout.pages.length < 2, run: () => { S.layout.pages = S.layout.pages.filter((x) => x.id !== p.id); S.layout.active = S.layout.pages[0].id; saveLayout(); buildGrid(); } }]);
}

// ============================================================== menus, drawer, dialogs
function openMenu(anchor, items) {
  closeMenu();
  const m = h("div", { class: "menu", role: "menu" });
  for (const it of items) {
    if (it.sep) m.append(h("hr"));
    else if (it.header) m.append(h("div", { class: "mh" }, it.header));
    else m.append(h("button", { type: "button", role: "menuitem", disabled: it.disabled, style: it.disabled ? "opacity:.4;cursor:default" : "",
      onclick: () => { if (it.disabled) return; closeMenu(); it.run(); } },
      h("span", { class: "tick" }, it.checked ? "✓" : ""), h("span", {}, it.label), it.detail ? h("span", { class: "d" }, it.detail) : null));
  }
  document.body.append(m);
  const r = anchor.getBoundingClientRect();
  const left = Math.min(r.left, innerWidth - m.offsetWidth - 10), top = r.bottom + 4 + m.offsetHeight > innerHeight ? Math.max(8, r.top - m.offsetHeight - 4) : r.bottom + 4;
  m.style.left = `${Math.max(8, left)}px`; m.style.top = `${top}px`;
  anchor.setAttribute("aria-expanded", "true"); m._anchor = anchor;
  setTimeout(() => document.addEventListener("pointerdown", outside, { once: true }), 0);
  function outside(e) { if (!m.contains(e.target)) closeMenu(); else document.addEventListener("pointerdown", outside, { once: true }); }
  m.querySelector("button:not([disabled])")?.focus({ preventScroll: true });
  m.addEventListener("keydown", (e) => { if (e.key === "Escape") closeMenu(); });
}
function closeMenu() { document.querySelectorAll(".menu").forEach((m) => { m._anchor && m._anchor.removeAttribute("aria-expanded"); m.remove(); }); }

function toggleDrawer(open) {
  const d = $("#drawer"); d.classList.toggle("open", open); d.setAttribute("aria-hidden", open ? "false" : "true");
  if (!open) return;
  const lib = $("#library"); lib.replaceChildren();
  const groups = {};
  for (const [k, def] of Object.entries(B)) (groups[def.group] ||= []).push([k, def]);
  for (const [g, list] of Object.entries(groups)) {
    lib.append(h("div", { class: "lib-group" }, g));
    for (const [k, def] of list) {
      const n = page().blocks.filter((b) => b.type === k).length;
      lib.append(h("button", { class: "lib-item", type: "button", onclick: () => {
        const b = { id: "b" + Date.now(), type: k, x: 0, y: 1000, w: def.w, h: def.h, opts: { ...(def.options || {}) } };
        page().blocks.push(b); const el = addWidget(b); saveLayout(); toggleDrawer(false);
        setTimeout(() => el.scrollIntoView({ behavior: "smooth", block: "center" }), 120);
      } }, n ? h("span", { class: "on" }, `${n} on page`) : null, h("b", {}, def.title), h("span", {}, def.desc)));
    }
  }
}

function dialog(build) {
  const dlg = $("#dialog"); dlg.replaceChildren(); build(dlg); dlg.showModal();
  return dlg;
}
function showProblems(title, err) {
  dialog((dlg) => dlg.append(h("h2", {}, title), h("p", {}, err.message), err.problems && err.problems.length ? h("ul", {}, err.problems.map((p) => h("li", {}, p))) : null,
    h("div", { class: "actions" }, h("button", { class: "tool", type: "button", onclick: () => download("/api/template", "talanton_input.xlsx") }, "Blank template"),
      h("button", { class: "tool primary", type: "button", onclick: () => dlg.close() }, "Close"))));
}
function liveDialog() {
  dialog((dlg) => {
    const t = h("input", { placeholder: "MAT", value: "" }), p = h("input", { placeholder: "HAS, FNKO, JAKK" }), c = h("input", { placeholder: "First Last first.last@example.com" });
    const sug = h("div", { class: "kpi-note", style: "white-space:normal;margin-top:6px" });
    const needContact = !S.keys.find((k) => k.name === "TALANTON_CONTACT" && k.set);
    dlg.append(h("h2", {}, "Fetch a US-listed company"), h("p", {}, "Accounts from the SEC, rates from FRED, prices from Yahoo Finance. Needs an internet connection."),
      h("label", {}, "Ticker"), t, h("label", {}, "Peers, separated by commas"), p,
      h("button", { class: "link-btn", type: "button", style: "margin-top:6px", onclick: async () => {
        sug.textContent = "Looking at the SEC industry code…";
        try { const r = await api("/api/peers", { ticker: t.value }); sug.textContent = r.peers.length ? "Same industry code: " + r.peers.slice(0, 12).map((x) => x.ticker).join(", ") + ". Micro-caps included: choose yourself." : "No suggestion."; }
        catch (e) { sug.textContent = e.message; }
      } }, "Suggest peers from the SEC industry code"), sug,
      needContact ? [h("label", {}, "Your name and e-mail (the SEC asks callers to identify themselves)"), c] : null,
      h("div", { class: "actions" }, h("button", { class: "tool", type: "button", onclick: () => dlg.close() }, "Cancel"),
        h("button", { class: "tool primary", type: "button", onclick: async () => {
          dlg.close(); busy(true, `fetching ${t.value.toUpperCase()}`);
          try { const r = await api("/api/live", { ticker: t.value, peers: p.value, contact: c.value }); S.sources = r.sources; selectSource(r.source); }
          catch (e) { busy(false); showProblems("The data could not be fetched", e); }
        } }, "Fetch")));
  });
}

// ============================================================== sources, scenarios, status
function renderHeader() {
  const src = S.sources.find((s) => s.id === S.req.source);
  $("#source-name").textContent = src ? src.label : "No source";
  $("#source-kind").textContent = src ? src.kind : "";
  const sc = $("#scenarios");
  const names = src ? src.scenarios : ["base"];
  sc.replaceChildren(...names.map((n) => h("button", { type: "button", role: "tab", "aria-selected": n === S.req.scenario ? "true" : "false",
    onclick: () => { S.req.scenario = n; persistReq(); renderHeader(); schedule(0); } }, n)));
  sc.style.display = names.length > 1 ? "" : "none";
}
function renderStatus() {
  const d = S.data, el = $("#status");
  if (!d) { el.replaceChildren(); return; }
  const n = Object.keys(S.req.overrides).length, e = S.req.sheet_edits.length;
  const errs = d.issues.filter((i) => i.level === "ERROR").length, warns = d.issues.filter((i) => i.level === "WARNING").length;
  el.replaceChildren(...[
    h("span", {}, "Accounts to ", h("b", {}, d.company.balance_date)), h("span", {}, "price of ", h("b", {}, d.company.price_date)),
    h("span", {}, "millions of ", h("b", {}, d.company.currency), d.company.accounting === "IFRS" ? " · IFRS" : ""),
    n ? h("span", { class: "chip" }, `${n} assumption${n > 1 ? "s" : ""} changed`, h("button", { type: "button", title: "Back to the scenario defaults", onclick: () => { S.req.overrides = {}; schedule(0); } }, "reset")) : null,
    e ? h("span", { class: "chip" }, `${e} cell${e > 1 ? "s" : ""} edited in the workbook`, h("button", { type: "button", onclick: () => { S.req.sheet_edits = []; schedule(0); } }, "undo")) : null,
    errs ? h("span", { class: "err" }, `${errs} error${errs > 1 ? "s" : ""}`) : null, warns ? h("span", { class: "warn" }, `${warns} warning${warns > 1 ? "s" : ""}`) : null,
    h("span", { style: "margin-left:auto" }, "Educational tool, not investment advice.")].filter(Boolean));
}
function sourceMenu() {
  const items = [{ header: "Company" }, ...S.sources.map((s) => ({ label: s.label, detail: s.kind.length > 34 ? s.kind.slice(0, 33) + "…" : s.kind, checked: s.id === S.req.source, run: () => selectSource(s.id) })),
    { sep: true }, { label: "Open an input workbook…", detail: ".xlsx", run: () => $("#file-input").click() },
    { label: "Fetch a US-listed company…", detail: "SEC, online", run: liveDialog },
    { sep: true }, { label: "Download the blank template", run: () => download("/api/template", "talanton_input.xlsx") },
    { label: "Download the worked example", run: () => download("/api/template?example=1", "talanton_example.xlsx") }];
  openMenu($("#source-btn"), items);
}
const REQ_KEY = "talanton.req.v1";
function persistReq() {
  const all = LS.get(REQ_KEY, {}); all._last = S.req.source;
  all[S.req.source] = { scenario: S.req.scenario, overrides: S.req.overrides, settings: S.req.settings, sheet_edits: S.req.sheet_edits, montecarlo: S.req.montecarlo, merger: S.req.merger };
  LS.set(REQ_KEY, all);
}
function selectSource(id) {
  const saved = LS.get(REQ_KEY, {})[id] || {};
  S.req = { source: id, scenario: saved.scenario || "base", overrides: saved.overrides || {}, settings: saved.settings || {}, sheet_edits: saved.sheet_edits || [], montecarlo: saved.montecarlo || {}, merger: saved.merger || {} };
  const src = S.sources.find((s) => s.id === id);
  if (src && !src.scenarios.includes(S.req.scenario)) S.req.scenario = "base";
  renderHeader(); schedule(0);
}

// ============================================================== compute
function schedule(ms = 220) {
  clearTimeout(S.pending);
  S.pending = setTimeout(recompute, ms);
}
async function recompute() {
  if (!S.req.source) return;
  const seq = ++S.seq;
  busy(true);
  try {
    const d = await api("/api/model", S.req);
    if (seq !== S.seq) return;
    S.data = d; S.sheets = {};
    S.req.sheet_edits = d.sheet_edits;
    persistReq(); renderStatus(); renderAll();
    document.title = `${d.company.name} · Talanton`;
  } catch (e) {
    if (seq !== S.seq) return;
    toast(e.message, 5200);
    if (/cannot|must|Unknown assumption/i.test(e.message) && Object.keys(S.req.overrides).length) { /* keep the overrides: the user can undo */ }
  } finally { if (seq === S.seq) busy(false); }
}

// ============================================================== file drop
async function uploadFile(file) {
  if (!file) return;
  if (!/\.xlsx$/i.test(file.name)) { toast("Drop an .xlsx workbook."); return; }
  busy(true, "reading " + file.name);
  try {
    const r = await api("/api/upload", await file.arrayBuffer(), file.name);
    S.sources = r.sources; selectSource(r.source);
    toast(r.warnings && r.warnings.length ? `${r.label} loaded, with ${r.warnings.length} note(s): see Checks.` : `${r.label} loaded.`);
  } catch (e) { busy(false); showProblems("This file cannot be read yet", e); }
}
function wireDrop() {
  let depth = 0; const drop = $("#drop");
  addEventListener("dragenter", (e) => { if (![...(e.dataTransfer?.types || [])].includes("Files")) return; depth++; drop.classList.add("show"); });
  addEventListener("dragleave", () => { depth = Math.max(0, depth - 1); if (!depth) drop.classList.remove("show"); });
  addEventListener("dragover", (e) => e.preventDefault());
  addEventListener("drop", (e) => { e.preventDefault(); depth = 0; drop.classList.remove("show"); uploadFile(e.dataTransfer.files[0]); });
  $("#file-input").addEventListener("change", (e) => { uploadFile(e.target.files[0]); e.target.value = ""; });
}

// ============================================================== start
function exportMenu() {
  openMenu($("#export-btn"), [
    { label: "Excel workbook", detail: "live formulas", disabled: !S.data, run: () => download(`/api/export?model=${S.data.model_id}`) },
    { label: "Your changes as a config file", detail: ".toml", disabled: !Object.keys(S.req.overrides).length, run: async () => {
      const r = await fetch("/api/config", { method: "POST", body: JSON.stringify({ overrides: S.req.overrides }) }); const blob = await r.blob();
      download(URL.createObjectURL(blob), "talanton_config.toml"); } },
    { label: "This layout", detail: ".json", run: () => download(URL.createObjectURL(new Blob([JSON.stringify(S.layout, null, 1)], { type: "application/json" })), "talanton_layout.json") },
  ]);
}
function layoutMenu() {
  openMenu($("#layout-btn"), [
    { label: "Add a block…", run: () => toggleDrawer(true) },
    { label: "New page", run: () => { const id = "p" + Date.now(); S.layout.pages.push({ id, name: "New page", blocks: [] }); S.layout.active = id; saveLayout(); buildGrid(); } },
    { sep: true },
    { label: "Reset this page", run: () => { const def = DEFAULT_PAGES().find((p) => p.name === page().name); page().blocks = def ? def.blocks : []; saveLayout(); buildGrid(); } },
    { label: "Reset every page", run: () => { S.layout = { pages: DEFAULT_PAGES(), active: "p0" }; saveLayout(); buildGrid(); } },
    { label: "Import a layout…", detail: ".json", run: () => {
      const inp = h("input", { type: "file", accept: ".json" });
      inp.onchange = async () => { try { const l = JSON.parse(await inp.files[0].text()); if (!l.pages) throw new Error("not a layout"); S.layout = l; saveLayout(); buildGrid(); } catch (e) { toast("Not a Talanton layout file."); } };
      inp.click(); } },
  ]);
}
function cycleTheme() {
  const cur = document.documentElement.dataset.theme || "auto", next = { auto: "light", light: "dark", dark: "auto" }[cur];
  if (next === "auto") delete document.documentElement.dataset.theme; else document.documentElement.dataset.theme = next;
  LS.set("talanton.theme", next); toast(`Theme: ${next === "auto" ? "follows the system" : next}`, 1400);
  setTimeout(renderAll, 30);
}
function gettingStarted() {
  const host = $("#start");
  if (LS.get("talanton.start.hidden", false)) { host.hidden = true; return; }
  const step = (n, label, run) => h("button", { type: "button", class: "start-step", onclick: run }, h("span", { class: "n" }, n), label);
  host.replaceChildren(h("span", { class: "start-title" }, "Getting started"),
    step(1, "Pick a company, or drop your own Excel file", sourceMenu),
    step(2, "Move an assumption: every block follows", () => { const a = document.querySelector('[data-type="assumptions"]'); a ? a.scrollIntoView({ behavior: "smooth", block: "center" }) : toggleDrawer(true); }),
    step(3, "Open the Workbook page to see the formulas", () => { const p = S.layout.pages.find((x) => x.name === "Workbook"); if (p) { S.layout.active = p.id; saveLayout(); buildGrid(); } }),
    step(4, "Export the Excel model", exportMenu),
    h("button", { type: "button", class: "tool icon close", "aria-label": "Hide", title: "Hide this bar", onclick: () => { LS.set("talanton.start.hidden", true); host.hidden = true; },
      html: '<svg viewBox="0 0 16 16"><path d="M4 4l8 8M12 4l-8 8"/></svg>' }));
}
function help() {
  dialog((dlg) => dlg.append(h("h2", {}, "How Talanton works"),
    h("ul", { class: "help-list" },
      h("li", {}, "Every figure comes from one model: the blocks, the Workbook and the exported Excel file show the same numbers."),
      h("li", {}, "Assumptions block: move a slider or type a value. Double-click a label to reset it."),
      h("li", {}, "Workbook block: blue cells are assumptions; change one and the whole model recalculates. Editing another cell is a test, marked as such."),
      h("li", {}, "Blocks: drag a block by its title, resize it from the bottom-right corner, add one with Add block. Hover a title to see what it shows."),
      h("li", {}, "Your own company: download the template (company menu), fill it in Excel, drop it on the page."),
      h("li", {}, "Scenarios: the tabs at the top. Your live changes appear as an extra line in the Scenarios block.")),
    h("form", { method: "dialog", style: "margin-top:14px;text-align:right" }, h("button", { class: "tool primary" }, "Close")),
    h("p", { class: "kpi-note", style: "margin-top:8px" }, "Show the getting-started bar again: ", h("a", { href: "#", onclick: (e) => { e.preventDefault(); LS.set("talanton.start.hidden", false); $("#start").hidden = false; gettingStarted(); dlg.close(); } }, "here"))));
}
async function start() {
  S.layout = loadLayout();
  $("#source-btn").onclick = sourceMenu; $("#add-btn").onclick = () => toggleDrawer(true); $("#drawer-close").onclick = () => toggleDrawer(false);
  $("#export-btn").onclick = exportMenu; $("#layout-btn").onclick = layoutMenu; $("#theme-btn").onclick = cycleTheme;
  $("#help-btn").onclick = help;
  gettingStarted();
  addEventListener("keydown", (e) => { if (e.key === "Escape") { closeMenu(); toggleDrawer(false); } });
  matchMedia("(prefers-color-scheme: dark)").addEventListener("change", () => renderAll());
  wireDrop();
  buildGrid();
  try {
    const r = await api("/api/sources");
    Object.assign(S, { sources: r.sources, industries: r.industries, regions: r.regions, themes: r.themes, keys: r.keys, version: r.version });
    $("#version").textContent = "v" + r.version;
    const last = LS.get(REQ_KEY, {})._last;
    selectSource(S.sources.some((s) => s.id === last) ? last : (S.sources[0] || {}).id);
  } catch (e) { toast("The Talanton server does not answer: is `talanton app` still running?", 8000); }
}
start();
