"""Katalog-snapshot i minnet + cross-chain EAN-index.

`catalog_products` (~190k rader) laddas EN gång och cachas (TTL), normaliseras (EAN, kategori,
tillverkare) och grupperas per EAN över kedjor. All tvärsnitts-statistik (prisjämförelse,
private label, ursprung, sortimentsbredd) byggs ovanpå detta index - inte mot PG per request.

Prissemantik (STATS.md): ICA/Coop = en fast butiks pris (representativt), Willys/Hemköp/City Gross
= nationellt. Vi behandlar katalogens `price` som "kedjans hyllpris" för tvärsnitt; per-butik-
spridning ligger i catalog_store_prices och hanteras separat om/när vi bygger geo-lagret."""
import threading
import time

from ..config import CATALOG_TTL_SECONDS, PRICED_CHAINS
from ..db import query
from ..normalize import category_for, manufacturer_canonical, manufacturer_key, norm_unit, normalize_ean

_lock = threading.Lock()
_cache = {"ts": 0.0, "products": None, "ean_index": None}


_PER_STORE_CHAINS = ("ica", "coop")  # pris i catalog_store_prices, ej catalog_products.price
_MIN_PRICE = 1.0  # golv: priser under 1 kr är källskräp (0,01-rader) -> uteslut


def _load_store_means():
    """{(chain, product_id): mean_price} - genomsnittligt hyllpris över butiker (ICA/Coop).

    ICA/Coop:s `catalog_products.price` är glest satt (en fast representativ butik), men det
    riktiga per-butik-priset finns i catalog_store_prices. Snittet över butiker är ett RÄTTVIST
    nationellt representativt pris (price_min vore 'billigaste butik' -> skevt billigt). ~8 s
    aggregering över ~20M rader, cachas via katalog-TTL:n. Axfood/CG saknas här (nationella)."""
    rows = query(
        "SELECT chain, product_id, AVG(price) AS mean_price "
        "FROM catalog_store_prices WHERE price > 0 AND chain IN ('ica','coop') "
        "GROUP BY chain, product_id"
    )
    return {(r["chain"], r["product_id"]): r["mean_price"] for r in rows}


def _representative_price(row, store_means):
    """Rättvist representativt hyllpris för en katalograd. ICA/Coop: snitt över butiker, annars
    mittpunkt av det materialiserade intervallet, annars den fasta butikens pris. Axfood/CG: nationellt."""
    chain = row["chain"]
    if chain in _PER_STORE_CHAINS:
        m = store_means.get((chain, row["product_id"]))
        if m and m > 0:
            return m
        lo, hi = row["price_min"], row["price_max"]
        if lo and hi and lo > 0:
            return (lo + hi) / 2
    return row["price"] if row["price"] and row["price"] > 0 else None


def _load_products():
    """Normaliserade katalograder (en per (chain, product_id) med giltig EAN och representativt pris)."""
    store_means = _load_store_means()
    rows = query(
        "SELECT chain, product_id, ean, name, brand, origin, price, price_min, price_max, "
        "comparison_value, comparison_unit, category_raw "
        "FROM catalog_products WHERE available = 1 AND ean IS NOT NULL"
    )
    out = []
    for r in rows:
        if r["chain"] not in PRICED_CHAINS:
            continue
        ean = normalize_ean(r["ean"])
        if not ean:
            continue
        price = _representative_price(r, store_means)
        if price is None or price < _MIN_PRICE:
            continue
        out.append({
            "chain": r["chain"],
            "ean": ean,
            "name": r["name"],
            "brand": r["brand"],
            "manufacturer": manufacturer_canonical(r["brand"]),
            "manufacturer_key": manufacturer_key(r["brand"]),
            "origin": r["origin"],
            "price": round(price, 2),
            "comparison_value": r["comparison_value"],
            "comparison_unit": norm_unit(r["comparison_unit"]),
            "category": category_for(r["chain"], r["category_raw"]),
        })
    return out


def _build_ean_index(products):
    """{ean: {chain: best_row}} - vid dubbletter per kedja behålls lägst enhetspris (annars lägst pris)."""
    index = {}

    def _metric(p):
        return p["comparison_value"] if p["comparison_value"] is not None else p["price"]

    for p in products:
        bucket = index.setdefault(p["ean"], {})
        cur = bucket.get(p["chain"])
        if cur is None or _metric(p) < _metric(cur):
            bucket[p["chain"]] = p
    return index


def _refresh_locked():
    products = _load_products()
    _cache.update(ts=time.time(), products=products, ean_index=_build_ean_index(products))


def _ensure_fresh():
    if _cache["products"] is None or (time.time() - _cache["ts"]) > CATALOG_TTL_SECONDS:
        with _lock:
            if _cache["products"] is None or (time.time() - _cache["ts"]) > CATALOG_TTL_SECONDS:
                _refresh_locked()


def get_products():
    _ensure_fresh()
    return _cache["products"]


def get_ean_index():
    _ensure_fresh()
    return _cache["ean_index"]


def canonical_category(bucket):
    """En grupps kanoniska kategori: vanligaste icke-'ovrigt' bland kedjornas kategorier, annars 'ovrigt'.
    `bucket` = {chain: row} ur EAN-indexet. Delas av all analys så en EAN får EN kategori överallt."""
    counts = {}
    for row in bucket.values():
        c = row["category"]
        counts[c] = counts.get(c, 0) + 1
    non_ovrigt = {c: n for c, n in counts.items() if c != "ovrigt"}
    pool = non_ovrigt or counts
    return max(pool, key=pool.get)


def cache_age_seconds():
    return None if _cache["products"] is None else round(time.time() - _cache["ts"])


def warm():
    """Förvärm cachen vid uppstart (annars laddas den lat vid första request)."""
    with _lock:
        _refresh_locked()
