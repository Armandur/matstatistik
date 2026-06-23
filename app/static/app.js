"use strict";

const $ = (s) => document.querySelector(s);
const esc = (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
const kr = (n) => (n == null ? "-" : n.toFixed(2).replace(".", ",") + " kr");
const num = (n) => (n == null ? "-" : n.toLocaleString("sv-SE"));

async function get(url) {
  const r = await fetch(url);
  if (!r.ok) throw new Error(url + " -> " + r.status);
  return r.json();
}

function cacheText(sec) {
  if (sec == null) return "";
  if (sec < 90) return `Data laddad nyss`;
  return `Data cachad för ${Math.round(sec / 60)} min sedan`;
}

async function loadSummary() {
  const d = await get("/api/summary");
  $("#cacheInfo").textContent =
    `${num(d.total_matched_eans)} varor matchar minst en annan kedja · ${cacheText(d.cache_age_seconds)}`;
  $("#summaryCards").innerHTML = d.chains
    .map(
      (c) => `<div class="card" style="--c:${c.color}">
        <div class="name">${esc(c.label)}</div>
        <div class="big">${num(c.products)}</div>
        <div class="row"><span>varor</span><span>snitt ${kr(c.avg_price)}</span></div>
        <div class="row"><span>matchade</span><span>${num(c.matched)}</span></div>
      </div>`
    )
    .join("");
}

async function loadH2H() {
  const d = await get("/api/head-to-head");
  const max = Math.max(...d.chains.map((c) => c.win_rate || 0), 1);
  $("#winRates").innerHTML = d.chains
    .filter((c) => c.participations > 0)
    .map(
      (c) => `<div class="wr">
        <span class="lbl">${esc(c.label)}</span>
        <span class="bar"><span class="fill" style="width:${((c.win_rate || 0) / max) * 100}%;background:${c.color}"></span></span>
        <span class="val"><b>${c.win_rate == null ? "-" : c.win_rate + " %"}</b> · ${num(c.wins)}/${num(c.participations)}</span>
      </div>`
    )
    .join("");
  $("#pairs").innerHTML = d.pairs
    .map((p) => {
      const tot = p.a_cheaper + p.b_cheaper + p.tie || 1;
      const bPct = (100 * p.b_cheaper / p.n).toFixed(1);
      return `<div class="pair">
        <div class="head"><span class="vs">${esc(p.a_label)} vs ${esc(p.b_label)}</span><span class="n">${num(p.n)} varor</span></div>
        <div class="split">
          <span style="width:${(p.a_cheaper / tot) * 100}%;background:#6ea8fe" title="${esc(p.a_label)} billigare: ${p.a_cheaper}"></span>
          <span style="width:${(p.tie / tot) * 100}%;background:#555" title="Lika: ${p.tie}"></span>
          <span style="width:${(p.b_cheaper / tot) * 100}%;background:#f0a868" title="${esc(p.b_label)} billigare: ${p.b_cheaper}"></span>
        </div>
        <div class="gap">${esc(p.a_label)} billigast ${p.a_cheaper_pct} % &middot; ${esc(p.b_label)} ${bPct} % &middot; snittskillnad ${p.avg_gap_pct} %</div>
      </div>`;
    })
    .join("");
}

async function loadCategories() {
  const d = await get("/api/categories");
  const sel = $("#catFilter");
  for (const c of d.categories) {
    const o = document.createElement("option");
    o.value = c.category;
    o.textContent = `${c.label} (${c.groups})`;
    sel.appendChild(o);
  }
  $("#catTable").innerHTML = `<table>
    <thead><tr><th>Kategori</th><th class="num">Matchade varor</th><th>Billigast oftast</th><th>Fördelning</th><th class="num">Median-prisspann</th></tr></thead>
    <tbody>${d.categories
      .map(
        (c) => `<tr>
          <td class="lead">${esc(c.label)}</td>
          <td class="num">${num(c.groups)}</td>
          <td>${c.leader_label ? esc(c.leader_label) : "-"}</td>
          <td><div class="chips">${c.wins
            .map((w) => `<span class="chip"><span class="dot" style="background:${w.color}"></span>${esc(w.label)} ${w.pct} %</span>`)
            .join("")}</div></td>
          <td class="num">${c.median_gap_pct == null ? "-" : c.median_gap_pct + " %"}</td>
        </tr>`
      )
      .join("")}</tbody></table>`;
}

async function loadPriceLevel() {
  const d = await get("/api/price-level");
  const maxPrem = Math.max(...d.chains.map((c) => c.premium_pct || 0), 1);
  $("#levelChains").innerHTML = d.chains
    .map(
      (c) => `<div class="wr">
        <span class="lbl">${esc(c.label)}</span>
        <span class="bar"><span class="fill" style="width:${((c.premium_pct || 0) / maxPrem) * 100}%;background:${c.color}"></span></span>
        <span class="val">index <b>${c.median_index}</b> · ${c.premium_pct > 0 ? "+" + c.premium_pct + " % dyrare" : "billigast"}</span>
      </div>`
    )
    .join("");
  const order = d.chain_order;
  const head =
    `<table class="matrix"><thead><tr><th>Kategori</th>` +
    order.map((ch) => `<th class="num"><span class="dot" style="background:${d.chain_meta[ch].color}"></span>${esc(d.chain_meta[ch].label)}</th>`).join("") +
    `</tr></thead><tbody>`;
  const body = d.categories
    .map(
      (c) => `<tr><td class="lead">${esc(c.label)}</td>${order
        .map((ch) => {
          const v = c.levels[ch];
          return `<td class="num ${ch === c.best ? "best" : ""}">${v == null ? "-" : v}</td>`;
        })
        .join("")}</tr>`
    )
    .join("");
  $("#levelMatrix").innerHTML = head + body + "</tbody></table>";
}

async function loadAssortment() {
  const d = await get("/api/assortment");
  const max = Math.max(...d.chains.map((c) => c.eans), 1);
  $("#breadth").innerHTML = d.chains
    .map(
      (c) => `<div class="wr">
        <span class="lbl">${esc(c.label)}</span>
        <span class="bar"><span class="fill" style="width:${(c.eans / max) * 100}%;background:${c.color}"></span></span>
        <span class="val"><b>${num(c.eans)}</b> · ${c.exclusive_pct} % unika</span>
      </div>`
    )
    .join("");
  const order = d.chain_order;
  const head =
    `<table class="matrix"><thead><tr><th>Kategori</th><th class="num">Totalt</th>` +
    order.map((ch) => `<th class="num"><span class="dot" style="background:${d.chain_meta[ch].color}"></span>${esc(d.chain_meta[ch].label)}</th>`).join("") +
    `</tr></thead><tbody>`;
  const body = d.categories
    .map(
      (c) => `<tr>
        <td class="lead">${esc(c.label)}</td>
        <td class="num">${num(c.total)}</td>
        ${order.map((ch) => `<td class="num ${ch === c.leader ? "best" : ""}">${c.chains[ch] ? num(c.chains[ch]) : "-"}</td>`).join("")}
      </tr>`
    )
    .join("");
  $("#breadthMatrix").innerHTML = head + body + "</tbody></table>";
}

async function loadPrivateLabel() {
  const d = await get("/api/private-label");
  const maxShare = Math.max(...d.chains.map((c) => c.pl_share_pct || 0), 1);
  $("#plChains").innerHTML = d.chains
    .map((c) => {
      const disc =
        c.discount_pct == null
          ? "<span style='color:var(--muted)'>för lite data</span>"
          : `eget märke <b>${c.discount_pct} %</b> billigare` +
            (c.cohorts < 8 ? ` <span style="color:var(--muted)">(osäkert, ${c.cohorts} kat.)</span>` : "");
      return `<div class="wr">
        <span class="lbl">${esc(c.label)}</span>
        <span class="bar"><span class="fill" style="width:${((c.pl_share_pct || 0) / maxShare) * 100}%;background:${c.color}"></span></span>
        <span class="val"><b>${c.pl_share_pct} %</b> eget · ${disc}</span>
      </div>`;
    })
    .join("");
  const order = d.chain_order;
  const head =
    `<table class="matrix"><thead><tr><th>Kategori</th>` +
    order.map((ch) => `<th class="num"><span class="dot" style="background:${d.chain_meta[ch].color}"></span>${esc(d.chain_meta[ch].label)}</th>`).join("") +
    `</tr></thead><tbody>`;
  const body = d.categories
    .map((c) => {
      const best = order.reduce((b, ch) => ((c.shares[ch] ?? -1) > (c.shares[b] ?? -1) ? ch : b), order[0]);
      return `<tr><td class="lead">${esc(c.label)}</td>${order
        .map((ch) => {
          const v = c.shares[ch];
          const cell = v == null ? "-" : v + " %";
          return `<td class="num ${ch === best && v ? "best" : ""}" title="${c.counts[ch]} varor">${cell}</td>`;
        })
        .join("")}</tr>`;
    })
    .join("");
  $("#plMatrix").innerHTML = head + body + "</tbody></table>";
}

async function loadOrigin() {
  const d = await get("/api/origin");
  const maxSw = Math.max(...d.chains.map((c) => c.swedish_pct || 0), 1);
  $("#originChains").innerHTML = d.chains
    .map((c) => {
      const lowCov = c.coverage_pct != null && c.coverage_pct < 25;
      const cov = `täckning ${c.coverage_pct} %${lowCov ? " ⚠" : ""}`;
      const val = c.swedish_pct == null ? "för lite data" : `<b>${c.swedish_pct} % svenskt</b>`;
      return `<div class="wr">
        <span class="lbl">${esc(c.label)}</span>
        <span class="bar"><span class="fill" style="width:${((c.swedish_pct || 0) / maxSw) * 100}%;background:${c.color};opacity:${lowCov ? 0.45 : 1}"></span></span>
        <span class="val">${val} · <span style="color:var(--muted)">${cov}</span></span>
      </div>`;
    })
    .join("");
  const maxC = Math.max(...d.countries.map((c) => c.count), 1);
  $("#originCountries").innerHTML = d.countries
    .map(
      (c) => `<div class="wr">
        <span class="lbl">${esc(c.name)}</span>
        <span class="bar"><span class="fill" style="width:${(c.count / maxC) * 100}%;background:${c.name === "Sverige" ? "#3ddc84" : "#6ea8fe"}"></span></span>
        <span class="val"><b>${c.pct} %</b> · ${num(c.count)}</span>
      </div>`
    )
    .join("");
  const order = d.chain_order;
  const head =
    `<table class="matrix"><thead><tr><th>Kategori</th>` +
    order.map((ch) => `<th class="num"><span class="dot" style="background:${d.chain_meta[ch].color}"></span>${esc(d.chain_meta[ch].label)}</th>`).join("") +
    `</tr></thead><tbody>`;
  const body = d.categories
    .map((c) => {
      const best = order.reduce((b, ch) => ((c.swedish[ch] ?? -1) > (c.swedish[b] ?? -1) ? ch : b), order[0]);
      return `<tr><td class="lead">${esc(c.label)}</td>${order
        .map((ch) => {
          const v = c.swedish[ch];
          return `<td class="num ${ch === best && v != null ? "best" : ""}" title="${c.counts[ch]} varor med känt ursprung">${v == null ? "-" : v + " %"}</td>`;
        })
        .join("")}</tr>`;
    })
    .join("");
  $("#originMatrix").innerHTML = head + body + "</tbody></table>";
}

async function loadOffers() {
  const d = await get("/api/offers");
  const maxPer = Math.max(...d.chains.map((c) => c.offers_per_store || 0), 1);
  $("#offerPerStore").innerHTML = d.chains
    .map(
      (c) => `<div class="wr">
        <span class="lbl">${esc(c.label)}</span>
        <span class="bar"><span class="fill" style="width:${((c.offers_per_store || 0) / maxPer) * 100}%;background:${c.color}"></span></span>
        <span class="val"><b>${num(c.offers_per_store)}</b> /butik · ${num(c.offers)} totalt</span>
      </div>`
    )
    .join("");
  const maxDepth = Math.max(...d.chains.map((c) => c.depth_pct || 0), 1);
  $("#offerDepth").innerHTML = d.chains
    .map((c) => {
      const depth = c.depth_pct == null ? "<span style='color:var(--muted)'>djup saknas (medlemspris)</span>" : `<b>${c.depth_pct} %</b> djup`;
      return `<div class="wr">
        <span class="lbl">${esc(c.label)}</span>
        <span class="bar"><span class="fill" style="width:${((c.depth_pct || 0) / maxDepth) * 100}%;background:${c.color};opacity:${c.depth_pct == null ? 0.35 : 1}"></span></span>
        <span class="val">${depth} · ${c.member_pct} % medlemspris</span>
      </div>`;
    })
    .join("");
  const maxCat = Math.max(...d.categories.map((c) => c.offers), 1);
  $("#offerCats").innerHTML = `<table>
    <thead><tr><th>Kategori</th><th class="num">Erbjudanden</th><th>Fördelning per kedja</th><th class="num">Snittrabatt</th></tr></thead>
    <tbody>${d.categories
      .map((c) => {
        const chips = c.by_chain
          .map((w) => `<span class="chip"><span class="dot" style="background:${w.color}"></span>${esc(w.label)} ${num(w.n)}</span>`)
          .join("");
        return `<tr>
          <td class="lead">${esc(c.label)}</td>
          <td class="num"><b>${num(c.offers)}</b><br><span class="minibar"><span style="width:${(c.offers / maxCat) * 100}%"></span></span></td>
          <td><div class="chips">${chips}</div></td>
          <td class="num">${c.depth_pct == null ? "-" : c.depth_pct + " %"}</td>
        </tr>`;
      })
      .join("")}</tbody></table>`;
}

const DISP_BUCKET_COLORS = ["#3ddc84", "#9ed36a", "#f0c808", "#f0a868", "#e3603b"]; // liten -> stor spridning

async function loadDispersion() {
  const d = await get("/api/dispersion");
  const maxCv = Math.max(...d.chains.map((c) => c.median_cv_pct), 1);
  $("#dispChains").innerHTML = d.chains
    .map(
      (c) => `<div class="wr">
        <span class="lbl">${esc(c.label)}</span>
        <span class="bar"><span class="fill" style="width:${(c.median_cv_pct / maxCv) * 100}%;background:${c.color}"></span></span>
        <span class="val"><b>±${c.median_cv_pct} %</b> · kvartil ${c.p25_cv_pct}&ndash;${c.p75_cv_pct} % · ${num(c.products)} varor</span>
      </div>`
    )
    .join("");
  $("#dispBuckets").innerHTML = d.chains
    .map((c) => {
      const segs = c.buckets
        .map((b, i) => (b.pct > 0
          ? `<span style="width:${b.pct}%;background:${DISP_BUCKET_COLORS[i]}" title="${esc(b.label)}: ${b.pct} % (${num(b.n)} varor)"></span>`
          : "")).join("");
      return `<div class="dispbuck">
        <div class="head"><span class="vs">${esc(c.label)}</span></div>
        <div class="split">${segs}</div>
      </div>`;
    })
    .join("") +
    `<div class="buck-legend">${d.chains.length ? d.chains[0].buckets
      .map((b, i) => `<span class="lg"><span class="sw" style="background:${DISP_BUCKET_COLORS[i]}"></span>${esc(b.label)}</span>`).join("") : ""}</div>`;
  const meta = d.chain_meta;
  const head =
    `<table class="matrix"><thead><tr><th>Kategori</th>` +
    `<th class="num"><span class="dot" style="background:${meta.ica.color}"></span>ICA</th>` +
    `<th class="num"><span class="dot" style="background:${meta.coop.color}"></span>Coop</th></tr></thead><tbody>`;
  const body = d.categories
    .filter((c) => c.ica.median != null || c.coop.median != null)
    .map((c) => {
      const cell = (x) => (x.median == null ? "-" : `±${x.median} %`);
      const best = (c.ica.median != null && c.coop.median != null)
        ? (c.ica.median < c.coop.median ? "ica" : "coop") : null;
      return `<tr><td class="lead">${esc(c.label)}</td>
        <td class="num ${best === "ica" ? "best" : ""}" title="${num(c.ica.n)} varor">${cell(c.ica)}</td>
        <td class="num ${best === "coop" ? "best" : ""}" title="${num(c.coop.n)} varor">${cell(c.coop)}</td></tr>`;
    })
    .join("");
  $("#dispCats").innerHTML = head + body + "</tbody></table>";
  $("#dispTop").innerHTML = d.chains
    .map(
      (c) => `<div class="geo-chain">
        <h4><span class="dot" style="background:${c.color}"></span>${esc(c.label)}</h4>
        <table class="matrix"><thead><tr><th>Vara</th><th class="num">Billigast&ndash;dyrast butik</th>
          <th class="num">Spridning</th><th class="num">Butiker</th></tr></thead>
        <tbody>${c.top
          .map((t) => `<tr>
            <td class="lead">${esc(t.name || "(namnlös)")} <span class="tag">${esc(t.category_label)}</span></td>
            <td class="num">${kr(t.min)} &ndash; ${kr(t.max)}</td>
            <td class="num"><b>±${t.cv_pct} %</b></td>
            <td class="num">${num(t.stores)}</td></tr>`)
          .join("")}</tbody></table></div>`
    )
    .join("");
}

async function loadRepricing() {
  const d = await get("/api/repricing");
  $("#repWindow").textContent = d.window.from ? `Fönster: ${d.window.from} – ${d.window.to}.` : "";
  $("#repChains").innerHTML = d.chains
    .map((c) => {
      const tot = c.changes || 1;
      const up = c.median_increase_pct == null ? "-" : "+" + c.median_increase_pct + " %";
      // sänkningar lagras negativa; visa absolutbelopp så "sänkningar (median X %)" inte dubbel-negerar
      const down = c.median_decrease_pct == null ? "-" : Math.abs(c.median_decrease_pct) + " %";
      return `<div class="pair">
        <div class="head"><span class="vs"><span class="dot" style="background:${c.color}"></span>${esc(c.label)}</span>
          <span class="n">${num(c.products_repriced)} varor bytte pris</span></div>
        <div class="split">
          <span style="width:${(c.increases / tot) * 100}%;background:#e3603b" title="Höjningar: ${c.increases}"></span>
          <span style="width:${(c.decreases / tot) * 100}%;background:#3ddc84" title="Sänkningar: ${c.decreases}"></span>
        </div>
        <div class="gap">${num(c.increases)} höjningar (median ${up}) &middot; ${num(c.decreases)} sänkningar (median ${down})</div>
      </div>`;
    })
    .join("");
  const moverTable = (movers, sign) =>
    `<table class="matrix"><tbody>${movers
      .map((m) => `<tr>
        <td class="lead">${esc(m.name || "(namnlös)")} <span class="tag">${esc(m.category_label)}</span></td>
        <td class="num">${kr(m.from)} &rarr; ${kr(m.to)}</td>
        <td class="num" style="color:${sign > 0 ? "#e3603b" : "#3ddc84"}"><b>${m.pct > 0 ? "+" : ""}${m.pct} %</b></td>
      </tr>`)
      .join("")}</tbody></table>`;
  $("#repMovers").innerHTML = d.chains
    .map(
      (c) => `<div class="geo-chain">
        <h4><span class="dot" style="background:${c.color}"></span>${esc(c.label)}</h4>
        <div class="movers2">
          <div><div class="mlbl">Största höjningar</div>${moverTable(c.up_movers, 1)}</div>
          <div><div class="mlbl">Största sänkningar</div>${moverTable(c.down_movers, -1)}</div>
        </div>
      </div>`
    )
    .join("");
}

let prodOffset = 0;
const PAGE = 100;

async function loadProducts(reset = true) {
  if (reset) prodOffset = 0;
  const cat = $("#catFilter").value;
  const sort = $("#sortSel").value;
  const d = await get(`/api/products?sort=${sort}&limit=${PAGE}&offset=${prodOffset}${cat ? "&category=" + cat : ""}`);
  $("#prodCount").textContent = `${num(d.total)} matchade varor`;
  const rowsHtml = d.rows
    .map(
      (r) => `<tr>
        <td>
          <div class="lead">${esc(r.name || "(namnlös)")}</div>
          <div><span class="tag">${esc(r.category_label)}</span> ${r.manufacturer ? esc(r.manufacturer) : ""}</div>
        </td>
        <td><div class="chips">${r.prices
          .map((p) => `<span class="chip ${p.cheapest ? "win" : ""}"><span class="dot" style="background:${p.color}"></span>${esc(p.label)} <b>${kr(p.price)}</b></span>`)
          .join("")}</div></td>
        <td class="num"><span class="pct">${r.spread_pct == null ? "-" : "+" + r.spread_pct + " %"}</span><br><span style="color:var(--muted)">${kr(r.spread)}</span></td>
      </tr>`
    )
    .join("");
  const head = `<table><thead><tr><th>Vara</th><th>Pris per kedja (grön = billigast)</th><th class="num">Skillnad</th></tr></thead><tbody>`;
  if (reset) {
    $("#prodTable").innerHTML = head + rowsHtml + "</tbody></table>";
  } else {
    $("#prodTable tbody").insertAdjacentHTML("beforeend", rowsHtml);
  }
  prodOffset += d.rows.length;
  $("#moreBtn").hidden = prodOffset >= d.total;
}

$("#catFilter").addEventListener("change", () => loadProducts(true));
$("#sortSel").addEventListener("change", () => loadProducts(true));
$("#moreBtn").addEventListener("click", () => loadProducts(false));

// --- Trender (pris över tid) ---
let trendsLoaded = false;
let productChart = null, indexChart = null, activityChart = null;
const dayLabel = (iso) => iso.slice(5); // "MM-DD"
const destroyChart = (c) => { if (c) c.destroy(); };

function lineOpts(yTitle) {
  return {
    responsive: true, maintainAspectRatio: false,
    interaction: { mode: "index", intersect: false },
    plugins: { legend: { labels: { color: "#cdd3da", boxWidth: 12, usePointStyle: true } } },
    scales: {
      x: { ticks: { color: "#9aa3ad", maxRotation: 0, autoSkip: true }, grid: { color: "rgba(255,255,255,0.06)" } },
      y: { title: { display: !!yTitle, text: yTitle, color: "#9aa3ad" }, ticks: { color: "#9aa3ad" }, grid: { color: "rgba(255,255,255,0.06)" } },
    },
  };
}

async function loadTrends() {
  const [idx, act, hm] = await Promise.all([
    get("/api/trends/price-index"), get("/api/trends/activity"), get("/api/trends/category-heatmap"),
  ]);
  if (idx.dates.length) {
    $("#trendsWindow").textContent = `Fönster: ${idx.dates[0]} – ${idx.dates[idx.dates.length - 1]}.`;
    $("#trendsBasket").textContent = "Aktiv korg: " + idx.series.map((s) => `${s.label} ${num(s.basket)} varor`).join(" · ") + ".";
  }
  renderIndexChart(idx);
  renderActivityChart(act);
  renderHeatmap(hm);
}

function renderIndexChart(d) {
  destroyChart(indexChart);
  indexChart = new Chart($("#indexChart"), {
    type: "line",
    data: { labels: d.dates.map(dayLabel), datasets: d.series.map((s) => ({
      label: s.label, data: s.index, borderColor: s.color, backgroundColor: s.color,
      borderWidth: 2, pointRadius: 0, tension: 0.15, spanGaps: true })) },
    options: lineOpts("Index (start = 100)"),
  });
}

function renderActivityChart(d) {
  // Hoppa över onboarding-dagarna (baslinje-skrivningar, 11k+ spik som spränger skalan)
  const skip = new Set(d.onboarding || []);
  const keep = d.dates.map((x, i) => (skip.has(x) ? -1 : i)).filter((i) => i >= 0);
  const dates = keep.map((i) => d.dates[i]);
  destroyChart(activityChart);
  activityChart = new Chart($("#activityChart"), {
    type: "line",
    data: { labels: dates.map(dayLabel), datasets: d.series.map((s) => ({
      label: s.label, data: keep.map((i) => s.counts[i]), borderColor: s.color, backgroundColor: s.color,
      borderWidth: 2, pointRadius: 2, tension: 0.15 })) },
    options: lineOpts("Varor som bytte pris"),
  });
}

function heatColor(v) {
  if (v == null) return "transparent";
  const t = Math.min(1, Math.abs(v) / 8); // mätta vid ±8 %
  return v > 0 ? `rgba(227,96,59,${0.12 + 0.78 * t})` : `rgba(31,157,87,${0.12 + 0.78 * t})`;
}

function renderHeatmap(d) {
  if (!d.categories.length) { $("#catHeatmap").innerHTML = '<p class="sub">Ingen data ännu.</p>'; return; }
  const head = `<tr><th class="hm-cat"></th>${d.dates.map((x) => `<th class="hm-day">${dayLabel(x)}</th>`).join("")}</tr>`;
  const rows = d.categories.map((c) => {
    const cells = c.deltas.map((v, i) => {
      const m = c.movers ? c.movers[i] : 0;
      const title = v == null ? `${c.label} ${d.dates[i]}: ingen omprissättning`
        : `${c.label} ${d.dates[i]}: ${v > 0 ? "+" : ""}${v} % (${m} varor)`;
      return `<td class="hm-cell" style="background:${heatColor(v)}" title="${esc(title)}"></td>`;
    }).join("");
    return `<tr><td class="hm-cat">${esc(c.label)} <span class="muted">${num(c.n)}</span></td>${cells}</tr>`;
  }).join("");
  $("#catHeatmap").innerHTML = `<table class="heatmap">${head}${rows}</table>`;
}

// Produktsök -> prisbana
let searchTimer = null;
$("#prodSearch").addEventListener("input", (e) => {
  clearTimeout(searchTimer);
  const q = e.target.value.trim();
  if (q.length < 2) { $("#prodSearchResults").innerHTML = ""; $("#prodSearchCount").textContent = ""; return; }
  searchTimer = setTimeout(() => doProductSearch(q).catch((err) => console.error(err)), 250);
});

async function doProductSearch(q) {
  const d = await get("/api/trends/product-search?q=" + encodeURIComponent(q));
  $("#prodSearchCount").textContent = d.results.length ? `${d.results.length} träffar` : "inga träffar";
  $("#prodSearchResults").innerHTML = d.results.map((r) => `
    <button class="search-hit" data-ean="${esc(r.ean)}">
      <span class="hit-name">${esc(r.name)}</span>
      <span class="hit-meta"><span class="tag">${esc(r.category_label)}</span>
        ${r.chains.map((c) => `<span class="dot" style="background:${c.color}" title="${esc(c.label)}"></span>`).join("")}</span>
    </button>`).join("");
  $("#prodSearchResults").querySelectorAll(".search-hit").forEach((b) =>
    b.addEventListener("click", () => showProductSeries(b.dataset.ean).catch((err) => console.error(err))));
}

async function showProductSeries(ean) {
  $("#productChartHint").textContent = "Laddar…";
  const d = await get("/api/trends/product-series?ean=" + encodeURIComponent(ean));
  if (!d.dates.length) { $("#productChartHint").textContent = "Ingen prishistorik för den varan."; return; }
  $("#productChartHint").textContent = d.name || "";
  destroyChart(productChart);
  productChart = new Chart($("#productChart"), {
    type: "line",
    data: { labels: d.dates.map(dayLabel), datasets: d.series.map((s) => ({
      label: s.label, data: s.prices, borderColor: s.color, backgroundColor: s.color,
      borderWidth: 2, pointRadius: 2, stepped: true, spanGaps: false })) },
    options: lineOpts("Pris (kr)"),
  });
}

// --- Geografi ---
// Index-bar: 100 = kedjenorm. Skala 90-115 -> 0-100% bredd så små skillnader syns.
function idxBar(index, color, dim) {
  const w = Math.max(0, Math.min(100, ((index - 90) / 25) * 100));
  return `<span class="bar idxbar"><span class="ref"></span><span class="fill" style="width:${w}%;background:${color};opacity:${dim ? 0.4 : 1}"></span></span>`;
}

function renderPriceUrban(d) {
  $("#geoIdxUpdated").textContent = d.updated ? "Prisindex uppdaterat " + d.updated.slice(0, 10) : "";
  $("#geoPriceUrban").innerHTML = d.chains
    .map((ch) => {
      const rows = ch.klasser
        .map((k) => {
          const dim = k.n < 15;
          return `<div class="wr">
            <span class="lbl">${esc(k.klass)}</span>
            ${idxBar(k.median_index, ch.color, dim)}
            <span class="val">index <b>${k.median_index}</b> · ${num(k.n)} butiker${dim ? ' <span class="muted">(få, osäkert)</span>' : ""}</span>
          </div>`;
        })
        .join("");
      const caveat = ch.caveat ? `<p class="caveat">⚠ ${esc(ch.caveat)}</p>` : "";
      return `<div class="geo-chain"><h4><span class="dot" style="background:${ch.color}"></span>${esc(ch.label)}</h4>${caveat}${rows}</div>`;
    })
    .join("");
}

function shareMatrix(klasser, order, meta, pick) {
  const head =
    `<table class="matrix"><thead><tr><th>Urbanitet</th><th class="num">Butiker</th>` +
    order.map((ch) => `<th class="num"><span class="dot" style="background:${meta[ch].color}"></span>${esc(meta[ch].label)}</th>`).join("") +
    `</tr></thead><tbody>`;
  const body = klasser
    .map((k) => {
      const total = pick(k).total != null ? pick(k).total : Object.values(pick(k).vals).reduce((a, b) => a + b, 0);
      return `<tr><td class="lead">${esc(k.klass)}</td><td class="num">${num(total)}</td>${order
        .map((ch) => {
          const v = pick(k).vals[ch] || 0;
          const pct = total ? Math.round((100 * v) / total) : 0;
          return `<td class="num" title="${v} butiker">${v ? pct + " %" : "-"}</td>`;
        })
        .join("")}</tr>`;
    })
    .join("");
  return head + body + "</tbody></table>";
}

function renderPresence(d) {
  $("#geoPresence").innerHTML = shareMatrix(
    d.klasser, d.chain_order, d.chain_meta, (k) => ({ total: k.total, vals: k.chains })
  );
  const fmtOrder = ["maxi_ica", "ica_kvantum", "ica_supermarket", "ica_nara"];
  const fmtLabels = { maxi_ica: "Maxi", ica_kvantum: "Kvantum", ica_supermarket: "Supermarket", ica_nara: "Nära" };
  const head =
    `<table class="matrix"><thead><tr><th>Urbanitet</th>` +
    fmtOrder.map((f) => `<th class="num">${fmtLabels[f]}</th>`).join("") +
    `</tr></thead><tbody>`;
  const body = d.ica_format
    .map((k) => {
      const tot = Object.values(k.formats).reduce((a, b) => a + b, 0);
      return `<tr><td class="lead">${esc(k.klass)}</td>${fmtOrder
        .map((f) => {
          const v = k.formats[f] || 0;
          return `<td class="num" title="${v} butiker">${v ? Math.round((100 * v) / tot) + " %" : "-"}</td>`;
        })
        .join("")}</tr>`;
    })
    .join("");
  $("#geoIcaFormat").innerHTML = head + body + "</tbody></table>";
}

// Tolkar prisindex (100 = kedjesnitt) i klartext.
function vsSnitt(idx) {
  const d = idx - 100;
  if (Math.abs(d) < 1) return "ungefär som snittet";
  return Math.abs(Math.round(d)) + " % " + (d > 0 ? "dyrare" : "billigare");
}

function renderSocioek(d) {
  $("#geoSocioek").innerHTML = d.chains
    .map((ch) => {
      const idxs = ch.buckets.map((b) => b.avg_index);
      const spread = Math.max(...idxs) - Math.min(...idxs);
      const concl =
        spread < 4
          ? "Prisläget ligger platt (alla nära 100) &ndash; prisnivån följer <b>inte</b> områdets inkomst."
          : "Prisläget skiljer sig mellan rika och fattiga områden (se kolumnen).";
      const caveat = ch.caveat ? `<p class="caveat">⚠ ${esc(ch.caveat)}</p>` : "";
      const rows = ch.buckets
        .map(
          (b) => `<tr>
            <td class="lead">${esc(b.label)} <span class="muted">låginkomst</span></td>
            <td class="num"><b>${b.avg_index}</b> <span class="muted">(${vsSnitt(b.avg_index)})</span></td>
            <td class="num">${num(b.n)}${b.n < 15 ? ' <span class="muted">få</span>' : ""}</td>
          </tr>`
        )
        .join("");
      return `<div class="geo-chain">
        <h4><span class="dot" style="background:${ch.color}"></span>${esc(ch.label)}</h4>
        ${caveat}
        <p class="concl">${concl}</p>
        <table class="matrix"><thead><tr>
          <th>Andel i butikens område med låg ekonomisk standard</th>
          <th class="num">Snittprisläge<br>(100 = kedjans snittbutik)</th>
          <th class="num">Butiker</th>
        </tr></thead><tbody>${rows}</tbody></table>
      </div>`;
    })
    .join("");
}

// Generisk render av prisindex grupperat på en dimension (format/kommuntyp/storstad/län).
function renderPriceGrouped(id, d) {
  $(id).innerHTML = d.chains
    .map((ch) => {
      const caveat = ch.caveat ? `<p class="caveat">⚠ ${esc(ch.caveat)}</p>` : "";
      const rows = ch.rows
        .map(
          (r) => `<tr>
            <td class="lead">${esc(r.grp)}</td>
            <td class="num"><b>${r.avg_index}</b> <span class="muted">(${vsSnitt(r.avg_index)})</span></td>
            <td class="num">${num(r.n)}${r.n < 15 ? ' <span class="muted">få</span>' : ""}</td>
          </tr>`
        )
        .join("");
      return `<div class="geo-chain">
        <h4><span class="dot" style="background:${ch.color}"></span>${esc(ch.label)}</h4>${caveat}
        <table class="matrix"><thead><tr><th>${esc(d.grp_header)}</th>
          <th class="num">Prisläge (100 = snitt)</th><th class="num">Butiker</th></tr></thead>
        <tbody>${rows}</tbody></table></div>`;
    })
    .join("");
}

function renderDistance(d) {
  $("#geoDistance").innerHTML =
    `<table class="matrix"><thead><tr><th>Tätortsstorlek</th>` +
    `<th class="num">Bor inom 5 km av Lidl/Willys</th>` +
    `<th class="num">Typiskt avstånd (median)</th><th class="num">Befolkning</th></tr></thead><tbody>` +
    d.rows
      .map(
        (r) => `<tr><td class="lead">${esc(r.klass)}</td>
          <td class="num"><b>${r.pct_5km} %</b></td>
          <td class="num">${String(r.median_km).replace(".", ",")} km</td>
          <td class="num">${num(r.pop)}</td></tr>`
      )
      .join("") +
    `</tbody></table>`;
}

function renderDensity(d) {
  $("#geoDensity").innerHTML =
    `<table class="matrix"><thead><tr><th>Kommuntyp</th>` +
    `<th class="num">Butiker per 10 000 inv.</th><th class="num">Butiker</th></tr></thead><tbody>` +
    d.rows
      .map(
        (r) => `<tr><td class="lead">${esc(r.typ)}</td>
          <td class="num"><b>${String(r.per_10k).replace(".", ",")}</b></td>
          <td class="num">${num(r.stores)}</td></tr>`
      )
      .join("") +
    `</tbody></table>`;
}

function renderDiscDep(d) {
  $("#geoDiscDep").innerHTML =
    `<table class="matrix"><thead><tr><th>Andel med låg ekonomisk standard i området</th>` +
    `<th class="num">Andel butiker som är Lidl/Willys</th><th class="num">Butiker</th></tr></thead><tbody>` +
    d.rows
      .map(
        (r) => `<tr><td class="lead">${esc(r.label)} <span class="muted">låginkomst</span></td>
          <td class="num"><b>${r.disc_pct} %</b> <span class="muted">(${r.disc})</span></td>
          <td class="num">${num(r.n)}</td></tr>`
      )
      .join("") +
    `</tbody></table>`;
}

// --- Karta ---
let geoMap = null, geoMarkers = null, geoChoro = null, geoData = null;

// Divergerande färg kring index 100: grön (billig) -> gul -> röd (dyr). null = grå.
function priceColor(idx) {
  if (idx == null) return "#888";
  const t = Math.max(0, Math.min(1, (idx - 92) / 16)); // 92..108
  return `rgb(${Math.round(60 + t * 195)},${Math.round(200 - t * 160)},80)`;
}

function drawMarkers(mode) {
  if (!geoMarkers || !geoData) return;
  geoMarkers.clearLayers();
  for (const p of geoData.points) {
    const meta = geoData.chain_meta[p.chain] || { color: "#888", label: p.chain };
    const color = mode === "price" ? priceColor(p.price_index) : meta.color;
    L.circleMarker([p.lat, p.lng], { radius: 4, color, weight: 1, fillColor: color, fillOpacity: 0.75 })
      .bindPopup(
        `<b>${esc(p.name || "")}</b><br>${esc(meta.label)} &middot; ${esc(p.format || "")}<br>` +
        `${esc(p.urban || "")} &middot; ${esc(p.kommun || "")}` +
        (p.price_index != null ? `<br>prisindex ${p.price_index}` : "")
      )
      .addTo(geoMarkers);
  }
}

function renderMap(d) {
  if (typeof L === "undefined") { console.error("Leaflet laddades inte"); return; }  // ingen kaskad
  if (geoMap) return;
  geoData = d;
  geoMap = L.map("geoMap", { scrollWheelZoom: false }).setView([62.5, 16.5], 5);
  L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
    maxZoom: 18, attribution: "&copy; OpenStreetMap",
  }).addTo(geoMap);
  geoMap.createPane("choro");                 // egen pane UNDER markörerna -> de förblir klickbara
  geoMap.getPane("choro").style.zIndex = 350;
  geoMarkers = L.layerGroup().addTo(geoMap);
  drawMarkers("chain");
}

// Kvantil-klasser (robust mot outliers, t.ex. små glesbygdskommuner med hög täthet/capita).
const DENS_COLORS = ["#cfe3ff", "#9ec5fe", "#6ea8fe", "#3d7be0", "#16387a"]; // ljus -> mörkblå, 5 klasser
const dfmt = (x) => (x == null ? "?" : String(Math.round(x * 10) / 10).replace(".", ","));

function quantileBreaks(vals, n) {
  const s = vals.filter((v) => v != null).sort((a, b) => a - b);
  const b = [];
  for (let i = 1; i < n; i++) b.push(s[Math.floor((i / n) * s.length)]);
  return b; // n-1 brytpunkter -> n klasser
}
function classIdx(v, breaks) {
  let i = 0;
  while (i < breaks.length && v >= breaks[i]) i++;
  return i;
}

async function setChoro(val) {
  if (!geoMap) return;
  if (geoChoro) { geoMap.removeLayer(geoChoro); geoChoro = null; }
  $("#choroLegend").innerHTML = "";
  if (!val) return;
  const [level, metric] = val.split(":");
  const gj = await get(`/api/geo/region-geojson?level=${level}&metric=${metric}`);
  const vals = gj.features.map((f) => f.properties.val).filter((v) => v != null);

  let colorFn, legend;
  if (gj.kind === "density") {
    const breaks = quantileBreaks(vals, 5);
    const edges = [Math.min(...vals), ...breaks, Math.max(...vals)];
    colorFn = (v) => (v == null ? "#888" : DENS_COLORS[classIdx(v, breaks)]);
    legend = DENS_COLORS.map((c, i) =>
      `<span class="lg"><span class="sw" style="background:${c}"></span>${dfmt(edges[i])}–${dfmt(edges[i + 1])}</span>`).join("");
  } else {
    colorFn = (v) => (v == null ? "#888" : priceColor(v));
    legend =
      `<span class="lg"><span class="sw" style="background:${priceColor(95)}"></span>billigare</span>` +
      `<span class="lg"><span class="sw" style="background:${priceColor(100)}"></span>snitt (100)</span>` +
      `<span class="lg"><span class="sw" style="background:${priceColor(106)}"></span>dyrare</span>`;
  }
  $("#choroLegend").innerHTML = `<b>${esc(gj.label)}:</b> ${legend}` +
    `<span class="lg"><span class="sw" style="background:#888"></span>saknas</span>`;

  geoChoro = L.geoJSON(gj, {
    pane: "choro",
    style: (f) => ({ color: "#fff", weight: 1, fillColor: colorFn(f.properties.val),
                     fillOpacity: f.properties.val == null ? 0.06 : 0.65 }),
    onEachFeature: (f, l) =>
      l.bindPopup(`<b>${esc(f.properties.namn)}</b><br>${esc(gj.label)}: ${dfmt(f.properties.val)}` +
        (f.properties.n != null ? `<br><span style="color:#888">${f.properties.n} butiker</span>` : "")),
  }).addTo(geoMap);
}

async function loadGeo() {
  const [pu, pr, so, mp, pf, pk, ps, pl, dist, den, dd] = await Promise.all([
    get("/api/geo/price-urbanitet"), get("/api/geo/presence"), get("/api/geo/socioek"),
    get("/api/geo/map"), get("/api/geo/price-format"), get("/api/geo/price-kommuntyp"),
    get("/api/geo/price-storstad"), get("/api/geo/price-lan"), get("/api/geo/distance-discount"),
    get("/api/geo/density"), get("/api/geo/discounter-deprivation"),
  ]);
  renderPriceUrban(pu);
  renderPriceGrouped("#geoPriceFormat", pf);
  renderPriceGrouped("#geoPriceKommuntyp", pk);
  renderPriceGrouped("#geoPriceStorstad", ps);
  renderPriceGrouped("#geoPriceLan", pl);
  renderSocioek(so);
  renderPresence(pr);
  renderDistance(dist);
  renderDensity(den);
  renderDiscDep(dd);
  renderMap(mp);
}

// Flik-navigering: visa en panel i taget (all data laddas upp front -> direkt växling).
// Undantag: Butiksspridning är ett tungt aggregat (~20 s) -> laddas LAT vid första klick i stället
// för att blockera initial-laddningen.
const tabs = document.querySelectorAll(".tab");
const panels = document.querySelectorAll("main .panel");
let dispLoaded = false;
function showTab(id) {
  panels.forEach((p) => p.classList.toggle("hidden", p.id !== id));
  tabs.forEach((t) => t.classList.toggle("active", t.dataset.target === id));
  window.scrollTo({ top: 0 });
  if (id === "geo" && geoMap) geoMap.invalidateSize();  // Leaflet i dold panel -> 0 storlek tills synlig
  if (id === "dispersion" && !dispLoaded) {
    dispLoaded = true;
    loadDispersion().catch((e) => { dispLoaded = false; console.error(e); });
  }
  if (id === "trends" && !trendsLoaded) {
    trendsLoaded = true;
    loadTrends().catch((e) => { trendsLoaded = false; console.error(e); });
  }
}
tabs.forEach((t) => t.addEventListener("click", () => showTab(t.dataset.target)));
showTab("summary");

// Kartkontroller (knapparna finns alltid i DOM:en)
document.querySelectorAll(".mapbtn[data-color]").forEach((b) =>
  b.addEventListener("click", () => {
    document.querySelectorAll(".mapbtn[data-color]").forEach((x) => x.classList.toggle("active", x === b));
    drawMarkers(b.dataset.color);
  })
);
$("#choroSel").addEventListener("change", (e) => setChoro(e.target.value));

(async () => {
  try {
    await Promise.all([loadSummary(), loadH2H(), loadCategories(), loadPriceLevel(), loadAssortment(), loadPrivateLabel(), loadOrigin(), loadOffers(), loadRepricing(), loadGeo()]);
    await loadProducts(true);
  } catch (e) {
    console.error(e);
  }
})();
