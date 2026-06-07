"""Fas 3-enhet "pris vs socioekonomi": socioekonomisk statistik per DeSO -> matstat.deso_stat.

Hämtar ekonomisk standard per DeSO (SCB Statistikdatabasen, tabell HE0110I/Tab4InkDesoRegso) och
materialiserar matstat.deso_stat (nyckel desokod), joinas mot store_geo.deso_kod i appen. Möjliggör
"är butiker i låginkomstområden dyrare?".

Mått (SCB, senaste år, ålder=totalt):
- andel_lag_ekon_std - % med LÅG ekonomisk standard (< 60 % av medianen, EU:s at-risk-of-poverty).
- andel_hog_ekon_std - % med hög ekonomisk standard (> 200 % av medianen).
- antal_personer - befolkning i området (helårshushåll).

SEMANTIK-FALLGROP (Fas 3): låg ekonomisk standard != fattigdom i student-DeSO - studenter räknas som
låginkomst (t.ex. en Uppsala-DeSO på 87 %). "Är butiker i låginkomstområden dyrare?" blandar då ihop
studenttäta och genuint utsatta områden. Överväg åldersfilter (Alder 20-64) eller flagga små
DeSO med hög andel i analysen. Se STATS.md "semantik-fallgropar".

DeSO-koderna i SSD har suffix `_DeSO2025` (tabellen bär även DeSO 2018 med BARA baskoden -> måste
filtreras på suffixet, annars dras 2018-data tyst in på 2025-geometri). 0 % suppression vid DeSO
(verifierat), så statistiken bor på DeSO-nivå (finast). store_geo bär även regso_kod om RegSO-nivå
behövs senare.

KÖRS SOM SKRIVANDE ROLL (fyndkartan, MATSTAT_WRITE_DSN). Kräver att scripts.ingest_geo körts först
(läser matstat.deso). Eget idempotent DROP/recreate av deso_stat (rörs ej av geo-re-run).

    .venv/bin/python -m scripts.ingest_socioek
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
TAB4_URL = "https://api.scb.se/OV0104/v1/doris/sv/ssd/START/HE/HE0110/HE0110I/Tab4InkDesoRegso"
# ContentsCode -> kolumn
CC = {"000008AC": "andel_lag_ekon_std", "000008AD": "andel_hog_ekon_std", "000008AE": "antal_personer"}

DDL = """
DROP TABLE IF EXISTS matstat.deso_stat CASCADE;
CREATE TABLE matstat.deso_stat (
    desokod            text PRIMARY KEY,    -- DeSO 2025, matchar matstat.deso.desokod
    ar                 text,
    antal_personer     integer,
    andel_lag_ekon_std numeric(5,1),        -- % låg ekonomisk standard (EU at-risk-of-poverty)
    andel_hog_ekon_std numeric(5,1)
);
GRANT USAGE ON SCHEMA matstat TO matstat;
GRANT SELECT ON matstat.deso_stat TO matstat;
"""


def _fetch_tab4(desokoder):
    body = {"query": [
        {"code": "Region", "selection": {"filter": "item", "values": [c + "_DeSO2025" for c in desokoder]}},
        {"code": "Alder", "selection": {"filter": "item", "values": ["tot"]}},
        {"code": "ContentsCode", "selection": {"filter": "item", "values": list(CC)}},
        {"code": "Tid", "selection": {"filter": "top", "values": ["1"]}},
    ], "response": {"format": "json-stat2"}}
    req = urllib.request.Request(TAB4_URL, data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=120) as r:
        d = json.loads(r.read())

    ids, size, vals = d["id"], d["size"], d["value"]
    reg_idx = d["dimension"]["Region"]["category"]["index"]   # 'kod_DeSO2025' -> pos
    cc_idx = d["dimension"]["ContentsCode"]["category"]["index"]
    year = list(d["dimension"]["Tid"]["category"]["index"])[0]

    def flat(coords):  # row-major flat-index över id-ordningen
        i = 0
        for k, sz in zip(ids, size):
            i = i * sz + coords[k]
        return i

    rows = {}
    for kod in desokoder:
        pos = reg_idx[kod + "_DeSO2025"]
        rec = {}
        for cc, col in CC.items():
            rec[col] = vals[flat({"Region": pos, "Alder": 0, "ContentsCode": cc_idx[cc], "Tid": 0})]
        rows[kod] = rec
    return rows, year


def main():
    if not WRITE_DSN:
        sys.exit("MATSTAT_WRITE_DSN saknas i .env")

    with psycopg.connect(WRITE_DSN, autocommit=False) as conn:
        with conn.cursor() as cur:
            if cur.execute("SELECT to_regclass('matstat.deso')").fetchone()[0] is None:
                sys.exit("matstat.deso saknas - kör scripts.ingest_geo först.")
            desokoder = [r[0] for r in cur.execute("SELECT desokod FROM matstat.deso ORDER BY desokod")]
            print(f"Hämtar ekonomisk standard för {len(desokoder)} DeSO från SCB...")
            rows, year = _fetch_tab4(desokoder)
            print(f"  år {year}")

            cur.execute(DDL)
            for kod in desokoder:
                r = rows[kod]
                cur.execute(
                    "INSERT INTO matstat.deso_stat (desokod, ar, antal_personer, andel_lag_ekon_std, "
                    "andel_hog_ekon_std) VALUES (%s,%s,%s,%s,%s)",
                    (kod, year, r["antal_personer"], r["andel_lag_ekon_std"], r["andel_hog_ekon_std"]),
                )

            cur.execute(
                "SELECT count(*), count(andel_lag_ekon_std), count(antal_personer) FROM matstat.deso_stat"
            )
            n, n_lag, n_pers = cur.fetchone()
        conn.commit()

    print(f"deso_stat: {n} DeSO (non-NULL: låg-andel {n_lag}, antal {n_pers}, år {year})")
    print("KLART.")


if __name__ == "__main__":
    main()
