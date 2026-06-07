"""Tvärsnitts-prisjämförelse mellan kedjor (första analysen).

Bygger på cross-chain EAN-indexet i catalog.py. Eftersom en matchad grupp är SAMMA EAN =
samma fysiska vara, är råpriset (`price`) direkt jämförbart mellan kedjor (till skillnad från
erbjudanden där multibuy/förpackning stör). "Vinst" = billigast på en matchad vara.

Begränsningar som påverkar tolkningen:
- ICA/Coop-pris = en fast butiks pris (representativt), Willys/Hemköp/CG = nationellt (STATS.md).
- Bara varor med giltig EAN i >= 2 kedjor räknas (private label matchar aldrig cross-chain -> ingår ej här).
"""
from statistics import median

from ..config import CHAINS, PRICED_CHAINS
from ..normalize import category_label
from .catalog import cache_age_seconds, canonical_category, get_ean_index, get_products

_CHAIN_ORDER = list(PRICED_CHAINS)

# Samma EAN = samma fysiska vara, så ett pris-förhållande max/min > detta är så gott som alltid
# källskräp (grossist-/flerpacks-listning under samma GTIN, fel-skrapat pris) snarare än en verklig
# prisskillnad. Sådana grupper utesluts KONSEKVENT ur all statistik (vinster, kategorier, spridning).
_PLAUSIBLE_RATIO = 10.0


def _matched_groups(min_chains=2):
    """Itererar (ean, bucket, prices, cheapest_chain) för EAN i >= min_chains kedjor.
    Utesluter grupper med osannolikt pris-spann (max/min > _PLAUSIBLE_RATIO = källskräp)."""
    for ean, bucket in get_ean_index().items():
        if len(bucket) < min_chains:
            continue
        prices = {ch: row["price"] for ch, row in bucket.items()}
        lo, hi = min(prices.values()), max(prices.values())
        if lo > 0 and hi / lo > _PLAUSIBLE_RATIO:
            continue
        cheapest = min(prices, key=prices.get)
        yield ean, bucket, prices, cheapest


def chain_summary():
    """Per kedja: antal katalogvaror (giltig EAN), antal cross-chain-matchade, snittpris."""
    products = get_products()
    by_chain = {ch: {"products": 0, "price_sum": 0.0} for ch in _CHAIN_ORDER}
    for p in products:
        s = by_chain[p["chain"]]
        s["products"] += 1
        s["price_sum"] += p["price"]
    matched = {ch: 0 for ch in _CHAIN_ORDER}
    total_matched = 0
    for ean, bucket, _prices, _cheapest in _matched_groups():
        total_matched += 1
        for ch in bucket:
            matched[ch] += 1
    out = []
    for ch in _CHAIN_ORDER:
        s = by_chain[ch]
        out.append({
            "chain": ch,
            "label": CHAINS[ch]["label"],
            "color": CHAINS[ch]["color"],
            "products": s["products"],
            "matched": matched[ch],
            "avg_price": round(s["price_sum"] / s["products"], 2) if s["products"] else None,
        })
    return {"chains": out, "total_matched_eans": total_matched,
            "cache_age_seconds": cache_age_seconds()}


def head_to_head(min_chains=2):
    """Vinststatistik över matchade varor: per kedja andel där den är billigast, + parvis matris."""
    wins = {ch: 0 for ch in _CHAIN_ORDER}
    participations = {ch: 0 for ch in _CHAIN_ORDER}
    pair = {}  # (a,b) sorterad -> {"a_cheaper":..,"b_cheaper":..,"tie":..,"gap_sum":..,"n":..}
    n_groups = 0
    for ean, bucket, prices, cheapest in _matched_groups(min_chains):
        n_groups += 1
        for ch in bucket:
            participations[ch] += 1
        # Räkna bara en vinnare; vid delad lägstanivå räknas ingen som ensam billigast.
        lowest = min(prices.values())
        cheapest_chains = [ch for ch, p in prices.items() if p == lowest]
        if len(cheapest_chains) == 1:
            wins[cheapest_chains[0]] += 1
        chs = sorted(bucket)
        for i in range(len(chs)):
            for j in range(i + 1, len(chs)):
                a, b = chs[i], chs[j]
                d = pair.setdefault((a, b), {"a_cheaper": 0, "b_cheaper": 0, "tie": 0, "gap_sum": 0.0, "n": 0})
                pa, pb = prices[a], prices[b]
                d["n"] += 1
                d["gap_sum"] += abs(pa - pb) / min(pa, pb)
                if pa < pb:
                    d["a_cheaper"] += 1
                elif pb < pa:
                    d["b_cheaper"] += 1
                else:
                    d["tie"] += 1
    chains = []
    for ch in _CHAIN_ORDER:
        part = participations[ch]
        chains.append({
            "chain": ch, "label": CHAINS[ch]["label"], "color": CHAINS[ch]["color"],
            "participations": part, "wins": wins[ch],
            "win_rate": round(100 * wins[ch] / part, 1) if part else None,
        })
    chains.sort(key=lambda c: c["win_rate"] if c["win_rate"] is not None else -1, reverse=True)
    pairs = []
    for (a, b), d in pair.items():
        pairs.append({
            "a": a, "a_label": CHAINS[a]["label"], "b": b, "b_label": CHAINS[b]["label"],
            "n": d["n"], "a_cheaper": d["a_cheaper"], "b_cheaper": d["b_cheaper"], "tie": d["tie"],
            "a_cheaper_pct": round(100 * d["a_cheaper"] / d["n"], 1) if d["n"] else None,
            "avg_gap_pct": round(100 * d["gap_sum"] / d["n"], 1) if d["n"] else None,
        })
    pairs.sort(key=lambda p: p["n"], reverse=True)
    return {"chains": chains, "pairs": pairs, "groups": n_groups,
            "cache_age_seconds": cache_age_seconds()}


def category_comparison(min_chains=2):
    """Per kanonisk kategori: antal matchade varor, vinster per kedja, median-prisgap."""
    cats = {}
    for ean, bucket, prices, cheapest in _matched_groups(min_chains):
        cat = canonical_category(bucket)
        c = cats.setdefault(cat, {"groups": 0, "wins": {ch: 0 for ch in _CHAIN_ORDER}, "gaps": []})
        c["groups"] += 1
        lowest = min(prices.values())
        cheapest_chains = [ch for ch, p in prices.items() if p == lowest]
        if len(cheapest_chains) == 1:
            c["wins"][cheapest_chains[0]] += 1
        highest = max(prices.values())
        if lowest > 0:
            c["gaps"].append(100 * (highest - lowest) / lowest)
    out = []
    for cat, c in cats.items():
        wins = c["wins"]
        leader = max(wins, key=wins.get) if c["groups"] else None
        out.append({
            "category": cat, "label": category_label(cat), "groups": c["groups"],
            "wins": [{"chain": ch, "label": CHAINS[ch]["label"], "color": CHAINS[ch]["color"],
                      "wins": wins[ch], "pct": round(100 * wins[ch] / c["groups"], 1) if c["groups"] else 0}
                     for ch in _CHAIN_ORDER if wins[ch]],
            "leader": leader, "leader_label": CHAINS[leader]["label"] if leader else None,
            "median_gap_pct": round(median(c["gaps"]), 1) if c["gaps"] else None,
        })
    out.sort(key=lambda c: c["groups"], reverse=True)
    return {"categories": out, "cache_age_seconds": cache_age_seconds()}


def price_level(min_chains=2):
    """Prisnivå-index: hur mycket DYRARE är varje kedja än billigaste tillgängliga, i snitt?

    För varje matchad vara sätts billigaste kedjan = 100; varje kedja får index = pris/billigast*100.
    Per kedja redovisas median-index (robust) över de varor kedjan har -> 'typiskt X % över billigast'.
    Komplement till vinstandelen (frekvens vs magnitud). Caveat: varje kedja mäts mot sin egen
    varumängd (olika korgar), så index jämförs bäst som nivå, inte exakt mot varandra."""
    idx = {ch: [] for ch in _CHAIN_ORDER}
    cat_idx = {}
    for ean, bucket, prices, cheapest in _matched_groups(min_chains):
        lo = min(prices.values())
        if lo <= 0:
            continue
        cat = canonical_category(bucket)
        cc = cat_idx.setdefault(cat, {ch: [] for ch in _CHAIN_ORDER})
        for ch, p in prices.items():
            v = 100 * p / lo
            idx[ch].append(v)
            cc[ch].append(v)
    chains = []
    for ch in _CHAIN_ORDER:
        vals = idx[ch]
        chains.append({
            "chain": ch, "label": CHAINS[ch]["label"], "color": CHAINS[ch]["color"],
            "products": len(vals),
            "median_index": round(median(vals), 1) if vals else None,
            "premium_pct": round(median(vals) - 100, 1) if vals else None,
        })
    chains.sort(key=lambda c: c["median_index"] if c["median_index"] is not None else 9e9)
    cats = []
    for cat, cc in cat_idx.items():
        n = sum(len(v) for v in cc.values())
        levels = {ch: (round(median(cc[ch]), 1) if len(cc[ch]) >= 20 else None) for ch in _CHAIN_ORDER}
        present = [v for v in levels.values() if v is not None]
        cats.append({
            "category": cat, "label": category_label(cat), "n": n,
            "levels": levels, "best": (min((ch for ch in _CHAIN_ORDER if levels[ch] is not None),
                                           key=lambda ch: levels[ch]) if present else None),
        })
    cats.sort(key=lambda c: c["n"], reverse=True)
    return {"chains": chains, "chain_order": _CHAIN_ORDER,
            "chain_meta": {ch: {"label": CHAINS[ch]["label"], "color": CHAINS[ch]["color"]} for ch in _CHAIN_ORDER},
            "categories": cats, "cache_age_seconds": cache_age_seconds()}


def matched_products(category=None, min_chains=2, sort="spread", limit=100, offset=0):
    """Bläddra matchade varor: per-kedje-pris, billigast, prisspridning."""
    rows = []
    for ean, bucket, prices, cheapest in _matched_groups(min_chains):
        cat = canonical_category(bucket)
        if category and cat != category:
            continue
        lowest, highest = min(prices.values()), max(prices.values())
        named = next((r for r in bucket.values() if r["name"]), next(iter(bucket.values())))
        rows.append({
            "ean": ean,
            "name": named["name"],
            "manufacturer": named["manufacturer"],
            "category": cat,
            "category_label": category_label(cat),
            "chains_count": len(bucket),
            "cheapest": cheapest,
            "cheapest_label": CHAINS[cheapest]["label"],
            "min": round(lowest, 2),
            "max": round(highest, 2),
            "spread": round(highest - lowest, 2),
            "spread_pct": round(100 * (highest - lowest) / lowest, 1) if lowest else None,
            "prices": [{"chain": ch, "label": CHAINS[ch]["label"], "color": CHAINS[ch]["color"],
                        "price": round(prices[ch], 2), "cheapest": ch == cheapest}
                       for ch in _CHAIN_ORDER if ch in prices],
        })
    sorters = {
        "spread": lambda r: r["spread"],
        "spread_pct": lambda r: r["spread_pct"] or 0,
        "chains": lambda r: r["chains_count"],
        "name": lambda r: (r["name"] or "").lower(),
    }
    reverse = sort != "name"
    rows.sort(key=sorters.get(sort, sorters["spread"]), reverse=reverse)
    total = len(rows)
    return {"total": total, "rows": rows[offset:offset + limit], "limit": limit, "offset": offset}
