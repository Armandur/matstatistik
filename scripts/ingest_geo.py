"""Fas 2 (GEO-PLAN): ingestion av geometri-lager + store_geo.

Laddar in i schemat `matstat` (PostGIS, SRID 4326):
- län (21) + kommun (290) - okfse/sweden-geojson, redan i 4326.
- tätort (~2017) + småort (~3097) - SCB:s öppna geodata via geoserver-WFS (GeoPackage, native
  SWEREF99 / EPSG:3006, reprojiceras till 4326 med geopandas). Attribut: folkmängd, landareal.
- RegSO (~3363, namngivna) + DeSO (~6160, koder) 2025 - SCB finkorniga statistikområden, för
  socioekonomi-join (socioekonomin laddas av scripts/ingest_socioek.py).
- store_geo - per (chain, store_id) point-in-polygon mot kommun/tätort/småort/DeSO/RegSO ur
  public.stores -> kommun/län + tätort + småort + härledd urbanitetsklass + deso_kod/regso_kod.

Kommun-klassificeringar (Tillväxtverket kommuntyp, SKR, FA-region, storstadsområde, folkmängd)
laddas av det SEPARATA scriptet scripts/ingest_kommun.py (matstat.kommun_klass) - ingen geometri,
joinas mot store_geo på kommunkod i appen.

KÖRS SOM SKRIVANDE ROLL (fyndkartan), inte matstat (read-only). DSN ur MATSTAT_WRITE_DSN i .env.
Skriver bara till schemat `matstat`, aldrig public.

    uv sync --group ingest                       # engångs: geopandas-stacken
    .venv/bin/python -m scripts.ingest_geo

Idempotent full refresh för geometri-tabellerna (lan/kommun/tatort/smaort/store_geo).
"""
import json
import os
import sys
import urllib.request
from pathlib import Path

import psycopg
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")

WRITE_DSN = os.getenv("MATSTAT_WRITE_DSN")

LAN_URL = "https://raw.githubusercontent.com/okfse/sweden-geojson/master/swedish_regions.geojson"
KOMMUN_URL = "https://raw.githubusercontent.com/okfse/sweden-geojson/master/swedish_municipalities.geojson"

# SCB öppna geodata (CC0). GeoPackage med alla features i en fil. Senaste årgång = 2023.
WFS_GPKG = (
    "https://geodata.scb.se/geoserver/stat/wfs?service=WFS&version=1.1.0"
    "&request=GetFeature&typeNames=stat:{layer}&outputFormat=geopackage"
)
CACHE_DIR = BASE_DIR / "tmp" / "geo_cache"

DDL = """
DROP TABLE IF EXISTS matstat.store_geo CASCADE;
DROP TABLE IF EXISTS matstat.deso CASCADE;
DROP TABLE IF EXISTS matstat.regso CASCADE;
DROP TABLE IF EXISTS matstat.smaort CASCADE;
DROP TABLE IF EXISTS matstat.tatort CASCADE;
DROP TABLE IF EXISTS matstat.kommun CASCADE;
DROP TABLE IF EXISTS matstat.lan CASCADE;

CREATE TABLE matstat.lan (
    lanskod text PRIMARY KEY,                       -- '01'..'25'
    namn    text NOT NULL,
    geom    geometry(MultiPolygon, 4326) NOT NULL
);

CREATE TABLE matstat.kommun (
    kommunkod text PRIMARY KEY,                     -- '0138'
    lanskod   text NOT NULL REFERENCES matstat.lan(lanskod),
    namn      text NOT NULL,
    geom      geometry(MultiPolygon, 4326) NOT NULL
);

CREATE TABLE matstat.tatort (
    tatortskod text PRIMARY KEY,                    -- '0114TB103'
    namn       text NOT NULL,
    kommunkod  text NOT NULL,
    lanskod    text NOT NULL,
    folkmangd  integer NOT NULL,                    -- SCB 'bef'
    area_ha    integer,
    geom       geometry(MultiPolygon, 4326) NOT NULL
);

CREATE TABLE matstat.smaort (
    smaortskod text PRIMARY KEY,                    -- '0114SB111' (småort = 50-199 inv., onamngiven)
    kommunkod  text NOT NULL,
    lanskod    text NOT NULL,
    folkmangd  integer NOT NULL,
    area_ha    integer,
    geom       geometry(MultiPolygon, 4326) NOT NULL
);

CREATE TABLE matstat.regso (
    regsokod  text PRIMARY KEY,                     -- '1961R007' (regionalt statistikområde, namngivet)
    namn      text NOT NULL,
    kommunkod text NOT NULL,
    lanskod   text NOT NULL,
    geom      geometry(MultiPolygon, 4326) NOT NULL
);

CREATE TABLE matstat.deso (
    desokod   text PRIMARY KEY,                     -- '1280C1070' (demografiskt statistikområde, DeSO 2025)
    regsokod  text NOT NULL,
    kommunkod text NOT NULL,
    lanskod   text NOT NULL,
    geom      geometry(MultiPolygon, 4326) NOT NULL
);

CREATE TABLE matstat.store_geo (
    chain          text NOT NULL,
    store_id       text NOT NULL,
    kommunkod      text,
    kommun_namn    text,
    lanskod        text,
    lan_namn       text,
    tatort_namn    text,        -- tätort butiken ligger i (NULL = utanför tätort)
    folkmangd      integer,     -- folkmängd i den tätorten
    smaort_kod     text,        -- småort butiken ligger i (om utanför tätort)
    urbanitetsklass text,       -- härledd, se POPULATE_STORE_GEO
    deso_kod       text,        -- DeSO 2025 (finkornigt statistikområde, för socioekonomi-join)
    regso_kod      text,        -- RegSO 2025
    regso_namn     text,
    geog           geography(Point, 4326),  -- butikens läge (för snabb KNN-avståndsanalys)
    PRIMARY KEY (chain, store_id)
);

CREATE INDEX idx_kommun_geom ON matstat.kommun USING gist (geom);
CREATE INDEX idx_tatort_geom ON matstat.tatort USING gist (geom);
CREATE INDEX idx_smaort_geom ON matstat.smaort USING gist (geom);
CREATE INDEX idx_regso_geom ON matstat.regso USING gist (geom);
CREATE INDEX idx_deso_geom ON matstat.deso USING gist (geom);
CREATE INDEX idx_store_geo_geog ON matstat.store_geo USING gist (geog);
"""

# store_geo: point-in-polygon mot kommun, tätort OCH småort. lng FÖRST i ST_MakePoint.
# LATERAL ... ORDER BY ... LIMIT 1 ger högst en deterministisk träff per tabell.
# urbanitetsklass = HÄRLEDD bucketing (inte officiell SCB-klass): tätortens folkmängd avgör
# stadsklasserna, småort fångar gles bebyggelse, resten är ren landsbygd.
POPULATE_STORE_GEO = """
INSERT INTO matstat.store_geo
    (chain, store_id, kommunkod, kommun_namn, lanskod, lan_namn,
     tatort_namn, folkmangd, smaort_kod, urbanitetsklass, deso_kod, regso_kod, regso_namn, geog)
SELECT
    s.chain, s.store_id,
    k.kommunkod, k.namn, l.lanskod, l.namn,
    t.namn, t.folkmangd, sm.smaortskod,
    CASE
        WHEN t.folkmangd >= 200000      THEN 'Storstad'
        WHEN t.folkmangd >= 50000       THEN 'Större stad'
        WHEN t.folkmangd >= 10000       THEN 'Stad'
        WHEN t.folkmangd IS NOT NULL    THEN 'Mindre tätort'
        WHEN sm.smaortskod IS NOT NULL  THEN 'Småort'
        ELSE                                 'Landsbygd'
    END,
    d.desokod, r.regsokod, r.namn,
    ST_SetSRID(ST_MakePoint(s.lng, s.lat), 4326)::geography
FROM public.stores s
LEFT JOIN LATERAL (
    SELECT kommunkod, namn, lanskod FROM matstat.kommun k
    WHERE ST_Contains(k.geom, ST_SetSRID(ST_MakePoint(s.lng, s.lat), 4326))
    ORDER BY kommunkod LIMIT 1
) k ON true
LEFT JOIN matstat.lan l ON l.lanskod = k.lanskod
LEFT JOIN LATERAL (
    SELECT namn, folkmangd FROM matstat.tatort t
    WHERE ST_Contains(t.geom, ST_SetSRID(ST_MakePoint(s.lng, s.lat), 4326))
    ORDER BY tatortskod LIMIT 1
) t ON true
LEFT JOIN LATERAL (
    SELECT smaortskod FROM matstat.smaort sm
    WHERE ST_Contains(sm.geom, ST_SetSRID(ST_MakePoint(s.lng, s.lat), 4326))
    ORDER BY smaortskod LIMIT 1
) sm ON true
LEFT JOIN LATERAL (
    SELECT desokod FROM matstat.deso d
    WHERE ST_Contains(d.geom, ST_SetSRID(ST_MakePoint(s.lng, s.lat), 4326))
    ORDER BY desokod LIMIT 1
) d ON true
LEFT JOIN LATERAL (
    SELECT regsokod, namn FROM matstat.regso r
    WHERE ST_Contains(r.geom, ST_SetSRID(ST_MakePoint(s.lng, s.lat), 4326))
    ORDER BY regsokod LIMIT 1
) r ON true
WHERE s.lat IS NOT NULL AND s.lng IS NOT NULL;
"""

GRANTS = """
GRANT USAGE ON SCHEMA matstat TO matstat;
GRANT SELECT ON ALL TABLES IN SCHEMA matstat TO matstat;
"""


def _fetch_geojson(url):
    with urllib.request.urlopen(url, timeout=60) as r:
        return json.load(r)


def _read_gpkg_4326(layer):
    """Laddar (cachat) SCB-WFS-GeoPackage för ett lager och returnerar en GeoDataFrame i 4326."""
    import geopandas as gpd  # lazy: bara SCB-lagren kräver geopandas-stacken

    cache = CACHE_DIR / f"{layer}.gpkg"
    if not cache.exists():
        CACHE_DIR.mkdir(parents=True, exist_ok=True)
        print(f"  hämtar {layer} (GeoPackage) från SCB...")
        urllib.request.urlretrieve(WFS_GPKG.format(layer=layer), cache)
    return gpd.read_file(cache).to_crs(4326)


def _int(v):
    return int(v) if v is not None else None


def _insert_lan(cur, fc):
    for feat in fc["features"]:
        lanskod = f"{int(feat['properties']['l_id']):02d}"
        cur.execute(
            "INSERT INTO matstat.lan (lanskod, namn, geom) "
            "VALUES (%s, %s, ST_Multi(ST_SetSRID(ST_GeomFromGeoJSON(%s), 4326)))",
            (lanskod, feat["properties"]["name"], json.dumps(feat["geometry"])),
        )
    return len(fc["features"])


def _insert_kommun(cur, fc):
    for feat in fc["features"]:
        p = feat["properties"]
        cur.execute(
            "INSERT INTO matstat.kommun (kommunkod, lanskod, namn, geom) "
            "VALUES (%s, %s, %s, ST_Multi(ST_SetSRID(ST_GeomFromGeoJSON(%s), 4326)))",
            (p["id"], p["lan_code"], p["kom_namn"], json.dumps(feat["geometry"])),
        )
    return len(fc["features"])


def _insert_tatort(cur):
    g = _read_gpkg_4326("Tatorter_2023")
    for _, row in g.iterrows():
        cur.execute(
            "INSERT INTO matstat.tatort (tatortskod, namn, kommunkod, lanskod, folkmangd, area_ha, geom) "
            "VALUES (%s, %s, %s, %s, %s, %s, ST_Multi(ST_GeomFromText(%s, 4326)))",
            (row["tatortskod"], row["tatort"], row["kommun"], row["lan"],
             int(row["bef"]), _int(row["area_ha"]), row["geometry"].wkt),
        )
    return len(g)


def _insert_smaort(cur):
    g = _read_gpkg_4326("Smaorter_2023")
    for _, row in g.iterrows():
        cur.execute(
            "INSERT INTO matstat.smaort (smaortskod, kommunkod, lanskod, folkmangd, area_ha, geom) "
            "VALUES (%s, %s, %s, %s, %s, ST_Multi(ST_GeomFromText(%s, 4326)))",
            (row["smaort"], row["kommun"], row["lan"],
             int(row["bef"]), _int(row["area_ha"]), row["geometry"].wkt),
        )
    return len(g)


def _insert_regso(cur):
    g = _read_gpkg_4326("RegSO_2025")
    for _, row in g.iterrows():
        cur.execute(
            "INSERT INTO matstat.regso (regsokod, namn, kommunkod, lanskod, geom) "
            "VALUES (%s, %s, %s, %s, ST_Multi(ST_GeomFromText(%s, 4326)))",
            (row["regsokod"], row["regsonamn"], row["kommunkod"], row["lanskod"], row["geometry"].wkt),
        )
    return len(g)


def _insert_deso(cur):
    g = _read_gpkg_4326("DeSO_2025")
    for _, row in g.iterrows():
        cur.execute(
            "INSERT INTO matstat.deso (desokod, regsokod, kommunkod, lanskod, geom) "
            "VALUES (%s, %s, %s, %s, ST_Multi(ST_GeomFromText(%s, 4326)))",
            (row["desokod"], row["regsokod"], row["kommunkod"], row["lanskod"], row["geometry"].wkt),
        )
    return len(g)


def main():
    if not WRITE_DSN:
        sys.exit("MATSTAT_WRITE_DSN saknas i .env (libpq-DSN för skrivande roll, t.ex. fyndkartan)")

    print("Hämtar län/kommun-GeoJSON...")
    lan_fc = _fetch_geojson(LAN_URL)
    kommun_fc = _fetch_geojson(KOMMUN_URL)

    with psycopg.connect(WRITE_DSN, autocommit=False) as conn:
        with conn.cursor() as cur:
            print("Bygger om matstat-geometritabeller...")
            cur.execute(DDL)
            n_lan = _insert_lan(cur, lan_fc)
            n_kommun = _insert_kommun(cur, kommun_fc)
            print(f"  infogade {n_lan} län, {n_kommun} kommuner")
            print("Laddar tätorter (reprojicerar 3006 -> 4326)...")
            n_tatort = _insert_tatort(cur)
            print(f"  infogade {n_tatort} tätorter")
            print("Laddar småorter...")
            n_smaort = _insert_smaort(cur)
            print(f"  infogade {n_smaort} småorter")
            print("Laddar RegSO + DeSO (statistikområden)...")
            n_regso = _insert_regso(cur)
            n_deso = _insert_deso(cur)
            print(f"  infogade {n_regso} RegSO, {n_deso} DeSO")
            print("Materialiserar store_geo (PIP kommun + tätort + småort + DeSO/RegSO)...")
            cur.execute(POPULATE_STORE_GEO)
            n_store = cur.rowcount
            cur.execute(GRANTS)

            cur.execute(
                "SELECT count(*) FILTER (WHERE kommunkod IS NULL), "
                "count(*) FILTER (WHERE deso_kod IS NULL), "
                "count(*) FILTER (WHERE regso_kod IS NULL) FROM matstat.store_geo"
            )
            n_no_kommun, n_no_deso, n_no_regso = cur.fetchone()
            cur.execute(
                "SELECT urbanitetsklass, count(*) FROM matstat.store_geo "
                "GROUP BY urbanitetsklass ORDER BY count(*) DESC"
            )
            dist = cur.fetchall()
        conn.commit()

    print(f"  store_geo: {n_store} rader, utan träff: kommun {n_no_kommun}, DeSO {n_no_deso}, RegSO {n_no_regso}")
    print("  urbanitetsklass:")
    for klass, n in dist:
        print(f"    {klass}: {n}")
    print("KLART.")


if __name__ == "__main__":
    main()
