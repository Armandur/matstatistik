"""Fas 2 (GEO-PLAN): kommun-klassificeringar -> matstat.kommun_klass.

Bygger en kommun-nivå-lookup (290 rader, nyckel kommunkod) som joinas mot store_geo i appen.
Ingen geometri. Källor (alla nedladdade till tmp/geo_cache/, gitignorerad):

- Tillväxtverkets stad/landsbygd-indelning (kommuntyp, 3- och 6-klass) - .xlsx.
- SKR kommungruppsindelning 2023 (9 grupper + 3 huvudgrupper) - .xlsx.
- SCB FA-regioner (FA25) - .xlsx.
- SCB storstadsområden (Stor-Stockholm/Göteborg/Malmö, 2005 års indelning) - .xls (3-block-layout).
- SCB PXWeb-API (BE0101A): kommun-folkmängd, senaste år. Areal/täthet beräknas ur matstat.kommun.

VIKTIGT: kommunkod normaliseras till 4-siffrig nollutfylld sträng från ALLA källor (vissa levererar
heltal). En missad utfyllnad ger tyst NULL för den källans alla kommuner.

KÖRS SOM SKRIVANDE ROLL (fyndkartan, MATSTAT_WRITE_DSN). Kräver att scripts.ingest_geo körts först
(läser matstat.kommun som facit-lista + för areal). Eget idempotent DROP/recreate av kommun_klass.

    .venv/bin/python -m scripts.ingest_kommun
"""
import os
import sys
import urllib.request
from pathlib import Path

import psycopg
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")

WRITE_DSN = os.getenv("MATSTAT_WRITE_DSN")
CACHE_DIR = BASE_DIR / "tmp" / "geo_cache"

SOURCES = {
    "kommuntyp.xlsx": "https://tillvaxtverket.se/download/18.679216ad19d7c174f6e456f0/1776149789699/KommuntyperStadLand_2026.xlsx",
    "storstad.xls": "https://www.scb.se/contentassets/c4b8142033a9440ca53725ca32321a74/storstadsomr.xls",
    "faregioner.xlsx": "https://www.scb.se/contentassets/c4b8142033a9440ca53725ca32321a74/fa-regioner-2025-ar-indelning.xlsx",
    "kommungrupp.xlsx": "https://www.scb.se/contentassets/c4b8142033a9440ca53725ca32321a74/kommungruppsindelning-2023.xlsx",
}

PXWEB_URL = "https://api.scb.se/OV0104/v1/doris/sv/ssd/START/BE/BE0101/BE0101A/BefolkningNy"

DDL = """
DROP TABLE IF EXISTS matstat.kommun_klass CASCADE;
CREATE TABLE matstat.kommun_klass (
    kommunkod       text PRIMARY KEY,    -- '0114'
    namn            text,
    lanskod         text,
    folkmangd       integer,             -- SCB PXWeb, senaste år
    areal_km2       numeric(10,1),       -- landareal ur kommun-geometri (3006)
    tathet          numeric(10,1),       -- invånare/km²
    kommuntyp3      text,                -- Tillväxtverket nivå 1 (3-klass)
    kommuntyp6      text,                -- Tillväxtverket nivå 2 (6-klass)
    skr_grupp       text,                -- SKR kommungrupp 2023 (9 grupper)
    skr_huvudgrupp  text,                -- SKR huvudgrupp (3)
    fa_region       text,                -- SCB FA25
    storstadsomrade text                 -- Stor-Stockholm/Göteborg/Malmö, annars NULL
);
"""

GRANTS = """
GRANT USAGE ON SCHEMA matstat TO matstat;
GRANT SELECT ON matstat.kommun_klass TO matstat;
"""


def _kod(v):
    """Normalisera kommunkod till 4-siffrig nollutfylld sträng (källor blandar int/str)."""
    if v is None:
        return None
    s = str(v).strip().split(".")[0]   # '114', '114.0', '0114' -> '114'/'0114'
    return s.zfill(4) if s.isdigit() else None


def _download():
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    for fn, url in SOURCES.items():
        path = CACHE_DIR / fn
        if not path.exists():
            print(f"  hämtar {fn}...")
            urllib.request.urlretrieve(url, path)


def _parse_kommuntyp():
    import pandas as pd
    df = pd.read_excel(CACHE_DIR / "kommuntyp.xlsx", sheet_name=0, header=None, skiprows=2)
    out = {}
    for _, r in df.iterrows():
        k = _kod(r[2])
        if k:
            out[k] = (r[5], r[7])   # (nivå1/3-klass namn, nivå2/6-klass namn)
    return out


def _parse_skr():
    import pandas as pd
    df = pd.read_excel(CACHE_DIR / "kommungrupp.xlsx", sheet_name="Bilaga1 Lista alla kommuner", header=0)
    out = {}
    for _, r in df.iterrows():
        k = _kod(r.iloc[1])
        if k:
            out[k] = (r.iloc[4], r.iloc[3])   # (kommungrupp, huvudgrupp)
    return out


def _parse_fa():
    import pandas as pd
    df = pd.read_excel(CACHE_DIR / "faregioner.xlsx", sheet_name="FA25", header=0)
    out = {}
    for _, r in df.iterrows():
        k = _kod(r.iloc[3])
        if k:
            out[k] = r.iloc[1]   # FA25Namn
    return out


def _parse_storstad():
    """3-block-layout: Stor-Stockholm (kol 0), Stor-Göteborg (kol 3), Stor-Malmö (kol 6)."""
    import pandas as pd
    df = pd.read_excel(CACHE_DIR / "storstad.xls", sheet_name="Storstadsomr2005 kodnrordning",
                       engine="xlrd", header=None)
    out = {}
    for col, namn in [(0, "Stor-Stockholm"), (3, "Stor-Göteborg"), (6, "Stor-Malmö")]:
        for v in df.iloc[20:, col]:
            k = _kod(v)
            if k:
                out[k] = namn
    return out


def _fetch_folkmangd():
    import json
    q = {"query": [
        {"code": "Region", "selection": {"filter": "all", "values": ["*"]}},
        {"code": "ContentsCode", "selection": {"filter": "item", "values": ["BE0101N1"]}},
        {"code": "Tid", "selection": {"filter": "top", "values": ["1"]}},
    ], "response": {"format": "json-stat2"}}
    req = urllib.request.Request(PXWEB_URL, data=json.dumps(q).encode(),
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=60) as r:
        d = json.loads(r.read())
    cat = d["dimension"]["Region"]["category"]["index"]
    code_by_pos = {pos: code for code, pos in cat.items()}
    vals = d["value"]
    year = list(d["dimension"]["Tid"]["category"]["index"].keys())[0]
    pop = {}
    for i, v in enumerate(vals):
        k = _kod(code_by_pos[i])
        if k and v is not None:
            pop[k] = int(v)
    return pop, year


def main():
    if not WRITE_DSN:
        sys.exit("MATSTAT_WRITE_DSN saknas i .env")

    print("Hämtar kommun-klassificeringskällor...")
    _download()
    kommuntyp = _parse_kommuntyp()
    skr = _parse_skr()
    fa = _parse_fa()
    storstad = _parse_storstad()
    print(f"  kommuntyp {len(kommuntyp)}, SKR {len(skr)}, FA {len(fa)}, storstad {len(storstad)}")
    pop, year = _fetch_folkmangd()
    print(f"  PXWeb folkmängd {len(pop)} regioner (år {year})")

    with psycopg.connect(WRITE_DSN, autocommit=False) as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT to_regclass('matstat.kommun')")
            if cur.fetchone()[0] is None:
                sys.exit("matstat.kommun saknas - kör scripts.ingest_geo först.")
            # Facit-lista + areal (km²) ur kommun-geometrin (3006).
            cur.execute(
                "SELECT kommunkod, namn, lanskod, ST_Area(ST_Transform(geom, 3006))/1e6 "
                "FROM matstat.kommun ORDER BY kommunkod"
            )
            kommuner = cur.fetchall()

            cur.execute(DDL)
            for kod, namn, lanskod, areal in kommuner:
                kt = kommuntyp.get(kod, (None, None))
                sg = skr.get(kod, (None, None))
                folk = pop.get(kod)
                tathet = round(folk / areal, 1) if folk and areal else None
                cur.execute(
                    "INSERT INTO matstat.kommun_klass (kommunkod, namn, lanskod, folkmangd, areal_km2, "
                    "tathet, kommuntyp3, kommuntyp6, skr_grupp, skr_huvudgrupp, fa_region, storstadsomrade) "
                    "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                    (kod, namn, lanskod, folk, round(areal, 1), tathet,
                     kt[0], kt[1], sg[0], sg[1], fa.get(kod), storstad.get(kod)),
                )
            cur.execute(GRANTS)

            # Verifiering
            cur.execute("SELECT count(*) FROM matstat.kommun_klass")
            n = cur.fetchone()[0]
            cur.execute(
                "SELECT count(folkmangd), count(kommuntyp6), count(skr_grupp), count(fa_region), "
                "count(storstadsomrade) FROM matstat.kommun_klass"
            )
            nn = cur.fetchone()
            cur.execute(
                "SELECT kommuntyp6, count(*) FROM matstat.kommun_klass GROUP BY kommuntyp6 ORDER BY 2 DESC"
            )
            dist = cur.fetchall()
        conn.commit()

    print(f"kommun_klass: {n} kommuner")
    print(f"  non-NULL: folkmängd {nn[0]}, kommuntyp6 {nn[1]}, SKR {nn[2]}, FA {nn[3]}, storstad {nn[4]}")
    print("  kommuntyp6 (Tillväxtverket):")
    for typ, c in dist:
        print(f"    {typ}: {c}")
    print("KLART.")


if __name__ == "__main__":
    main()
