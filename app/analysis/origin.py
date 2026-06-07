"""Ursprung och svenskandel per kedja/kategori.

Ursprunget ligger som en JSON-array av landnamn (svenska, blandad versalisering: `["Sverige"]`,
`["SVERIGE"]`, `["KINA"]`). Vi kanoniserar med `.capitalize()` (enordiga landnamn) och räknar en vara
som svensk om "Sverige" finns bland dess ursprung.

VIKTIG TÄCKNINGS-CAVEAT: ursprung saknas ofta. Coop/City Gross ~80%, Willys/Hemköp ~73% (via
ean_cache), men ICA bara ~8% i katalogen. Svenskandelen beräknas BARA bland varor med känt ursprung
och redovisas tillsammans med täckningen (känt/totalt) - jämför inte kedjor utan att väga in den."""
import json

from ..config import CHAINS, PRICED_CHAINS
from ..normalize import category_label
from .catalog import cache_age_seconds, canonical_category, get_ean_index, get_products

_CHAIN_ORDER = list(PRICED_CHAINS)
_MIN_KNOWN = 20  # minst så många kända-ursprung-varor i en kedja/kategori-cell för en andel


def _countries(origin_raw):
    """Lista av kanoniska landnamn ur en origin-cell (JSON-array eller komma-separerad sträng)."""
    if not origin_raw:
        return []
    val = origin_raw
    if isinstance(val, str):
        s = val.strip()
        if s.startswith("["):
            try:
                val = json.loads(s)
            except ValueError:
                val = [s]
        else:
            val = s.split(",")
    out = []
    for c in val:
        name = str(c).strip().capitalize()
        if name and name not in out:
            out.append(name)
    return out


def origin_overview():
    """Per kedja: svenskandel (bland känt ursprung) + täckning. Plus topp-ursprungsländer och
    svenskandel per kategori (matris)."""
    products = get_products()
    chain_stat = {ch: {"total": 0, "known": 0, "swedish": 0} for ch in _CHAIN_ORDER}
    countries = {}  # land -> antal varu-listningar
    for p in products:
        st = chain_stat[p["chain"]]
        st["total"] += 1
        cs = _countries(p["origin"])
        if not cs:
            continue
        st["known"] += 1
        if "Sverige" in cs:
            st["swedish"] += 1
        for c in cs:
            countries[c] = countries.get(c, 0) + 1

    chains_out = []
    for ch in _CHAIN_ORDER:
        st = chain_stat[ch]
        chains_out.append({
            "chain": ch, "label": CHAINS[ch]["label"], "color": CHAINS[ch]["color"],
            "total": st["total"], "known": st["known"],
            "coverage_pct": round(100 * st["known"] / st["total"], 1) if st["total"] else None,
            "swedish": st["swedish"],
            "swedish_pct": round(100 * st["swedish"] / st["known"], 1) if st["known"] >= _MIN_KNOWN else None,
        })
    chains_out.sort(key=lambda c: c["swedish_pct"] or -1, reverse=True)

    total_known = sum(countries.values())
    countries_out = sorted(
        ({"name": n, "count": v, "pct": round(100 * v / total_known, 1)} for n, v in countries.items()),
        key=lambda c: c["count"], reverse=True,
    )[:12]

    # Svenskandel per kanonisk kategori och kedja (en EAN -> en kategori via indexet).
    cats = {}  # cat -> {ch: [swedish, known]}
    for ean, bucket in get_ean_index().items():
        cat = canonical_category(bucket)
        c = cats.setdefault(cat, {ch: [0, 0] for ch in _CHAIN_ORDER})
        for ch, row in bucket.items():
            cs = _countries(row["origin"])
            if not cs:
                continue
            c[ch][1] += 1
            if "Sverige" in cs:
                c[ch][0] += 1
    cats_out = []
    for cat, c in cats.items():
        known_total = sum(v[1] for v in c.values())
        cats_out.append({
            "category": cat, "label": category_label(cat), "known": known_total,
            "swedish": {ch: (round(100 * c[ch][0] / c[ch][1], 1) if c[ch][1] >= _MIN_KNOWN else None)
                        for ch in _CHAIN_ORDER},
            "counts": {ch: c[ch][1] for ch in _CHAIN_ORDER},
        })
    cats_out.sort(key=lambda c: c["known"], reverse=True)
    return {
        "chains": chains_out,
        "chain_order": _CHAIN_ORDER,
        "chain_meta": {ch: {"label": CHAINS[ch]["label"], "color": CHAINS[ch]["color"]} for ch in _CHAIN_ORDER},
        "countries": countries_out,
        "categories": cats_out,
        "cache_age_seconds": cache_age_seconds(),
    }
