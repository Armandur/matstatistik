"""Fas 2 (GEO-PLAN): ingestion av administrativa gränser + tätorter + store_geo.

Laddar in i schemat `matstat` (PostGIS, SRID 4326):
- län (21) + kommun (290) - okfse/sweden-geojson, redan i 4326.
- tätort (~2017) - SCB:s öppna geodata via geoserver-WFS (GeoPackage, native SWEREF99 /
  EPSG:3006, reprojiceras till 4326 med geopandas). Attribut: folkmängd, landareal m.m.
- store_geo - per (chain, store_id) point-in-polygon mot kommun OCH tätort ur public.stores
  -> kommun/län + tätort + härledd urbanitetsklass. Materialiserad.

KÖRS SOM SKRIVANDE ROLL (fyndkartan), inte matstat (read-only). DSN ur MATSTAT_WRITE_DSN
i .env. Skriver bara till schemat `matstat`, aldrig public.

    uv sync --group ingest                       # engångs: geopandas-stacken
    .venv/bin/python -m scripts.ingest_geo

Idempotent full refresh: släpper och bygger om ALLA matstat-tabeller varje körning. Tätort
laddas och store_geo-tätortskolumnerna fylls i SAMMA flöde (ingen separat backfill som annars
skrivs över vid nästa körning).

Not: tätort serveras även som GeoJSON i 4326 av samma WFS (srsName=EPSG:4326), så geopandas är
inte strikt nödvändigt - men gpkg+geopandas tar alla features i en fil (ingen WFS-paging) och
återanvänds om vi senare laddar DeSO/RegSO/Småorter. Heavy dep = medvetet robusthetsval.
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

# SCB öppna geodata (CC0). GeoPackage med alla tätorter i en fil. Senaste årgång = 2023.
TATORT_GPKG_URL = (
    "https://geodata.scb.se/geoserver/stat/wfs?service=WFS&version=1.1.0"
    "&request=GetFeature&typeNames=stat:Tatorter_2023&outputFormat=geopackage"
)
TATORT_CACHE = BASE_DIR / "tmp" / "geo_cache" / "tatorter_2023.gpkg"

DDL = """
DROP TABLE IF EXISTS matstat.store_geo CASCADE;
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
    area_ha    integer,                             -- SCB 'area_ha' (landareal, hektar)
    geom       geometry(MultiPolygon, 4326) NOT NULL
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
    urbanitetsklass text,       -- härledd ur tätortens folkmängd (se POPULATE_STORE_GEO)
    PRIMARY KEY (chain, store_id)
);

CREATE INDEX idx_kommun_geom ON matstat.kommun USING gist (geom);
CREATE INDEX idx_tatort_geom ON matstat.tatort USING gist (geom);
"""

# store_geo: point-in-polygon mot kommun OCH tätort. lng FÖRST i ST_MakePoint. LATERAL ... LIMIT 1
# ger högst en träff per tabell (ingen radmultiplikation, ingen dubbelträff-krock på gränser).
# urbanitetsklass är en HÄRLEDD bucketing ur tätortens folkmängd (inte en officiell SCB-klass):
#   >=200000 Storstad (Sthlm/Gbg/Malmö) | 50000-199999 Större stad | 10000-49999 Stad |
#   200-9999 Mindre tätort | utanför tätort -> Landsbygd.
POPULATE_STORE_GEO = """
INSERT INTO matstat.store_geo
    (chain, store_id, kommunkod, kommun_namn, lanskod, lan_namn, tatort_namn, folkmangd, urbanitetsklass)
SELECT
    s.chain, s.store_id,
    k.kommunkod, k.namn, l.lanskod, l.namn,
    t.namn, t.folkmangd,
    CASE
        WHEN t.folkmangd IS NULL      THEN 'Landsbygd'
        WHEN t.folkmangd >= 200000    THEN 'Storstad'
        WHEN t.folkmangd >= 50000     THEN 'Större stad'
        WHEN t.folkmangd >= 10000     THEN 'Stad'
        ELSE                               'Mindre tätort'
    END
FROM public.stores s
LEFT JOIN LATERAL (
    SELECT kommunkod, namn, lanskod FROM matstat.kommun k
    WHERE ST_Contains(k.geom, ST_SetSRID(ST_MakePoint(s.lng, s.lat), 4326))
    ORDER BY kommunkod LIMIT 1                       -- deterministiskt vid gräns-sliver-överlapp
) k ON true
LEFT JOIN matstat.lan l ON l.lanskod = k.lanskod
LEFT JOIN LATERAL (
    SELECT namn, folkmangd FROM matstat.tatort t
    WHERE ST_Contains(t.geom, ST_SetSRID(ST_MakePoint(s.lng, s.lat), 4326))
    ORDER BY tatortskod LIMIT 1
) t ON true
WHERE s.lat IS NOT NULL AND s.lng IS NOT NULL;
"""

GRANTS = """
GRANT USAGE ON SCHEMA matstat TO matstat;
GRANT SELECT ON ALL TABLES IN SCHEMA matstat TO matstat;
"""


def _fetch_geojson(url):
    with urllib.request.urlopen(url, timeout=60) as r:
        return json.load(r)


def _download_tatort():
    """Laddar ner tätort-gpkg till cache (tmp/, gitignorerad). Återanvänder om den finns."""
    if TATORT_CACHE.exists():
        return TATORT_CACHE
    TATORT_CACHE.parent.mkdir(parents=True, exist_ok=True)
    print(f"  hämtar tätort-GeoPackage från SCB ({TATORT_GPKG_URL.split('typeNames=')[1][:20]}...)")
    urllib.request.urlretrieve(TATORT_GPKG_URL, TATORT_CACHE)
    return TATORT_CACHE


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
    import geopandas as gpd  # lazy: bara tätort kräver geopandas-stacken

    g = gpd.read_file(_download_tatort()).to_crs(4326)
    for _, row in g.iterrows():
        cur.execute(
            "INSERT INTO matstat.tatort (tatortskod, namn, kommunkod, lanskod, folkmangd, area_ha, geom) "
            "VALUES (%s, %s, %s, %s, %s, %s, ST_Multi(ST_GeomFromText(%s, 4326)))",
            (
                row["tatortskod"], row["tatort"], row["kommun"], row["lan"],
                int(row["bef"]), int(row["area_ha"]) if row["area_ha"] is not None else None,
                row["geometry"].wkt,
            ),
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
            print("Bygger om matstat-tabeller...")
            cur.execute(DDL)
            n_lan = _insert_lan(cur, lan_fc)
            n_kommun = _insert_kommun(cur, kommun_fc)
            print(f"  infogade {n_lan} län, {n_kommun} kommuner")
            print("Laddar tätorter (reprojicerar 3006 -> 4326)...")
            n_tatort = _insert_tatort(cur)
            print(f"  infogade {n_tatort} tätorter")
            print("Materialiserar store_geo (point-in-polygon kommun + tätort)...")
            cur.execute(POPULATE_STORE_GEO)
            n_store = cur.rowcount
            cur.execute(GRANTS)

            cur.execute("SELECT count(*) FROM matstat.store_geo WHERE kommunkod IS NULL")
            n_no_kommun = cur.fetchone()[0]
            cur.execute(
                "SELECT urbanitetsklass, count(*) FROM matstat.store_geo "
                "GROUP BY urbanitetsklass ORDER BY count(*) DESC"
            )
            dist = cur.fetchall()
        conn.commit()

    print(f"  store_geo: {n_store} rader, {n_no_kommun} utan kommun-träff")
    print("  urbanitetsklass:")
    for klass, n in dist:
        print(f"    {klass}: {n}")
    print("KLART.")


if __name__ == "__main__":
    main()
