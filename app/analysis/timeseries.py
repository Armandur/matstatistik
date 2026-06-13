"""Omprissättning / största prisrörelser (catalog_price_observations).

VIKTIGT: detta är INTE ett inflationsindex. Historiken är ~10 dagar och de stora första-crawl-dagarna
(06-05/06-06) skrev en baslinje-observation per vara (first_seen), inte verkliga ändringar -> den
första "ändringen" jämförs mot en ostadig onboardings-baslinje, inte mot marknaden. Vyn visar därför
REPRISSÄTTNINGS-AKTIVITET och de största rörelserna, ärligt etiketterat, tills historiken vuxit.

NATIONELLA KEDJOR ENDAST (Willys/Hemköp/City Gross, store=NULL): ett pris per vara för hela landet ->
en ändring är en riktig omprissättning. ICA/Coop är per-butik och deras "ändringar" speglar
crawl-kadensen (en butik får en observation när den crawlas om) snarare än marknaden -> utesluts här;
deras butiks-variation visas i stället i Butiksspridning-fliken.

Observationer är append-on-change: LAG per (chain, product_id) ger föregående pris. Källskräp
filtreras (ändring utanför 0,2x-5x = felskrap)."""
from statistics import median

from ..config import CHAINS
from ..db import query
from ..normalize import category_for_catalog, category_label

_CHAINS = ("willys", "hemkop", "citygross")
_MOVERS = 8  # antal i topp-listorna (upp/ned) per kedja


def _changes():
    """Alla prisändringar (national chains) med föregående pris, %-förändring, namn och kategori."""
    return query(
        "WITH seq AS ("
        "  SELECT chain, product_id, observed_at, price, "
        "         lag(price) OVER (PARTITION BY chain, product_id ORDER BY observed_at) prev "
        "  FROM catalog_price_observations "
        "  WHERE chain IN ('willys','hemkop','citygross') AND price > 0"
        ") "
        "SELECT s.chain, s.product_id, s.price, s.prev, "
        "       100.0 * (s.price - s.prev) / s.prev AS pct, cp.name, cp.category_raw "
        "FROM seq s JOIN catalog_products cp ON cp.chain = s.chain AND cp.product_id = s.product_id "
        "WHERE s.prev IS NOT NULL AND s.price <> s.prev AND s.price / s.prev BETWEEN 0.2 AND 5"
    )


def _window():
    r = query("SELECT min(observed_at) lo, max(observed_at) hi FROM catalog_price_observations "
              "WHERE chain IN ('willys','hemkop','citygross')")
    return (r[0]["lo"], r[0]["hi"]) if r else (None, None)


def repricing():
    rows = _changes()
    per = {ch: {"products": set(), "up": [], "down": [], "up_movers": [], "down_movers": []}
           for ch in _CHAINS}
    for r in rows:
        ch = r["chain"]
        if ch not in per:
            continue
        pct = float(r["pct"])
        p = per[ch]
        p["products"].add(r["product_id"])
        mover = {"name": r["name"], "category_label": category_label(category_for_catalog(ch, r["category_raw"])),
                 "from": round(r["prev"], 2), "to": round(r["price"], 2), "pct": round(pct, 1)}
        if pct > 0:
            p["up"].append(pct)
            p["up_movers"].append(mover)
        else:
            p["down"].append(pct)
            p["down_movers"].append(mover)
    lo, hi = _window()
    chains = []
    for ch in _CHAINS:
        p = per[ch]
        nch = len(p["up"]) + len(p["down"])
        if not nch:
            continue
        chains.append({
            "chain": ch, "label": CHAINS[ch]["label"], "color": CHAINS[ch]["color"],
            "products_repriced": len(p["products"]), "changes": nch,
            "increases": len(p["up"]), "decreases": len(p["down"]),
            "median_increase_pct": round(median(p["up"]), 1) if p["up"] else None,
            "median_decrease_pct": round(median(p["down"]), 1) if p["down"] else None,
            "up_movers": sorted(p["up_movers"], key=lambda m: m["pct"], reverse=True)[:_MOVERS],
            "down_movers": sorted(p["down_movers"], key=lambda m: m["pct"])[:_MOVERS],
        })
    return {"chains": chains, "window": {"from": (lo or "")[:10], "to": (hi or "")[:10]}}
