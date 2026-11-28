"use strict";
const $ = (s, el = document) => el.querySelector(s);
const esc = s => String(s ?? "").replace(/[&<>"]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
const fmt = n => n == null ? "—" : Number(n).toLocaleString("en-IN");
const money = n => n == null ? "—" : "₹" + Number(n).toLocaleString("en-IN");
const S = { page: "overview", state: null, shop: "", days: 30, chat: [], pending: null };

async function api(path, opt = {}) {
  const r = await fetch(path, opt);
  const j = await r.json().catch(() => ({ error: "Bad response" }));
  if (!r.ok && r.status !== 409) throw new Error(j.error || r.statusText);
  return j;
}

/* ---------- charts (plain SVG) ---------- */
function lineChart(el, o) {
  // o: {hist:{dates,vals}, fc:{dates,vals,lo,hi}}
  const W = 640, H = 230, L = 44, R = 10, T = 10, B = 26;
  const hd = o.hist.dates, hv = o.hist.vals, fd = o.fc ? o.fc.dates : [], fv = o.fc ? o.fc.vals : [];
  const all = hd.concat(fd), n = all.length;
  const max = Math.max(1, ...hv, ...(o.fc ? o.fc.hi : []), ...fv) * 1.08;
  const x = i => L + (W - L - R) * (n <= 1 ? 0 : i / (n - 1)), y = v => T + (H - T - B) * (1 - v / max);
  let g = "";
  for (let k = 0; k <= 4; k++) {
    const v = max * k / 4, yy = y(v);
    g += `<line x1="${L}" x2="${W - R}" y1="${yy}" y2="${yy}" stroke="#eee6d4"/><text x="${L - 6}" y="${yy + 4}" text-anchor="end">${fmt(Math.round(v))}</text>`;
  }
  const hp = hv.map((v, i) => `${x(i)},${y(v)}`).join(" ");
  let fcs = "";
  if (o.fc && fd.length) {
    const off = hd.length;
    const upper = o.fc.hi.map((v, i) => `${x(off + i)},${y(v)}`);
    const lower = o.fc.lo.map((v, i) => `${x(off + i)},${y(v)}`).reverse();
    const start = `${x(off - 1)},${y(hv[hv.length - 1])}`;
    fcs = `<polygon points="${upper.concat(lower).join(" ")}" fill="#cdeed9" opacity=".8"/>` +
      `<polyline points="${start} ${fv.map((v, i) => `${x(off + i)},${y(v)}`).join(" ")}" fill="none" stroke="#f08a24" stroke-width="2.5" stroke-dasharray="6 4"/>`;
  }
  const ticks = [0, Math.floor(n / 3), Math.floor(2 * n / 3), n - 1].map(i => `<text x="${x(i)}" y="${H - 6}" text-anchor="middle">${all[i].slice(5)}</text>`).join("");
  el.innerHTML = `<div class="legend"><span><i style="background:#2e9e5b"></i>Actual sales</span>${o.fc ? '<span><i style="background:#f08a24"></i>Forecast</span><span><i style="background:#cdeed9"></i>Likely range (80%)</span>' : ""}</div>
  <svg viewBox="0 0 ${W} ${H}" width="100%" role="img">${g}${ticks}<polyline points="${hp}" fill="none" stroke="#2e9e5b" stroke-width="2.5"/>${fcs}
  <rect id="hov" x="${L}" y="${T}" width="${W - L - R}" height="${H - T - B}" fill="transparent"/></svg>`;
  const svg = $("svg", el), tip = $("#tip");
  svg.addEventListener("mousemove", e => {
    const r = svg.getBoundingClientRect(), px = (e.clientX - r.left) / r.width * W;
    const i = Math.max(0, Math.min(n - 1, Math.round((px - L) / (W - L - R) * (n - 1))));
    const isF = i >= hd.length, v = isF ? fv[i - hd.length] : hv[i];
    tip.style.display = "block"; tip.style.left = e.clientX + 12 + "px"; tip.style.top = e.clientY + 12 + "px";
    tip.textContent = `${all[i]} · ${isF ? "forecast " : ""}${fmt(Math.round(v))} units`;
  });
  svg.addEventListener("mouseleave", () => tip.style.display = "none");
}

/* ---------- helpers ---------- */
const pill = s => {
  const c = s === "OK" ? "" : (s === "Order soon" ? "warn" : (s === "No stock data" || s === "Overstock" ? "mute" : "bad"));
  return `<span class="pill ${c}">${esc(s)}</span>`;
};
function emptyState() {
  return `<div class="empty"><h2>Upload your sales or stock file to begin</h2>
  <p>Excel (.xlsx) or CSV from any company. I will find the right columns, remove duplicates and show only <b>your file's</b> data here and in the chat.</p>
  <button class="btn" onclick="go('upload')">Upload file</button> &nbsp; <button class="btn ghost" onclick="loadSample()">Try with sample data</button></div>`;
}
async function loadSample() { await api("/api/sample", { method: "POST" }); await refreshState(); go("overview"); }

async function refreshState() {
  S.state = await api("/api/state");
  const s = S.state, c = $("#dscard");
  c.innerHTML = s.has_data
    ? `<b>${esc(s.files.map(f => f.file).join(" + "))}</b><i>${fmt(s.products)} products · ${fmt(s.shops)} shop(s)<br>${s.date_from} → ${s.date_to}</i><br><i>Dashboard &amp; chat use only this file</i>`
    : "No file loaded";
}
function go(p) {
  S.page = p;
  document.querySelectorAll(".nav[data-p]").forEach(b => b.classList.toggle("on", b.dataset.p === p));
  render();
}
document.querySelectorAll(".nav[data-p]").forEach(b => b.onclick = () => go(b.dataset.p));

function topbar(title, withFilters = true) {
  const s = S.state;
  const shops = s.shop_list && s.shop_list.length > 1 ? `<select id="shop"><option value="">All shops</option>${s.shop_list.map(x => `<option value="${esc(x.id)}" ${S.shop === x.id ? "selected" : ""}>${esc(x.name)}</option>`).join("")}</select>` : "";
  const days = withFilters ? `<select id="days">${[[7, "Last 7 days"], [30, "Last 30 days"], [90, "Last 90 days"]].map(([d, l]) => `<option value="${d}" ${S.days == d ? "selected" : ""}>${l}</option>`).join("")}</select>` : "";
  return `<div class="top"><h1>${title}</h1>${shops}${days}<button class="btn" onclick="go('upload')">Upload new file</button></div>`;
}
function bindFilters() {
  const a = $("#shop"), b = $("#days");
  if (a) a.onchange = () => { S.shop = a.value; render(); };
  if (b) b.onchange = () => { S.days = +b.value; render(); };
}

/* ---------- pages ---------- */
async function render() {
  const m = $("#main");
  if (!S.state) await refreshState();
  if (!S.state.has_data && S.page !== "upload") { m.innerHTML = emptyState(); return; }
  m.innerHTML = `<div class="small">Loading…</div>`;
  try {
    if (S.page === "overview") await pageOverview(m);
    else if (S.page === "products") await pageProducts(m);
    else if (S.page === "ask") pageAsk(m);
    else pageUpload(m);
  } catch (e) { m.innerHTML = `<div class="note err">Something went wrong: ${esc(e.message)}</div>`; }
}

async function pageOverview(m) {
  const o = await api(`/api/overview?shop=${encodeURIComponent(S.shop)}&days=${S.days}`);
  const k = o.kpis, hasStock = k.stock_units != null;
  const maxU = Math.max(1, ...o.fast.map(r => r.units));
  m.innerHTML = topbar("Overview") + `
  <div class="kpis">
    ${k.revenue != null ? `<div class="kpi"><div class="l">Revenue (last ${S.days} days)</div><div class="v">${money(k.revenue)}</div></div>` : ""}
    <div class="kpi"><div class="l">Units sold (last ${S.days} days)</div><div class="v">${fmt(k.units)}</div></div>
    <div class="kpi"><div class="l">Products sold</div><div class="v">${fmt(k.products)}</div></div>
    ${hasStock ? `<div class="kpi"><div class="l">Stock in hand (units)</div><div class="v">${fmt(k.stock_units)}</div></div>
    <div class="kpi ${k.to_order ? "warn" : ""}"><div class="l">Products to order</div><div class="v">${fmt(k.to_order)}</div></div>
    <div class="kpi ${k.out_of_stock ? "bad" : ""}"><div class="l">Out of stock</div><div class="v">${fmt(k.out_of_stock)}</div></div>` : ""}
  </div>
  ${hasStock ? "" : `<div class="note">Your file has no stock numbers, so I can show sales and forecast but not "what to order". Upload a stock file to turn that on.</div>`}
  <div class="grid">
    <div class="card"><h2>Sales &amp; forecast</h2><div class="sub">Units per day. Forecast is for the next 14 days after ${o.period.to}.</div><div id="chart"></div></div>
    <div class="card"><h2>Fast-selling products</h2><div class="sub">Last ${S.days} days · click a product for details</div>
      ${o.fast.slice(0, 6).map((r, i) => `<div class="rank" data-sku="${esc(r.sku)}"><div class="no">${i + 1}</div><div class="nm"><b>${esc(r.name)}</b><span>${fmt(r.units)} units${r.revenue != null ? " · " + money(r.revenue) : ""}</span></div><div style="width:70px" class="bar"><i style="width:${r.units / maxU * 100}%"></i></div></div>`).join("")}
    </div>
  </div>
  ${hasStock ? `<div class="card"><h2>What to order — from ${o.tomorrow_date} onwards</h2>
    <div class="sub">Order = expected sales for the next ${o.settings.lead_time_days + o.settings.safety_days} days (${o.settings.lead_time_days} days delivery + ${o.settings.safety_days} safety) minus stock in hand. <a href="#" id="chg">Change</a></div>
    ${o.orders.length ? `<table><tr><th>Product</th><th class="n">Stock now</th><th class="n">Expected tomorrow</th><th class="n">Next 7 days</th><th class="n">Order quantity</th><th>Status</th></tr>
    ${o.orders.map(r => `<tr class="click" data-sku="${esc(r.sku)}"><td><b>${esc(r.name)}</b></td><td class="n">${fmt(r.stock)}</td><td class="n">${r.tomorrow.toFixed(0)}</td><td class="n">${fmt(r.next7)}</td><td class="n"><b>${fmt(r.order)}</b></td><td>${pill(r.status)}</td></tr>`).join("")}</table>`
      : `<div class="note ok">Nothing to order right now — stock covers expected sales for every product.</div>`}</div>` : ""}`;
  bindFilters();
  if (o.trend.dates.length) lineChart($("#chart"), { hist: { dates: o.trend.dates, vals: o.trend.units }, fc: o.forecast && { dates: o.forecast.dates, vals: o.forecast.forecast, lo: o.forecast.lower, hi: o.forecast.upper } });
  document.querySelectorAll("[data-sku]").forEach(el => el.onclick = () => openProduct(el.dataset.sku));
  const chg = $("#chg"); if (chg) chg.onclick = e => { e.preventDefault(); settingsDialog(o.settings); };
}

function settingsDialog(s) {
  const lt = prompt("Supplier delivery time (days)?", s.lead_time_days); if (lt === null) return;
  const sf = prompt("Safety days (extra buffer)?", s.safety_days); if (sf === null) return;
  api("/api/settings", { method: "POST", body: JSON.stringify({ lead_time_days: +lt, safety_days: +sf }) }).then(() => render());
}

async function pageProducts(m) {
  const d = await api(`/api/products?shop=${encodeURIComponent(S.shop)}&days=${S.days}`);
  S.rows = d.rows;
  m.innerHTML = topbar("Products") + `<div class="card"><div style="display:flex;gap:10px;align-items:center;margin-bottom:10px"><input type="text" id="q" placeholder="Search product…" style="width:260px"><span class="small">${d.rows.length} products · click any row to see how much it sold, its revenue and its forecast</span></div><div id="tbl"></div></div>`;
  bindFilters();
  const draw = () => {
    const t = $("#q").value.toLowerCase();
    const rows = S.rows.filter(r => r.name.toLowerCase().includes(t) || String(r.sku).toLowerCase().includes(t));
    $("#tbl").innerHTML = `<table><tr><th>Product</th><th>Category</th><th class="n">Units sold</th>${d.has_revenue ? '<th class="n">Revenue</th>' : ""}<th class="n">Per day</th>${d.has_stock ? '<th class="n">Stock</th>' : ""}<th class="n">Next 7 days</th>${d.has_stock ? '<th class="n">Order</th><th>Status</th>' : ""}</tr>
    ${rows.map(r => `<tr class="click" data-sku="${esc(r.sku)}"><td><b>${esc(r.name)}</b></td><td>${esc(r.category || "")}</td><td class="n">${fmt(r.units)}</td>${d.has_revenue ? `<td class="n">${money(r.revenue)}</td>` : ""}<td class="n">${r.per_day}</td>${d.has_stock ? `<td class="n">${fmt(r.stock)}</td>` : ""}<td class="n">${fmt(r.next7)}</td>${d.has_stock ? `<td class="n"><b>${fmt(r.order)}</b></td><td>${pill(r.status)}</td>` : ""}</tr>`).join("")}</table>`;
    document.querySelectorAll("#tbl [data-sku]").forEach(el => el.onclick = () => openProduct(el.dataset.sku));
  };
  $("#q").oninput = draw; draw();
}

async function openProduct(sku) {
  const dr = $("#drawer"), bg = $("#dbg");
  dr.innerHTML = `<div class="small">Loading…</div>`; dr.classList.add("on"); bg.classList.add("on");
  const close = () => { dr.classList.remove("on"); bg.classList.remove("on"); };
  bg.onclick = close;
  try {
    const p = await api(`/api/product?sku=${encodeURIComponent(sku)}&shop=${encodeURIComponent(S.shop)}&days=${S.days}`);
    const o = p.order, f = p.forecast;
    dr.innerHTML = `<button class="close" id="x">✕</button><h2>${esc(p.name)}</h2><div class="small">${esc(p.category || "")} ${p.price != null ? "· price ≈ " + money(p.price) : ""} · code ${esc(p.sku)}</div>
    <div class="pgrid">
      <div class="mini"><div class="l">Sold (whole file)</div><div class="v">${fmt(p.sold_total.units)} units</div><div class="s">${p.first_sale} → ${p.last_date}</div></div>
      <div class="mini"><div class="l">Revenue (whole file)</div><div class="v">${p.sold_total.revenue != null ? money(p.sold_total.revenue) : "—"}</div><div class="s">${p.sold_total.revenue == null ? "no price/amount column in file" : ""}</div></div>
      <div class="mini"><div class="l">Last ${p.sold_recent.days} days</div><div class="v">${fmt(p.sold_recent.units)} units</div><div class="s">${p.sold_recent.revenue != null ? money(p.sold_recent.revenue) : ""}</div></div>
      <div class="mini"><div class="l">Stock now</div><div class="v">${o.stock != null ? fmt(o.stock) : "—"}</div><div class="s">${o.cover_days != null ? "≈ " + o.cover_days + " days of sales" : ""}</div></div>
      <div class="mini hl"><div class="l">Forecast: next 7 days</div><div class="v">${fmt(f.next7)} units</div><div class="s">${f.revenue_next7 != null ? "≈ " + money(f.revenue_next7) + " · " : ""}tomorrow ≈ ${o.tomorrow.toFixed(0)}</div></div>
      <div class="mini hl"><div class="l">Suggested order</div><div class="v">${o.order != null ? fmt(o.order) : "—"}</div><div class="s">${o.order != null ? pill(o.status) : "no stock data in file"}</div></div>
    </div>
    <div class="card"><h2 style="font-size:14px">Last 90 days and next 14 days</h2><div id="pchart"></div></div>
    ${p.by_shop.length > 1 ? `<div class="card" style="margin-top:12px"><h2 style="font-size:14px">By shop</h2><table><tr><th>Shop</th><th class="n">Units</th><th class="n">Revenue</th><th class="n">Stock</th></tr>${p.by_shop.map(b => `<tr><td>${esc(b.shop)}</td><td class="n">${fmt(b.units)}</td><td class="n">${b.revenue != null ? money(b.revenue) : "—"}</td><td class="n">${fmt(b.stock)}</td></tr>`).join("")}</table></div>` : ""}
    <div class="note" style="margin-top:12px"><b>How this forecast was made:</b> ${esc(p.model_explanation || p.model)}${p.accuracy_pct != null ? ` In a back-test it was about ${p.accuracy_pct}% accurate.` : ""}<br>${p.notes.map(esc).join("<br>")}
    <br>Order = demand for ${o.need != null ? p.settings.lead_time_days + p.settings.safety_days : ""} days (${fmt(o.need)} units) − stock.</div>`;
    $("#x").onclick = close;
    lineChart($("#pchart"), { hist: { dates: p.history.dates, vals: p.history.units }, fc: { dates: f.dates, vals: f.units, lo: f.lower, hi: f.upper } });
  } catch (e) { dr.innerHTML = `<button class="close" id="x">✕</button><div class="note err">${esc(e.message)}</div>`; $("#x").onclick = close; }
}

function pageAsk(m) {
  m.innerHTML = topbar("Ask the assistant", false) + `<div class="card chat"><div class="small">I answer only from your uploaded file: <b>${esc(S.state.files.map(f => f.file).join(" + "))}</b></div>
  <div class="chips">${["Which products sell fastest?", "What should I order for tomorrow?", "Total sales last month"].map(t => `<button class="chip">${t}</button>`).join("")}</div>
  <div class="msgs" id="msgs"></div><div class="inbar"><input type="text" id="ci" placeholder="e.g. How much stock of ${esc(S.state.sample_name || "a product name")}? or Forecast for …"><button class="btn" id="send">Send</button></div></div>`;
  $("#main .top").querySelectorAll("select,.btn").forEach(x => x.style.display = "none");
  const box = $("#msgs");
  const tbl = t => t && t.length ? `<table style="margin:8px 0;font-size:13px"><tr>${Object.keys(t[0]).map(k => `<th>${esc(k)}</th>`).join("")}</tr>${t.map(r => `<tr>${Object.values(r).map(v => `<td>${esc(v)}</td>`).join("")}</tr>`).join("")}</table>` : "";
  const draw = () => { box.innerHTML = S.chat.map(c => `<div class="m ${c.r}" style="max-width:92%">${c.title ? `<b>${esc(c.title)}</b>` : ""}${tbl(c.table)}${esc(c.t)}</div>`).join(""); box.scrollTop = box.scrollHeight; };
  const send = async t => {
    t = t.trim(); if (!t) return; S.chat.push({ r: "u", t }); draw(); $("#ci").value = "";
    try { const a = await api("/api/chat", { method: "POST", body: JSON.stringify({ question: t }) }); S.chat.push({ r: "a", t: a.text, title: a.title, table: a.table }); }
    catch (e) { S.chat.push({ r: "a", t: "Error: " + e.message }); }
    draw();
  };
  $("#send").onclick = () => send($("#ci").value);
  $("#ci").onkeydown = e => { if (e.key === "Enter") send($("#ci").value); };
  document.querySelectorAll(".chip").forEach(c => c.onclick = () => send(c.textContent));
  if (!S.chat.length) S.chat.push({ r: "a", t: "Hi! Ask me about the products in your file — how much they sold, revenue, current stock, forecast, or what to order." });
  draw();
}

const LABEL = { date: "Date", store_id: "Shop / branch", store_name: "Shop name", sku: "Product code", product_name: "Product name", units_sold: "Quantity sold", unit_price: "Price per unit", revenue: "Amount / revenue", stock_on_hand: "Stock in hand", category: "Category", unit_cost: "Cost price", lead_time_days: "Delivery days", reorder_point: "Reorder level", city: "City" };
const KIND = { sales: "Sales file", inventory: "Stock file", combined: "Sales + stock in one file", products: "Product list", stores: "Shop list" };

function pageUpload(m) {
  m.innerHTML = topbar("Upload your file", false) + `<div class="card"><div class="drop" id="drop"><h2>Drop your Excel / CSV here</h2><p class="small">Sales file, stock file, or both in one. Column names can be anything — I will match them.</p><input type="file" id="file" accept=".csv,.xlsx,.xlsm"></div>
  <div id="prev"></div></div><p class="small">Uploading a sales file replaces the current dataset. (Working with several datasets together will come later.)</p>`;
  $("#main .top .btn").style.display = "none";
  const dz = $("#drop"), fi = $("#file");
  dz.ondragover = e => { e.preventDefault(); dz.classList.add("hv"); };
  dz.ondragleave = () => dz.classList.remove("hv");
  dz.ondrop = e => { e.preventDefault(); dz.classList.remove("hv"); if (e.dataTransfer.files[0]) preview(e.dataTransfer.files[0]); };
  fi.onchange = () => fi.files[0] && preview(fi.files[0]);
}
async function preview(file, sheet) {
  const box = $("#prev"); box.innerHTML = `<div class="small">Reading ${esc(file.name)}…</div>`;
  S.pending = file;
  try {
    const p = await api("/api/preview", { method: "POST", body: file, headers: { "X-File-Name": file.name, "X-Sheet": sheet || "" } });
    S.prev = p;
    const opts = (sel) => `<option value="">— not in my file —</option>` + p.columns.map(c => `<option ${c === sel ? "selected" : ""}>${esc(c)}</option>`).join("");
    const kindSel = `<select id="kind">${Object.entries(KIND).map(([k, v]) => `<option value="${k}" ${k === p.dataset ? "selected" : ""}>${v}</option>`).join("")}</select>`;
    box.innerHTML = `<h2 style="margin-top:18px">Check the column matching</h2>
    <div class="small">${fmt(p.rows)} rows found${p.sheet ? ` in sheet “${esc(p.sheet)}”` : ""}${p.header_row > 1 ? ` (column names found on row ${p.header_row})` : ""}. I think this is: ${kindSel}
    ${p.sheets && p.sheets.length > 1 ? ` Sheet: <select id="sheet">${p.sheets.map(s => `<option ${s === p.sheet ? "selected" : ""}>${esc(s)}</option>`).join("")}</select>` : ""}</div>
    ${p.missing.length ? `<div class="note">Still needed from your file: <b>${p.missing.map(esc).join(", ")}</b>. Pick the right column below.</div>` : `<div class="note ok">All the important columns were found. You can change any match below.</div>`}
    <div id="maps"></div>
    <div class="small" style="margin:10px 0">First rows of your file:</div><div style="overflow:auto"><table><tr>${p.columns.map(c => `<th>${esc(c)}</th>`).join("")}</tr>${p.sample.map(r => `<tr>${p.columns.map(c => `<td>${esc(r[c])}</td>`).join("")}</tr>`).join("")}</table></div>
    <div style="margin-top:14px"><button class="btn" id="go">Load &amp; show dashboard</button> <span id="msg" class="small"></span></div>`;
    const drawMaps = () => {
      const kind = $("#kind").value, inv = {}; Object.entries(p.mapping).forEach(([f, c]) => inv[f] = c);
      const fields = p.fields_by_kind ? p.fields_by_kind[kind] : p.fields;
      $("#maps").innerHTML = fields.map(f => `<div class="maprow"><div>${LABEL[f] || f}</div><select data-f="${f}">${opts(inv[f])}</select><div>${inv[f] ? '<span class="pill">matched</span>' : ""}</div></div>`).join("");
    };
    drawMaps();
    $("#kind").onchange = async () => {
      const r = await api("/api/preview?kind=" + $("#kind").value, { method: "POST", body: file, headers: { "X-File-Name": file.name, "X-Sheet": p.sheet || "", "X-Dataset": $("#kind").value } });
      S.prev = r; Object.assign(p, r); box.innerHTML = ""; renderPreviewAgain(file, r);
    };
    const sh = $("#sheet"); if (sh) sh.onchange = () => preview(file, sh.value);
    $("#go").onclick = () => doLoad(file, p);
  } catch (e) { box.innerHTML = `<div class="note err">${esc(e.message)}</div>`; }
}
function renderPreviewAgain(file) { preview(file, S.prev.sheet); }
async function doLoad(file, p) {
  const mapping = {}; document.querySelectorAll("#maps select").forEach(s => { if (s.value) mapping[s.dataset.f] = s.value; });
  const msg = $("#msg"); msg.textContent = "Loading…"; $("#go").disabled = true;
  try {
    const r = await api("/api/upload", { method: "POST", body: file, headers: { "X-File-Name": file.name, "X-Dataset": $("#kind").value, "X-Sheet": p.sheet || "", "X-Mapping": JSON.stringify(mapping) } });
    S.chat = []; await refreshState();
    const reps = r.reports.map(x => `<div class="note ok"><b>${esc(KIND[x.dataset] || x.dataset)}</b>: ${fmt(x.rows_out)} rows loaded of ${fmt(x.rows_in)}. Duplicates removed: ${fmt(x.duplicates_removed)}. Rows with problems skipped: ${fmt(x.rejected_count)}.
      ${x.rejected.slice(0, 5).map(j => `<br>• row ${j.row}: ${esc(j.reason)}`).join("")}${x.warnings.concat(x.load_warnings || []).map(w => `<br>• ${esc(w)}`).join("")}</div>`).join("");
    $("#prev").innerHTML = reps + `<button class="btn" onclick="go('overview')">Open dashboard</button>`;
  } catch (e) { msg.innerHTML = `<span style="color:#d9473d">${esc(e.message)}</span>`; $("#go").disabled = false; }
}

refreshState().then(render);
