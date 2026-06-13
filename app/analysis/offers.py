"""Erbjudande-intensitet och medlemspris (tvärsnitt ur offers + offer_observations).

Skild från katalog-snapshotet: går direkt mot PG (offers ~387k rader, snabbt nog per request).
Erbjudanden är PER BUTIK, så rena antal skalar med kedjans butiksantal -> normalisera per butik.

Rabattdjup mäts som savings/(price+savings) - multibuy-säkert eftersom både savings och price gäller
samma erbjuden kvantitet ("3 för 100" -> price=100, savings = ordinarie 3-pack - 100, kvoten blir
korrekt rabattfraktion oavsett styckantal). Coop kodar rabatt som MEDLEMSPRIS utan savings -> djup
saknas där (visas som -); medlemspris-andelen fångar i stället Coops mekanik. ICA bär savings (ej
member_price); Coop tvärtom.
"""
from ..config import CHAINS, PRICED_CHAINS
from ..db import query
from ..normalize import category_for, category_label

_CHAIN_ORDER = list(PRICED_CHAINS)
_META = {ch: {"label": CHAINS[ch]["label"], "color": CHAINS[ch]["color"]} for ch in _CHAIN_ORDER}


def _chain_intensity():
    """Per kedja: antal erbjudanden, butiker, erbjudanden/butik, medlemspris-andel, median-rabattdjup."""
    agg = {r["chain"]: r for r in query(
        "SELECT chain, count(*) offers, count(DISTINCT store_id) stores, "
        "count(*) FILTER (WHERE member_price = 1) member, "
        "percentile_cont(0.5) WITHIN GROUP (ORDER BY savings / (price + savings)) "
        "  FILTER (WHERE savings > 0 AND price > 0) AS depth "
        "FROM offers WHERE price > 0 GROUP BY chain"
    )}
    out = []
    for ch in _CHAIN_ORDER:
        r = agg.get(ch)
        if not r or not r["offers"]:
            continue
        offers, stores = r["offers"], r["stores"]
        out.append({
            "chain": ch, "label": CHAINS[ch]["label"], "color": CHAINS[ch]["color"],
            "offers": offers, "stores": stores,
            "offers_per_store": round(offers / stores, 1) if stores else None,
            "member_pct": round(100 * r["member"] / offers, 1),
            "depth_pct": round(100 * float(r["depth"]), 1) if r["depth"] is not None else None,
        })
    return out


def _category_intensity():
    """Per kanonisk kategori: antal erbjudanden (+ fördelning per kedja) och snittrabatt (djup).

    Kategori normaliseras i Python (category_map), så SQL grupperar på rå (chain, category_raw).
    Djupet aggregeras som butiks-/antals-viktat snitt av savings-fraktionen (median går inte att
    kombinera över rå-kategorier; djupet är en bunden kvot 0..1 -> snitt är robust och kombinerbart).
    Erbjudanden utan category_raw exkluderas (Willys saknar kategori på erbjudanden -> annars blåses
    'Övrigt' upp till hela Willys-beståndet); de räknas fortfarande i per-kedje-intensiteten."""
    rows = query(
        "SELECT chain, category_raw, count(*) n, "
        "avg(savings / (price + savings)) FILTER (WHERE savings > 0 AND price > 0) AS depth, "
        "count(*) FILTER (WHERE savings > 0 AND price > 0) AS ndepth "
        "FROM offers WHERE price > 0 AND category_raw IS NOT NULL GROUP BY chain, category_raw"
    )
    cats = {}
    for r in rows:
        if r["chain"] not in _META:  # skydda mot kedja utanför PRICED_CHAINS (t.ex. framtida Lidl-offers)
            continue
        cat = category_for(r["chain"], r["category_raw"])
        c = cats.setdefault(cat, {"offers": 0, "by_chain": {ch: 0 for ch in _CHAIN_ORDER},
                                  "depth_sum": 0.0, "depth_n": 0})
        c["offers"] += r["n"]
        c["by_chain"][r["chain"]] += r["n"]
        if r["depth"] is not None and r["ndepth"]:
            c["depth_sum"] += float(r["depth"]) * r["ndepth"]
            c["depth_n"] += r["ndepth"]
    out = []
    for cat, c in cats.items():
        out.append({
            "category": cat, "label": category_label(cat), "offers": c["offers"],
            "by_chain": [{"chain": ch, "label": CHAINS[ch]["label"], "color": CHAINS[ch]["color"],
                          "n": c["by_chain"][ch]} for ch in _CHAIN_ORDER if c["by_chain"][ch]],
            "depth_pct": round(100 * c["depth_sum"] / c["depth_n"], 1) if c["depth_n"] else None,
        })
    out.sort(key=lambda x: x["offers"], reverse=True)
    return out


def offer_overview():
    """Erbjudande-fliken: per-kedja-intensitet + per-kategori-fördelning/djup. Tvärsnitt (nuläget)."""
    return {"chains": _chain_intensity(), "categories": _category_intensity(),
            "chain_order": _CHAIN_ORDER, "chain_meta": _META}
