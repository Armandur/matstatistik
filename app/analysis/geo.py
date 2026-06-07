"""Geo-analys (Fas 3): pris och täckning per geografi/urbanitet/socioekonomi.

Läser de materialiserade matstat-tabellerna (store_geo, store_price_index, kommun_klass, deso_stat)
- små och indexerade, så vi kör direkt mot PG per request (till skillnad från katalogen som cachas
  i minnet). Skriver aldrig.

Två kompletterande svar på "är det dyrare på landsbygden?":
- PRIS per butik (ICA/Coop, enda kedjorna med per-butik-pris): tar samma kedja mer i glesbygd?
- TÄCKNING (alla kedjor): saknar glesbygden billiga alternativ? De nationella kedjorna
  (Willys/Hemköp/CG/Lidl) har samma pris överallt, men geografin avgör vilka kedjor/format som finns.

FALLGROP (Coop): per-butik-priset finns bara för Coop-butiker med e-handel (214/722). Små
landsbygdsbutiker utan e-handel saknas -> Coops glesbygdssiffror är tunna OCH skeva (urval).
ICA har i princip full täckning (1287/1288). TÄCKNINGS-vyn (chain_presence) använder ALLA butiker
(public.stores), inte bara prissatta -> opåverkad av e-handelsurvalet.
"""
from ..config import CHAINS
from ..db import query

# Urbanitet från tätast till glesast (för konsekvent ordning i UI).
URBAN_ORDER = ["Storstad", "Större stad", "Stad", "Mindre tätort", "Småort", "Landsbygd"]
_MIN_PRODUCTS = 50  # butiker med färre prissatta varor ger ett brusigt index -> uteslut ur snitten
_PRICED = ("ica", "coop")  # enda kedjorna med per-butik-pris

# Täckningsförbehåll per kedja. ICA: i princip alla butiker (1287/1288). Coop: BARA butiker med
# e-handel (214/722) -> små landsbygdsbutiker utan e-handel saknas helt, så Coops glesbygdssiffror
# är både tunna OCH systematiskt skeva (de få glesbygds-Coop vi har är de atypiska med e-handel).
_CAVEAT = {
    "coop": "Bara Coop-butiker med e-handel (214 av 722) har per-butik-pris. Små "
            "landsbygdsbutiker utan e-handel saknas -> glesbygdssiffrorna är tunna och skeva.",
}


def _chain_meta():
    return {c: {"label": CHAINS[c]["label"], "color": CHAINS[c]["color"]} for c in CHAINS}


def price_by_urbanitet():
    """Per-butik-prisindex (ICA/Coop) per urbanitetsklass. Svaret på 'är landsbygd dyrare?'."""
    rows = query(
        "SELECT g.urbanitetsklass AS klass, spi.chain, count(*) AS n, "
        "round(avg(spi.price_index), 1) AS avg_index, "
        "round((percentile_cont(0.5) WITHIN GROUP (ORDER BY spi.price_index))::numeric, 1) AS median_index "
        "FROM matstat.store_geo g JOIN matstat.store_price_index spi USING (chain, store_id) "
        "WHERE spi.n_products >= :min "
        "GROUP BY g.urbanitetsklass, spi.chain",
        {"min": _MIN_PRODUCTS},
    )
    by_chain = {c: {} for c in _PRICED}
    for r in rows:
        if r["chain"] in by_chain:
            by_chain[r["chain"]][r["klass"]] = {
                "n": r["n"], "avg_index": float(r["avg_index"]), "median_index": float(r["median_index"])
            }
    chains = []
    for c in _PRICED:
        klasser = [
            {"klass": k, **by_chain[c][k]} for k in URBAN_ORDER if k in by_chain[c]
        ]
        if klasser:
            chains.append({"chain": c, "label": CHAINS[c]["label"], "color": CHAINS[c]["color"],
                           "klasser": klasser, "caveat": _CAVEAT.get(c)})
    return {"order": URBAN_ORDER, "chains": chains, "updated": _index_updated()}


def chain_presence():
    """Kedje- och format-mix per urbanitetsklass (ALLA kedjor). Geografins priseffekt för de
    nationella kedjorna = vilka kedjor/format som finns där, inte per-butik-pris."""
    chain_rows = query(
        "SELECT urbanitetsklass AS klass, chain, count(*) AS n "
        "FROM matstat.store_geo WHERE chain IS NOT NULL AND urbanitetsklass IS NOT NULL "
        "GROUP BY urbanitetsklass, chain"
    )
    presence = {k: {} for k in URBAN_ORDER}
    totals = {k: 0 for k in URBAN_ORDER}
    for r in chain_rows:
        if r["klass"] in presence:
            presence[r["klass"]][r["chain"]] = r["n"]
            totals[r["klass"]] += r["n"]
    klasser = [
        {"klass": k, "total": totals[k], "chains": presence[k]}
        for k in URBAN_ORDER if totals[k] > 0
    ]
    # ICA-format per urbanitet (Nära dyrt -> Maxi billigt): tydligaste format-priseffekten.
    fmt_rows = query(
        "SELECT g.urbanitetsklass AS klass, s.brand AS format, count(*) AS n "
        "FROM matstat.store_geo g JOIN public.stores s USING (chain, store_id) "
        "WHERE g.chain = 'ica' AND g.urbanitetsklass IS NOT NULL "
        "GROUP BY g.urbanitetsklass, s.brand"
    )
    ica_format = {k: {} for k in URBAN_ORDER}
    for r in fmt_rows:
        if r["klass"] in ica_format:
            ica_format[r["klass"]][r["format"]] = r["n"]
    return {
        "order": URBAN_ORDER,
        "chain_order": list(CHAINS),
        "chain_meta": _chain_meta(),
        "klasser": klasser,
        "ica_format": [{"klass": k, "formats": ica_format[k]} for k in URBAN_ORDER if ica_format[k]],
    }


def price_vs_socioek():
    """Per-butik-prisindex per kedja (ICA/Coop var för sig) mot områdets ekonomiska standard.
    Butiker bucketas på andel låg ekonomisk standard i sitt DeSO."""
    rows = query(
        "SELECT spi.chain, width_bucket(ds.andel_lag_ekon_std, 0, 50, 5) AS bucket, "
        "count(*) AS n, round(avg(spi.price_index), 1) AS avg_index "
        "FROM matstat.store_geo g "
        "JOIN matstat.store_price_index spi USING (chain, store_id) "
        "JOIN matstat.deso_stat ds ON ds.desokod = g.deso_kod "
        "WHERE spi.n_products >= :min AND g.deso_kod IS NOT NULL "
        "GROUP BY spi.chain, bucket ORDER BY spi.chain, bucket",
        {"min": _MIN_PRODUCTS},
    )
    labels = {1: "0-10 %", 2: "10-20 %", 3: "20-30 %", 4: "30-40 %", 5: "40-50 %", 6: "50 %+"}
    by_chain = {c: [] for c in _PRICED}
    for r in rows:
        if r["chain"] in by_chain:
            by_chain[r["chain"]].append(
                {"label": labels.get(r["bucket"], "?"), "n": r["n"], "avg_index": float(r["avg_index"])}
            )
    chains = [
        {"chain": c, "label": CHAINS[c]["label"], "color": CHAINS[c]["color"],
         "buckets": by_chain[c], "caveat": _CAVEAT.get(c)}
        for c in _PRICED if by_chain[c]
    ]
    return {"chains": chains}


def map_points():
    """Alla butiker med koordinat för Leaflet: läge, kedja, format, urbanitet, prisindex (ICA/Coop)."""
    rows = query(
        "SELECT s.chain, s.store_id, s.name, s.lat, s.lng, s.brand AS format, "
        "g.urbanitetsklass, g.kommun_namn, spi.price_index "
        "FROM public.stores s JOIN matstat.store_geo g USING (chain, store_id) "
        "LEFT JOIN matstat.store_price_index spi USING (chain, store_id) "
        "WHERE s.lat IS NOT NULL AND s.lng IS NOT NULL"
    )
    return {
        "chain_meta": _chain_meta(),
        "points": [
            {"chain": r["chain"], "name": r["name"], "lat": r["lat"], "lng": r["lng"],
             "format": r["format"], "urban": r["urbanitetsklass"], "kommun": r["kommun_namn"],
             "price_index": float(r["price_index"]) if r["price_index"] is not None else None}
            for r in rows
        ],
    }


def _index_updated():
    r = query("SELECT max(updated) AS u FROM matstat.store_price_index")
    return r[0]["u"].isoformat() if r and r[0]["u"] else None
