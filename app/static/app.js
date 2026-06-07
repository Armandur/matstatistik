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

let geoMap = null;
function renderMap(d) {
  if (typeof L === "undefined") { console.error("Leaflet laddades inte"); return; }  // ingen kaskad
  if (geoMap) return;
  geoMap = L.map("geoMap", { scrollWheelZoom: false }).setView([62.5, 16.5], 5);
  L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
    maxZoom: 18, attribution: "&copy; OpenStreetMap",
  }).addTo(geoMap);
  for (const p of d.points) {
    const c = d.chain_meta[p.chain] || { color: "#888", label: p.chain };
    L.circleMarker([p.lat, p.lng], {
      radius: 4, color: c.color, weight: 1, fillColor: c.color, fillOpacity: 0.7,
    })
      .bindPopup(
        `<b>${esc(p.name || "")}</b><br>${esc(c.label)} &middot; ${esc(p.format || "")}<br>` +
        `${esc(p.urban || "")} &middot; ${esc(p.kommun || "")}` +
        (p.price_index != null ? `<br>prisindex ${p.price_index}` : "")
      )
      .addTo(geoMap);
  }
}

async function loadGeo() {
  const [pu, pr, so, mp] = await Promise.all([
    get("/api/geo/price-urbanitet"), get("/api/geo/presence"),
    get("/api/geo/socioek"), get("/api/geo/map"),
  ]);
  renderPriceUrban(pu);
  renderPresence(pr);
  renderSocioek(so);
  renderMap(mp);
}

// Flik-navigering: visa en panel i taget (all data laddas upp front -> direkt växling).
const tabs = document.querySelectorAll(".tab");
const panels = document.querySelectorAll("main .panel");
function showTab(id) {
  panels.forEach((p) => p.classList.toggle("hidden", p.id !== id));
  tabs.forEach((t) => t.classList.toggle("active", t.dataset.target === id));
  window.scrollTo({ top: 0 });
  if (id === "geo" && geoMap) geoMap.invalidateSize();  // Leaflet i dold panel -> 0 storlek tills synlig
}
tabs.forEach((t) => t.addEventListener("click", () => showTab(t.dataset.target)));
showTab("summary");

(async () => {
  try {
    await Promise.all([loadSummary(), loadH2H(), loadCategories(), loadPriceLevel(), loadAssortment(), loadPrivateLabel(), loadOrigin(), loadGeo()]);
    await loadProducts(true);
  } catch (e) {
    console.error(e);
  }
})();
