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
import json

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


# --- Tillgång / access (alla kedjor - ingen prisskevhet) ---

_TATORT_KLASS = ("CASE WHEN folkmangd>=200000 THEN 'Storstad' WHEN folkmangd>=50000 THEN 'Större stad' "
                 "WHEN folkmangd>=10000 THEN 'Stad' ELSE 'Mindre tätort' END")


def distance_to_discount():
    """Befolkningens avstånd till närmaste lågpriskedja (Lidl/Willys). Per tätort: KNN-avstånd från
    tätortscentrum till närmaste discounter, befolkningsviktat per tätortsstorlek. Obs: bara
    tätortsbefolkning (~88 %); de mest avlägsna (utanför tätort) saknas -> glesbygdens nackdel om
    något underskattad."""
    rows = query(
        f"WITH tat AS (SELECT folkmangd, {_TATORT_KLASS} AS klass, ST_Centroid(geom)::geography AS pt "
        "FROM matstat.tatort), "
        "d AS (SELECT t.klass, t.folkmangd, "
        "(SELECT ST_Distance(t.pt, sg.geog) FROM matstat.store_geo sg "
        " WHERE sg.chain IN ('lidl','willys') ORDER BY t.pt <-> sg.geog LIMIT 1) AS dist_m FROM tat t) "
        "SELECT klass, count(*) AS n, sum(folkmangd) AS pop, "
        "round((sum(folkmangd) FILTER (WHERE dist_m<=5000))::numeric/sum(folkmangd)*100,1) AS pct_5km, "
        "round((percentile_cont(0.5) WITHIN GROUP (ORDER BY dist_m))::numeric/1000,1) AS median_km "
        "FROM d GROUP BY klass"
    )
    by = {r["klass"]: r for r in rows}
    order = ["Storstad", "Större stad", "Stad", "Mindre tätort"]
    return {"rows": [
        {"klass": k, "n": by[k]["n"], "pop": int(by[k]["pop"]),
         "pct_5km": float(by[k]["pct_5km"]), "median_km": float(by[k]["median_km"])}
        for k in order if k in by
    ]}


_KTYP_ORDER = ["Storstadskommuner", "Täta blandade kommuner", "Glesa blandade kommuner",
               "Tätortsnära landsbygdskommuner", "Glesa landsbygdskommuner",
               "Mycket glesa landsbygdskommuner"]


def store_density():
    """Butiker per 10 000 invånare per kommuntyp (Tillväxtverket). Glesbygd har ofta många små
    butiker per capita men få val - visar utbudsstruktur, inte prisnivå."""
    rows = query(
        "WITH pop AS (SELECT kommuntyp6, sum(folkmangd) AS p FROM matstat.kommun_klass "
        "WHERE kommuntyp6 IS NOT NULL GROUP BY kommuntyp6), "
        "st AS (SELECT kk.kommuntyp6, count(*) AS s FROM matstat.store_geo g "
        "JOIN matstat.kommun_klass kk USING (kommunkod) GROUP BY kk.kommuntyp6) "
        "SELECT pop.kommuntyp6 AS typ, st.s AS stores, pop.p AS pop, "
        "round(st.s::numeric/pop.p*10000,2) AS per_10k FROM pop JOIN st ON st.kommuntyp6=pop.kommuntyp6"
    )
    by = {r["typ"]: r for r in rows}
    return {"rows": [
        {"typ": t, "stores": by[t]["stores"], "pop": int(by[t]["pop"]), "per_10k": float(by[t]["per_10k"])}
        for t in _KTYP_ORDER if t in by
    ]}


def discounter_by_deprivation():
    """Andel av butikerna som är lågpriskedjor (Lidl/Willys) per områdesdeprivation. Alla kedjor
    (ingen prisskevhet) -> har utsatta områden mer eller mindre lågpris-utbud?"""
    rows = query(
        "SELECT width_bucket(ds.andel_lag_ekon_std,0,50,5) AS bucket, count(*) AS n, "
        "count(*) FILTER (WHERE g.chain IN ('lidl','willys')) AS disc "
        "FROM matstat.store_geo g JOIN matstat.deso_stat ds ON ds.desokod=g.deso_kod "
        "WHERE g.deso_kod IS NOT NULL GROUP BY bucket ORDER BY bucket"
    )
    labels = {1: "0-10 %", 2: "10-20 %", 3: "20-30 %", 4: "30-40 %", 5: "40-50 %", 6: "50 %+"}
    return {"rows": [
        {"label": labels.get(r["bucket"], "?"), "n": r["n"], "disc": r["disc"],
         "disc_pct": round(100 * r["disc"] / r["n"], 1) if r["n"] else 0}
        for r in rows
    ]}


# --- Fler pris-snitt (ICA/Coop) ---

def _price_grouped(group_col, join=""):
    """{chain: {grp: {n, avg_index}}} - per-butik-prisindex grupperat på godtycklig dimension."""
    rows = query(
        f"SELECT {group_col} AS grp, spi.chain AS chain, count(*) AS n, "
        "round(avg(spi.price_index),1) AS avg_index "
        "FROM matstat.store_price_index spi JOIN matstat.store_geo g USING (chain, store_id) "
        f"{join} WHERE spi.n_products >= :min GROUP BY grp, spi.chain",
        {"min": _MIN_PRODUCTS},
    )
    by_chain = {c: {} for c in _PRICED}
    for r in rows:
        if r["chain"] in by_chain and r["grp"] is not None:
            by_chain[r["chain"]][r["grp"]] = {"n": r["n"], "avg_index": float(r["avg_index"])}
    return by_chain


def _price_chains(by_chain, ordered_grps):
    """Bygg per-kedja-svar (med caveat) ur _price_grouped, i given grupp-ordning."""
    chains = []
    for c in _PRICED:
        rows = [{"grp": g, **by_chain[c][g]} for g in ordered_grps if g in by_chain[c]]
        if rows:
            chains.append({"chain": c, "label": CHAINS[c]["label"], "color": CHAINS[c]["color"],
                           "rows": rows, "caveat": _CAVEAT.get(c)})
    return chains


_FMT_LABELS = {"maxi_ica": "Maxi ICA", "ica_kvantum": "ICA Kvantum", "ica_supermarket": "ICA Supermarket",
               "ica_nara": "ICA Nära", "stora_coop": "Stora Coop", "coop_forum": "Coop Forum",
               "coop": "Coop", "coop_mini": "Coop Mini", "coop_prisvart": "Coop Prisvärt"}
_FMT_ORDER = ["maxi_ica", "ica_kvantum", "ica_supermarket", "ica_nara",
              "stora_coop", "coop_forum", "coop", "coop_mini", "coop_prisvart"]


def price_by_format():
    """Prisindex per butiksformat - kvantifierar U-formen (ICA Nära dyrt, Maxi billigt)."""
    by = _price_grouped("s.brand", "JOIN public.stores s USING (chain, store_id)")
    chains = _price_chains(by, _FMT_ORDER)
    for ch in chains:
        for r in ch["rows"]:
            r["grp"] = _FMT_LABELS.get(r["grp"], r["grp"])
    return {"grp_header": "Butiksformat", "chains": chains}


def price_by_kommuntyp():
    """Prisindex per kommuntyp (Tillväxtverket stad/landsbygd-indelning)."""
    by = _price_grouped("kk.kommuntyp6", "JOIN matstat.kommun_klass kk USING (kommunkod)")
    return {"grp_header": "Kommuntyp (Tillväxtverket)", "chains": _price_chains(by, _KTYP_ORDER)}


def price_by_storstad():
    """Prisindex i storstadsområde (Stor-Sthlm/Gbg/Malmö) vs övriga landet."""
    by = _price_grouped("COALESCE(kk.storstadsomrade,'Övriga landet')",
                        "JOIN matstat.kommun_klass kk USING (kommunkod)")
    order = ["Stor-Stockholm", "Stor-Göteborg", "Stor-Malmö", "Övriga landet"]
    return {"grp_header": "Storstadsområde", "chains": _price_chains(by, order)}


def price_by_lan():
    """Prisindex per län, sorterat dyrast först per kedja."""
    by = _price_grouped("g.lan_namn")
    chains = []
    for c in _PRICED:
        rows = sorted(({"grp": g, **v} for g, v in by[c].items()),
                      key=lambda x: x["avg_index"], reverse=True)
        if rows:
            chains.append({"chain": c, "label": CHAINS[c]["label"], "color": CHAINS[c]["color"],
                           "rows": rows, "caveat": _CAVEAT.get(c)})
    return {"grp_header": "Län", "chains": chains}


# --- Karta: regions-choropleth ---

def region_geojson(level="lan", metric="price"):
    """Choropleth-GeoJSON: län- eller kommun-polygoner (förenklade) + ett mått per region.
    metric='price' = genomsnittligt ICA-prisindex (kommun gallras till >=3 ICA-butiker, annars brus);
    metric='density' = butiker per 10 000 inv. (bara kommun; robust överallt)."""
    level = "kommun" if level == "kommun" else "lan"
    simp = 0.005 if level == "kommun" else 0.02

    if metric == "density" and level == "kommun":
        rows = query(
            "WITH d AS (SELECT kommunkod, count(*) AS s FROM matstat.store_geo GROUP BY kommunkod) "
            "SELECT k.namn, round(d.s::numeric/kk.folkmangd*10000,2) AS val, d.s AS n, "
            "ST_AsGeoJSON(ST_Simplify(k.geom,:simp)) AS geojson "
            "FROM matstat.kommun k JOIN matstat.kommun_klass kk ON kk.kommunkod=k.kommunkod "
            "LEFT JOIN d ON d.kommunkod=k.kommunkod",
            {"simp": simp},
        )
        kind, label = "density", "Butiker per 10 000 inv."
    else:
        key = "kommunkod" if level == "kommun" else "lanskod"
        having = "HAVING count(*) >= 3" if level == "kommun" else ""
        rows = query(
            f"WITH idx AS (SELECT g.{key} AS rk, round(avg(spi.price_index),1) AS val, count(*) AS n "
            "FROM matstat.store_price_index spi JOIN matstat.store_geo g USING (chain, store_id) "
            f"WHERE spi.chain='ica' AND spi.n_products>=:min GROUP BY g.{key} {having}) "
            f"SELECT t.namn, idx.val, idx.n, ST_AsGeoJSON(ST_Simplify(t.geom,:simp)) AS geojson "
            f"FROM matstat.{level} t LEFT JOIN idx ON idx.rk=t.{key}",
            {"min": _MIN_PRODUCTS, "simp": simp},
        )
        kind, label = "price", "ICA-prisindex"

    return {"kind": kind, "label": label, "type": "FeatureCollection", "features": [
        {"type": "Feature",
         "properties": {"namn": r["namn"],
                        "val": float(r["val"]) if r["val"] is not None else None, "n": r["n"]},
         "geometry": json.loads(r["geojson"])}
        for r in rows
    ]}


def _index_updated():
    r = query("SELECT max(updated) AS u FROM matstat.store_price_index")
    return r[0]["u"].isoformat() if r and r[0]["u"] else None
