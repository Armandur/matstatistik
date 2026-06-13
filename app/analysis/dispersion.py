"""Per-butik prisspridning för ICA/Coop (tvärsnitt ur catalog_store_prices).

ICA/Coop sätter pris PER BUTIK (bekräftat empiriskt, CLAUDE.md: samma EAN 26 vs 33 kr). Med den
schemalagda per-butik-crawlen är catalog_store_prices nu fullt täckt -> "hur mycket varierar samma
vara mellan butiker inom en kedja" går att mäta. Axfood/CG/Lidl är nationella -> ingen spridning.

Tungt aggregat (~17 s över ~20M rader) -> EGEN TTL-cache, warmad LAT vid första request (inte i
lifespan, skulle annars lägga 17 s på uppstarten ovanpå katalog-snapshotets ~8 s).

Junk-filter (samma som resten av appen, price_compare._PLAUSIBLE_RATIO=10): max/min > 10 inom samma
GTIN är källskräp (grossist-/flerpackslistning, felskrap) -> uteslut i SQL. Kräver även >= 5 butiker.

MÅTT: vi mäter spridningen med **variationskoefficienten CV (stddev/mean)**, inte (max-min)/min.
Skälet är empiriskt: med hundratals butiker är (max-min)/min en extremvärdes-statistik som växer med
butiksantalet, och ICA:s viktvaror ("Savoykål ca 1,15kg" = pris × faktisk vikt, samma product_id) ger
900 %-"spann" som INTE är en prisskillnad. CV mäter spridningen i HUVUDMASSAN av butiker -> robust
(ICA ~7 %, Coop ~4 %, trovärdigt). Topp-listan (showcase av varor med verklig butiksskillnad) filtreras
dessutom till max/min <= 3 så viktvaror/gränsfall inte dominerar."""
import threading
import time
from statistics import median, quantiles

from ..config import CHAINS
from ..db import query
from ..normalize import category_for_catalog, category_label

_TTL = 1800
_lock = threading.Lock()
_cache = {"ts": 0.0, "data": None}

_CHAINS = ("ica", "coop")
_MIN_STORES = 5
_TOP_MAX_RATIO = 3.0  # topp-listan: bara varor med verklig butiksskillnad (ej viktvaror/gränsfall)
# CV-hinkar (variationskoefficient, %). Sista är öppen uppåt.
_BUCKETS = [(0, 2), (2, 5), (5, 10), (10, 20), (20, 1e9)]
_BUCKET_LABELS = ["<2 %", "2-5 %", "5-10 %", "10-20 %", ">20 %"]


def _load():
    """Per (chain, product_id): butiksantal + min/max/avg/stddev (junk-filtrerat), berikat med
    kategori/namn ur catalog_products. Aggregatet görs i SQL, kategori-normaliseras i Python."""
    rows = query(
        "SELECT a.chain, a.stores, a.mn, a.mx, a.av, a.sd, cp.name, cp.category_raw "
        "FROM ("
        "  SELECT chain, product_id, count(*) stores, min(price) mn, max(price) mx, "
        "         avg(price) av, stddev_pop(price) sd "
        "  FROM catalog_store_prices WHERE price > 0 AND chain IN ('ica','coop') "
        "  GROUP BY chain, product_id "
        "  HAVING count(*) >= :min_stores AND max(price) / min(price) <= 10"
        ") a JOIN catalog_products cp ON cp.chain = a.chain AND cp.product_id = a.product_id",
        {"min_stores": _MIN_STORES},
    )
    per_chain = {ch: {"cvs": [], "buckets": [0] * len(_BUCKETS), "top": []} for ch in _CHAINS}
    cats = {}  # canonical -> {chain -> [cv]}
    for r in rows:
        ch = r["chain"]
        if ch not in per_chain:
            continue
        mn, mx, av, sd = r["mn"], r["mx"], r["av"], r["sd"]
        if not av or av <= 0 or sd is None:
            continue
        cv = 100 * sd / av
        pc = per_chain[ch]
        pc["cvs"].append(cv)
        for i, (lo, hi) in enumerate(_BUCKETS):
            if lo <= cv < hi:
                pc["buckets"][i] += 1
                break
        cat = category_for_catalog(ch, r["category_raw"])
        cats.setdefault(cat, {c: [] for c in _CHAINS})[ch].append(cv)
        if mn > 0 and mx / mn <= _TOP_MAX_RATIO:  # showcase: verklig butiksskillnad, ej viktvaror
            pc["top"].append({"name": r["name"], "category_label": category_label(cat),
                              "stores": r["stores"], "min": round(mn, 2), "max": round(mx, 2),
                              "cv_pct": round(cv, 1)})
    return _shape(per_chain, cats)


def _shape(per_chain, cats):
    chains = []
    for ch in _CHAINS:
        pc = per_chain[ch]
        n = len(pc["cvs"])
        if not n:
            continue
        s = sorted(pc["cvs"])
        top = sorted(pc["top"], key=lambda x: x["cv_pct"], reverse=True)[:15]
        # Kvartiler med samma (interpolerande) metod som medianen - inte rå nearest-rank-indexering
        q25, q50, q75 = (quantiles(s, n=4) if n >= 2 else (s[0], s[0], s[0]))
        chains.append({
            "chain": ch, "label": CHAINS[ch]["label"], "color": CHAINS[ch]["color"],
            "products": n,
            "median_cv_pct": round(q50, 1),
            "p25_cv_pct": round(q25, 1),
            "p75_cv_pct": round(q75, 1),
            "buckets": [{"label": _BUCKET_LABELS[i], "n": pc["buckets"][i],
                         "pct": round(100 * pc["buckets"][i] / n, 1)} for i in range(len(_BUCKETS))],
            "top": top,
        })
    cat_rows = []
    for cat, by_chain in cats.items():
        entry = {"category": cat, "label": category_label(cat)}
        total = 0
        for ch in _CHAINS:
            vals = by_chain[ch]
            entry[ch] = {"median": round(median(vals), 1) if len(vals) >= 20 else None, "n": len(vals)}
            total += len(vals)
        entry["_total"] = total
        cat_rows.append(entry)
    cat_rows.sort(key=lambda x: x["_total"], reverse=True)
    for e in cat_rows:
        del e["_total"]  # sorterings-hjälp, läcker inte ut i API:t
    return {"chains": chains, "categories": cat_rows,
            "chain_meta": {ch: {"label": CHAINS[ch]["label"], "color": CHAINS[ch]["color"]} for ch in _CHAINS}}


def _ensure_fresh():
    if _cache["data"] is None or (time.time() - _cache["ts"]) > _TTL:
        with _lock:
            if _cache["data"] is None or (time.time() - _cache["ts"]) > _TTL:
                data = _load()  # ts sätts EFTER laddningen (~20s) så cache_age startar på 0, inte 20
                _cache.update(ts=time.time(), data=data)


def store_dispersion():
    _ensure_fresh()
    return {**_cache["data"], "cache_age_seconds": round(time.time() - _cache["ts"])}
