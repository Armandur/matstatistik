"""Private label (egna märkesvaror) vs branded.

Egna märken har kedjeinterna EAN och matchar aldrig cross-chain, så analysen är INOM varje kedja:
hur stor andel av sortimentet är eget märke, och hur mycket billigare är det egna märket än branded?

Detektering (se normalize.is_private_label): ICA via EAN-prefix 731869 (ICA saknar brand-fält),
övriga via private_brands-tabellen. Prisgap mäts på JÄMFÖRPRIS (kr/kg|l|st) inom (kategori, enhet)-
kohorter så att olika förpackningsstorlekar och enheter inte blandas - branded och eget märke jämförs
bara när de mäts i samma enhet inom samma kategori."""
from statistics import median

from ..config import CHAINS, PRICED_CHAINS
from ..normalize import category_label
from .catalog import cache_age_seconds, canonical_category, get_ean_index, get_products

_CHAIN_ORDER = list(PRICED_CHAINS)
_MIN_COHORT = 8   # minst så många varor på VARDERA sidan i en (kategori, enhet)-kohort för prisgap


def _chain_discount(rows):
    """Median-rabatt (%) för eget märke vs branded över (kategori, enhet)-kohorter. rows = kedjans
    produkter. Returnerar (median_discount_pct, n_cohorts) - None om för lite data."""
    cohorts = {}  # (category, unit) -> {"pl": [cmp...], "br": [cmp...]}
    for p in rows:
        cv, unit = p["comparison_value"], p["comparison_unit"]
        if not cv or not unit:
            continue
        c = cohorts.setdefault((p["category"], unit), {"pl": [], "br": []})
        (c["pl"] if p["private_label"] else c["br"]).append(cv)
    discounts = []
    for c in cohorts.values():
        if len(c["pl"]) >= _MIN_COHORT and len(c["br"]) >= _MIN_COHORT:
            mb = median(c["br"])
            if mb > 0:
                discounts.append(100 * (1 - median(c["pl"]) / mb))
    if not discounts:
        return None, 0
    return round(median(discounts), 1), len(discounts)


def private_label_overview():
    """Per kedja: andel eget märke + median prisrabatt vs branded. Plus PL-andel per kategori (matris)."""
    products = get_products()
    by_chain = {ch: [] for ch in _CHAIN_ORDER}
    for p in products:
        by_chain[p["chain"]].append(p)

    chains_out = []
    for ch in _CHAIN_ORDER:
        rows = by_chain[ch]
        total = len(rows)
        pl = sum(1 for p in rows if p["private_label"])
        disc, ncoh = _chain_discount(rows)
        chains_out.append({
            "chain": ch, "label": CHAINS[ch]["label"], "color": CHAINS[ch]["color"],
            "total": total, "pl_count": pl, "branded_count": total - pl,
            "pl_share_pct": round(100 * pl / total, 1) if total else None,
            "discount_pct": disc, "cohorts": ncoh,
        })
    chains_out.sort(key=lambda c: c["pl_share_pct"] or 0, reverse=True)

    # PL-andel per kanonisk kategori och kedja (en EAN -> en kategori via indexet, per kedja räknat).
    cats = {}  # cat -> {ch: [pl, total]}
    for ean, bucket in get_ean_index().items():
        cat = canonical_category(bucket)
        c = cats.setdefault(cat, {ch: [0, 0] for ch in _CHAIN_ORDER})
        for ch, row in bucket.items():
            c[ch][1] += 1
            if row["private_label"]:
                c[ch][0] += 1
    cats_out = []
    for cat, c in cats.items():
        total = sum(v[1] for v in c.values())
        cats_out.append({
            "category": cat, "label": category_label(cat), "total": total,
            "shares": {ch: (round(100 * c[ch][0] / c[ch][1], 1) if c[ch][1] else None) for ch in _CHAIN_ORDER},
            "counts": {ch: c[ch][1] for ch in _CHAIN_ORDER},
        })
    cats_out.sort(key=lambda c: c["total"], reverse=True)
    return {
        "chains": chains_out,
        "chain_order": _CHAIN_ORDER,
        "chain_meta": {ch: {"label": CHAINS[ch]["label"], "color": CHAINS[ch]["color"]} for ch in _CHAIN_ORDER},
        "categories": cats_out,
        "cache_age_seconds": cache_age_seconds(),
    }
