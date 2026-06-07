"""Sortimentsbredd och täckning per kedja.

Hur brett är varje kedjas katalog, och var (kategori) ligger tyngdpunkten? Bygger på cross-chain
EAN-indexet: en EAN räknas en gång per kedja som bär den, och får EN kanonisk kategori (samma som
övriga vyer). "Exklusiv" = EAN som bara EN kedja har (ingen annan kedja i indexet bär den).

Viktig tolkningsnot: bredden speglar hur komplett varje kedjas KATALOG-CRAWL är, inte bara verkligt
sortiment. ICA:s katalog är klart mest komplett (~114k EAN) medan övriga ligger 11-27k - jämför
därför hellre FÖRDELNING/profil mellan kedjor än absoluta tal."""
from ..config import CHAINS, PRICED_CHAINS
from ..normalize import category_label
from .catalog import cache_age_seconds, canonical_category, get_ean_index

_CHAIN_ORDER = list(PRICED_CHAINS)


def assortment_breadth():
    """Per kedja: antal distinkta EAN, exklusiva (unika för kedjan), andel exklusivt. Plus en
    kategori-matris (rad = kanonisk kategori, kolumn = kedja, cell = antal distinkta EAN)."""
    index = get_ean_index()
    totals = {ch: 0 for ch in _CHAIN_ORDER}
    exclusive = {ch: 0 for ch in _CHAIN_ORDER}
    # cat -> {"total": n, "chains": {ch: n}}
    cats = {}
    for ean, bucket in index.items():
        chains = list(bucket.keys())
        cat = canonical_category(bucket)
        c = cats.setdefault(cat, {"total": 0, "chains": {ch: 0 for ch in _CHAIN_ORDER}})
        c["total"] += 1
        for ch in chains:
            totals[ch] += 1
            c["chains"][ch] += 1
        if len(chains) == 1:
            exclusive[chains[0]] += 1

    chains_out = []
    for ch in _CHAIN_ORDER:
        t = totals[ch]
        chains_out.append({
            "chain": ch, "label": CHAINS[ch]["label"], "color": CHAINS[ch]["color"],
            "eans": t, "exclusive": exclusive[ch],
            "exclusive_pct": round(100 * exclusive[ch] / t, 1) if t else None,
        })
    chains_out.sort(key=lambda c: c["eans"], reverse=True)

    cats_out = []
    for cat, c in cats.items():
        # Kedja med bredast utbud i kategorin.
        leader = max(c["chains"], key=c["chains"].get)
        cats_out.append({
            "category": cat,
            "label": category_label(cat),
            "total": c["total"],
            "leader": leader, "leader_label": CHAINS[leader]["label"],
            "chains": {ch: c["chains"][ch] for ch in _CHAIN_ORDER},
        })
    cats_out.sort(key=lambda c: c["total"], reverse=True)
    return {
        "chains": chains_out,
        "chain_order": _CHAIN_ORDER,
        "chain_meta": {ch: {"label": CHAINS[ch]["label"], "color": CHAINS[ch]["color"]} for ch in _CHAIN_ORDER},
        "categories": cats_out,
        "total_eans": len(index),
        "cache_age_seconds": cache_age_seconds(),
    }
