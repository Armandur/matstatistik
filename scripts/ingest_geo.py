"""Fas 2 (GEO-PLAN): ingestion av administrativa gränser + store_geo.

Laddar län- och kommun-polygoner (okfse/sweden-geojson, SRID 4326) in i schemat
`matstat`, och materialiserar `matstat.store_geo` via point-in-polygon mot
`public.stores`. Tätort-kolumnerna skapas men lämnas NULL (backfillas i ett senare
Fas 2-steg när SCB-tätortsdata laddats - kräver gdal/shp2pgsql, ej i postgis-imagen).

KÖRS SOM SKRIVANDE ROLL (fyndkartan), inte matstat (read-only). DSN läses ur
MATSTAT_WRITE_DSN i .env. Skriver bara till schemat `matstat`, aldrig public.

    .venv/bin/python -m scripts.ingest_geo

Idempotent: släpper och bygger om matstat-tabellerna varje körning (full refresh).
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

DDL = """
-- CASCADE: framtida Fas 3-vyer/matviews på store_geo ska inte blockera re-run.
DROP TABLE IF EXISTS matstat.store_geo CASCADE;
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

CREATE TABLE matstat.store_geo (
    chain          text NOT NULL,
    store_id       text NOT NULL,
    kommunkod      text,
    kommun_namn    text,
    lanskod        text,
    lan_namn       text,
    -- Tätort: backfillas i senare Fas 2-steg (SCB-data), NULL tills vidare.
    tatort_namn    text,
    folkmangd      integer,
    urbanitetsklass text,
    PRIMARY KEY (chain, store_id)
);

CREATE INDEX idx_kommun_geom ON matstat.kommun USING gist (geom);
"""

# store_geo: point-in-polygon. lng FÖRST i ST_MakePoint. LEFT JOIN -> butiker utanför
# alla kommuner får ändå en rad (NULL kommunkod). DISTINCT ON skyddar mot dubbelträff
# på kommungränser (annars PK-krock).
POPULATE_STORE_GEO = """
INSERT INTO matstat.store_geo (chain, store_id, kommunkod, kommun_namn, lanskod, lan_namn)
SELECT DISTINCT ON (s.chain, s.store_id)
    s.chain, s.store_id, k.kommunkod, k.namn, l.lanskod, l.namn
FROM public.stores s
LEFT JOIN matstat.kommun k
    ON ST_Contains(k.geom, ST_SetSRID(ST_MakePoint(s.lng, s.lat), 4326))
LEFT JOIN matstat.lan l ON l.lanskod = k.lanskod
WHERE s.lat IS NOT NULL AND s.lng IS NOT NULL
ORDER BY s.chain, s.store_id, k.kommunkod;
"""

GRANTS = """
GRANT USAGE ON SCHEMA matstat TO matstat;
GRANT SELECT ON ALL TABLES IN SCHEMA matstat TO matstat;
"""


def _fetch_geojson(url):
    with urllib.request.urlopen(url, timeout=60) as r:
        return json.load(r)


def _insert_lan(cur, fc):
    rows = 0
    for feat in fc["features"]:
        lanskod = f"{int(feat['properties']['l_id']):02d}"
        namn = feat["properties"]["name"]
        geom_json = json.dumps(feat["geometry"])
        cur.execute(
            "INSERT INTO matstat.lan (lanskod, namn, geom) "
            "VALUES (%s, %s, ST_Multi(ST_SetSRID(ST_GeomFromGeoJSON(%s), 4326)))",
            (lanskod, namn, geom_json),
        )
        rows += 1
    return rows


def _insert_kommun(cur, fc):
    rows = 0
    for feat in fc["features"]:
        p = feat["properties"]
        cur.execute(
            "INSERT INTO matstat.kommun (kommunkod, lanskod, namn, geom) "
            "VALUES (%s, %s, %s, ST_Multi(ST_SetSRID(ST_GeomFromGeoJSON(%s), 4326)))",
            (p["id"], p["lan_code"], p["kom_namn"], json.dumps(feat["geometry"])),
        )
        rows += 1
    return rows


def main():
    if not WRITE_DSN:
        sys.exit("MATSTAT_WRITE_DSN saknas i .env (libpq-DSN för skrivande roll, t.ex. fyndkartan)")

    print("Hämtar GeoJSON...")
    lan_fc = _fetch_geojson(LAN_URL)
    kommun_fc = _fetch_geojson(KOMMUN_URL)
    print(f"  län: {len(lan_fc['features'])} features, kommun: {len(kommun_fc['features'])} features")

    with psycopg.connect(WRITE_DSN, autocommit=False) as conn:
        with conn.cursor() as cur:
            print("Bygger om matstat-tabeller...")
            cur.execute(DDL)
            n_lan = _insert_lan(cur, lan_fc)
            n_kommun = _insert_kommun(cur, kommun_fc)
            print(f"  infogade {n_lan} län, {n_kommun} kommuner")
            print("Materialiserar store_geo (point-in-polygon)...")
            cur.execute(POPULATE_STORE_GEO)
            n_store = cur.rowcount
            cur.execute(GRANTS)

            # Verifieringsgrind: hur många butiker (med koordinat) fick ingen kommun?
            cur.execute(
                "SELECT count(*) FROM matstat.store_geo WHERE kommunkod IS NULL"
            )
            n_unmatched = cur.fetchone()[0]
        conn.commit()

    print(f"  store_geo: {n_store} rader, varav {n_unmatched} utan kommun-träff")
    print("KLART.")


if __name__ == "__main__":
    main()
