"""Tidsserie-vyer över catalog_price_observations (pris över tid, inte tvärsnitt).

Skild från timeseries.py (som ger repris-AGGREGAT: topplistor + median-rörelse). Här ritar vi
faktiska kurvor över tid:
  - product_series:   en varas pris dag för dag, en linje per kedja (alla prissatta kedjor)
  - price_index:      median-prisindex per nationell kedja (dag 0 = 100)
  - repricing_activity: antal prisändringar per dag och nationell kedja
  - category_heatmap: nettoprisrörelse per kategori och dag (nationella kedjor)

VIKTIGT (samma fallgropar som timeseries.py):
  - Observationer är APPEND-ON-CHANGE: en rad skrivs bara när priset ändras. För en kontinuerlig
    linje FORWARD-FYLLER vi (bär senaste kända pris framåt dag för dag).
  - Onboarding-dagarna (~06-05..06-07) skrev en baslinje-observation per vara, inte verkliga
    ändringar. Index/aktivitet är därför reprissättnings-aktivitet, INTE ett inflationsindex.
  - Index/aktivitet/heatmap är NATIONELLA KEDJOR ENDAST (Willys/Hemköp/City Gross, store=NULL):
    ett pris per vara -> en ändring är en riktig omprissättning. ICA/Coop är per-butik och deras
    "ändringar" speglar crawl-kadensen, inte marknaden. (ICA-crawlen stannade dessutom 06-15.)
    En enskild varas kurva (product_series) inkluderar däremot ICA/Coop, snittat över butiker per
    dag - där är per-butik-bruset oproblematiskt och kurvan informativ."""
import threading
import time
from datetime import date, timedelta
from statistics import median

from ..analysis import catalog
from ..config import CATALOG_TTL_SECONDS, CHAINS
from ..db import query
from ..normalize import category_for_catalog, category_label

_NATIONAL = ("willys", "hemkop", "citygross")
_ONBOARDING_DAYS = 3  # antal inledande dagar som domineras av baslinje-observationer

# Cache för den nationella pullen: catalog_price_observations är 21M rader och filtret chain IN
# (national) saknar användbart index -> ~7 s full scan. De tre nationella vyerna (index/aktivitet/
# heatmap) delar därför EN cachad pull (lås serialiserar samtidiga first-hits). TTL = katalogens.
_nat_lock = threading.Lock()
_nat_cache = {"ts": 0.0, "prod": None, "axis": None}


def _daterange(lo: date, hi: date):
    """Lista av alla dagar [lo, hi] (ISO-strängar)."""
    out, d = [], lo
    while d <= hi:
        out.append(d.isoformat())
        d += timedelta(days=1)
    return out


def _forward_fill(changes, axis, stop=None):
    """changes = sorterad lista [(iso_date, price)], axis = full daglista. Returnerar pris per dag,
    None före första observationen, annars senast kända pris. `stop` (iso-date): nulla dagar EFTER
    detta datum - används för att kapa en kedja som slutat crawlas (ICA 06-15) så vi inte förlänger
    en platt linje förbi sista faktiska observation."""
    out, ci, last = [], 0, None
    for day in axis:
        while ci < len(changes) and changes[ci][0] <= day:
            last = changes[ci][1]
            ci += 1
        if stop is not None and day > stop:
            out.append(None)
        else:
            out.append(round(last, 2) if last is not None else None)
    return out


# --- 1. Produkt-prisbana ---------------------------------------------------

def product_search(q: str, limit: int = 20):
    """Sök varor i katalog-snapshotet på namn (substräng). Returnerar EAN + namn + vilka kedjor som
    har varan, sorterat på flest kedjor (mest jämförbara först)."""
    q = (q or "").strip().lower()
    if len(q) < 2:
        return {"query": q, "results": []}
    index = catalog.get_ean_index()
    hits = []
    for ean, bucket in index.items():
        name = next((r["name"] for r in bucket.values() if r.get("name")), None)
        if not name or q not in name.lower():
            continue
        chains = sorted(bucket.keys())
        hits.append({
            "ean": ean,
            "name": name,
            "category_label": category_label(catalog.canonical_category(bucket)),
            "chains": [{"chain": c, "label": CHAINS[c]["label"], "color": CHAINS[c]["color"]}
                       for c in chains],
            "n_chains": len(chains),
        })
    hits.sort(key=lambda h: (-h["n_chains"], h["name"]))
    return {"query": q, "results": hits[:limit]}


def product_series(ean: str):
    """Prisbana för en EAN: en linje per kedja (alla prissatta kedjor), forward-fylld dag för dag.
    ICA/Coop snittas över butiker per dag. Frågan går på idx_cpo_ean (~20 ms). Axeln byggs ur varans
    EGNA observationsdatum - vi undviker _window() vars min/max över 21M textrader är en 7 s full scan."""
    rows = query(
        "SELECT chain, observed_at::date AS d, AVG(price) AS p "
        "FROM catalog_price_observations WHERE ean = :e AND price > 0 "
        "GROUP BY chain, observed_at::date ORDER BY chain, observed_at::date",
        {"e": ean},
    )
    if not rows:
        return {"ean": ean, "dates": [], "series": []}
    days = [r["d"] for r in rows]
    axis = _daterange(min(days), max(days))
    by_chain = {}
    for r in rows:
        by_chain.setdefault(r["chain"], []).append((r["d"].isoformat(), float(r["p"])))
    index = catalog.get_ean_index()
    bucket = index.get(ean, {})
    name = next((r["name"] for r in bucket.values() if r.get("name")), None)
    series = []
    for ch in CHAINS:
        if ch not in by_chain:
            continue
        last_obs = by_chain[ch][-1][0]  # kapa linjen vid kedjans sista faktiska observation
        series.append({
            "chain": ch, "label": CHAINS[ch]["label"], "color": CHAINS[ch]["color"],
            "prices": _forward_fill(by_chain[ch], axis, stop=last_obs),
        })
    return {"ean": ean, "name": name, "dates": axis, "series": series}


# --- gemensam national-pull (index + aktivitet + heatmap) ------------------

def _national_obs():
    """Alla national-observationer (en pris-rad per ändring). ~44k rader -> dras helt och bearbetas
    i Python. Returnerar rows med chain, product_id, iso-date, price."""
    rows = query(
        "SELECT o.chain, o.product_id, o.observed_at::date AS d, o.price, cp.category_raw "
        "FROM catalog_price_observations o "
        "LEFT JOIN catalog_products cp ON cp.chain = o.chain AND cp.product_id = o.product_id "
        "WHERE o.chain IN ('willys','hemkop','citygross') AND o.price > 0"
    )
    return rows


def _by_product(rows):
    """{(chain, product_id): {'changes': [(iso,price)], 'cat_raw': ...}} sorterat per produkt."""
    prod = {}
    for r in rows:
        key = (r["chain"], r["product_id"])
        p = prod.setdefault(key, {"changes": [], "cat_raw": r["category_raw"]})
        p["changes"].append((r["d"].isoformat(), float(r["price"])))
    for p in prod.values():
        p["changes"].sort()
    return prod


def _get_national():
    """Cachad (prod, axis) för nationella kedjor. prod = _by_product-dict, axis = daglig datumlista
    över den nationella datans span. Delas av price_index/repricing_activity/category_heatmap så att
    den dyra full-scan-pullen körs EN gång per TTL i stället för en gång per endpoint."""
    if _nat_cache["prod"] is None or (time.time() - _nat_cache["ts"]) > CATALOG_TTL_SECONDS:
        with _nat_lock:
            if _nat_cache["prod"] is None or (time.time() - _nat_cache["ts"]) > CATALOG_TTL_SECONDS:
                rows = _national_obs()
                prod = _by_product(rows)
                days = sorted({c[0] for p in prod.values() for c in p["changes"]})
                axis = _daterange(date.fromisoformat(days[0]), date.fromisoformat(days[-1])) if days else []
                _nat_cache.update(ts=time.time(), prod=prod, axis=axis)
    return _nat_cache["prod"], _nat_cache["axis"]


def warm():
    """Förvärm den nationella pullen vid uppstart (annars ~7 s full scan vid första Trender-klick)."""
    _get_national()


# --- 2. Prisindex ----------------------------------------------------------

def price_index():
    """Prisindex per nationell kedja för OMPRISSATTA varor (dag 0 = 100). Bara varor som ändrat pris
    minst en gång i fönstret ingår (annars dominerar tusentals platta varor och index fryser på 100).
    Varje varas pris forward-fylls och divideras med dess baslinje (först sedda pris); index =
    medel(pris_d / pris_0) * 100. Per-vara-ratio kapas till [0,2; 5] (källskräp). Korg-storleken
    rapporteras så frontend kan visa hur stor den aktiva delen är."""
    prod, axis = _get_national()
    if not axis:
        return {"dates": [], "series": []}
    cutoff = (date.fromisoformat(axis[0]) + timedelta(days=_ONBOARDING_DAYS)).isoformat()
    per_chain = {ch: [] for ch in _NATIONAL}  # lista av ratio-serier (en per omprissatt vara)
    for (ch, _pid), p in prod.items():
        changes = p["changes"]
        if len(changes) < 2 or changes[0][0] > cutoff:
            continue  # oförändrad i fönstret, eller onboardad sent -> håll korgen stabil och aktiv
        base = changes[0][1]
        if base <= 0:
            continue
        filled = _forward_fill(changes, axis)
        per_chain[ch].append([min(5.0, max(0.2, v / base)) if v is not None else None for v in filled])
    series = []
    for ch in _NATIONAL:
        ratios = per_chain[ch]
        if not ratios:
            continue
        idx = []
        for i in range(len(axis)):
            vals = [r[i] for r in ratios if r[i] is not None]
            idx.append(round(sum(vals) / len(vals) * 100, 2) if vals else None)
        series.append({"chain": ch, "label": CHAINS[ch]["label"], "color": CHAINS[ch]["color"],
                       "index": idx, "basket": len(ratios)})
    return {"dates": axis, "series": series, "baseline": axis[0] if axis else None}


# --- 3. Repris-aktivitet ---------------------------------------------------

def repricing_activity():
    """Antal prisändringar per dag och nationell kedja (en observations-rad = en ändring). Härleds ur
    den cachade national-pullen. Onboarding-dagarna markeras (baslinje, inte ändringar) så frontend
    kan tona ner dem."""
    prod, axis = _get_national()
    if not axis:
        return {"dates": [], "series": []}
    pos = {d: i for i, d in enumerate(axis)}
    counts = {ch: [0] * len(axis) for ch in _NATIONAL}
    for (ch, _pid), p in prod.items():
        row = counts[ch]
        for day, _price in p["changes"]:
            row[pos[day]] += 1
    onboarding = set(axis[:_ONBOARDING_DAYS + 1])
    series = [{"chain": ch, "label": CHAINS[ch]["label"], "color": CHAINS[ch]["color"],
               "counts": counts[ch]} for ch in _NATIONAL]
    return {"dates": axis, "series": series, "onboarding": sorted(onboarding)}


# --- 4. Kategori-heatmap ---------------------------------------------------

def category_heatmap():
    """Nettoprisrörelse per kategori och dag (nationella kedjor, alla slagna ihop). Per vara och dag:
    daglig %-förändring mot föregående dag (forward-fylld). Cellvärde = MEDEL över de varor som
    FAKTISKT ändrade pris den dagen (prev != cur); None om ingen i kategorin rörde sig. (Medel över
    alla varor skulle drunkna i nollor - <3% omprissätts en given dag.) `movers` = antal som rörde
    sig den dagen, så frontend kan visa rörelse-intensitet jämte riktning."""
    prod, axis = _get_national()
    if not axis:
        return {"dates": [], "categories": []}
    # per kategori: lista av forward-fyllda prisserier
    by_cat = {}
    for (ch, _pid), p in prod.items():
        cat = category_for_catalog(ch, p["cat_raw"])
        filled = _forward_fill(p["changes"], axis)
        by_cat.setdefault(cat, []).append(filled)
    cats = []
    for cat, serieslist in by_cat.items():
        if len(serieslist) < 5:  # för få varor -> brus
            continue
        deltas, movers = [None], [0]  # dag 0 har ingen föregående
        for i in range(1, len(axis)):
            moves = []
            for s in serieslist:
                prev, cur = s[i - 1], s[i]
                if prev and cur and prev > 0 and cur != prev:
                    moves.append((cur / prev - 1) * 100)
            deltas.append(round(sum(moves) / len(moves), 2) if moves else None)
            movers.append(len(moves))
        cats.append({"category": cat, "label": category_label(cat),
                     "n": len(serieslist), "deltas": deltas, "movers": movers})
    cats.sort(key=lambda c: -c["n"])
    return {"dates": axis, "categories": cats}
