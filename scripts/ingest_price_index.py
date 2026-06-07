"""Fas 3: per-butik-prisindex (ICA/Coop) -> matstat.store_price_index.

Endast ICA (1288 butiker) och Coop (214/722, partiell täckning) har per-butik-pris i
catalog_store_prices; Willys/Hemköp/City Gross/Lidl är NATIONELLA (ingen per-butik-prisvariation).

FALLGROP (Coop): de 214 är BARA butiker med e-handel. Små landsbygdsbutiker utan e-handel finns inte
i catalog_store_prices alls -> Coops glesbygdsurval är systematiskt skevt (de få vi har är de
atypiska e-handelsbutikerna). ICA har i princip full täckning. Geo-vyn flaggar detta för Coop.
Index per butik = median över butikens varor av (butikens pris / kedjans nationella snitt för varan)
* 100. 100 = kedjans norm, >100 = butiken tar mer än snittbutiken i kedjan. Varje vara mäts mot sitt
EGET nationella snitt -> mix-kontrollerat (en butik som bara säljer dyra varor straffas inte).
INOM kedja - ett ICA-index på 105 är inte jämförbart med ett Coop-index på 105.

Butiks-ID-bro: catalog_store_prices.store är kedjans interna butiksnummer, INTE stores.store_id.
ICA: stores.native->>'accountNumber'. Coop: stores.native->>'ledgerAccountNumber'.

Materialiserat (median-aggregeringen tar ~85 s över 18,6M ICA-rader) -> appen läser ~1500 rader och
joinar mot store_geo på (chain, store_id). Kör om när priserna uppdaterats (crawl). Egen idempotent
tabell, joinas på (chain, store_id). `updated` exponeras i UI (prisindex != live katalog-TTL).

KÖRS SOM SKRIVANDE ROLL (fyndkartan, MATSTAT_WRITE_DSN).

    .venv/bin/python -m scripts.ingest_price_index
"""
import os
import sys
from pathlib import Path

import psycopg
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")

WRITE_DSN = os.getenv("MATSTAT_WRITE_DSN")

DDL = """
DROP TABLE IF EXISTS matstat.store_price_index CASCADE;
CREATE TABLE matstat.store_price_index (
    chain       text NOT NULL,
    store_id    text NOT NULL,
    price_index numeric(6,1) NOT NULL,   -- median(butikspris/kedjesnitt per vara)*100, 100=kedjenorm
    n_products  integer NOT NULL,        -- antal prissatta varor (lågt -> brusigt index)
    updated     timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (chain, store_id)
);
"""

# a.n >= 20: bara varor med bred butikstäckning ger ett stabilt nationellt snitt att mäta mot.
POPULATE = """
INSERT INTO matstat.store_price_index (chain, store_id, price_index, n_products)
WITH avgp AS (
    SELECT chain, product_id, AVG(price) AS avgp, count(*) AS n
    FROM catalog_store_prices WHERE price > 0 GROUP BY chain, product_id
),
idx AS (
    SELECT csp.chain, csp.store,
        percentile_cont(0.5) WITHIN GROUP (ORDER BY csp.price / a.avgp) * 100 AS price_index,
        count(*) AS n_products
    FROM catalog_store_prices csp
    JOIN avgp a USING (chain, product_id)
    WHERE csp.price > 0 AND a.n >= 20
    GROUP BY csp.chain, csp.store
)
SELECT idx.chain, s.store_id, round(idx.price_index::numeric, 1), idx.n_products
FROM idx
JOIN stores s ON s.chain = idx.chain
    AND COALESCE(s.native::json->>'accountNumber', s.native::json->>'ledgerAccountNumber') = idx.store;
"""

GRANTS = """
GRANT USAGE ON SCHEMA matstat TO matstat;
GRANT SELECT ON matstat.store_price_index TO matstat;
"""


def main():
    if not WRITE_DSN:
        sys.exit("MATSTAT_WRITE_DSN saknas i .env")
    print("Beräknar per-butik-prisindex (median över 18,6M rader, ~85 s)...")
    with psycopg.connect(WRITE_DSN, autocommit=False) as conn:
        with conn.cursor() as cur:
            cur.execute(DDL)
            cur.execute(POPULATE)
            n = cur.rowcount
            cur.execute(GRANTS)
            cur.execute(
                "SELECT chain, count(*), round(avg(price_index),1), round(min(price_index),1), "
                "round(max(price_index),1), round(avg(n_products)) FROM matstat.store_price_index "
                "GROUP BY chain ORDER BY chain"
            )
            stats = cur.fetchall()
        conn.commit()
    print(f"store_price_index: {n} butiker")
    for chain, c, avg, lo, hi, npr in stats:
        print(f"  {chain}: {c} butiker, index snitt {avg} (spann {lo}-{hi}), ~{npr} varor/butik")
    print("KLART.")


if __name__ == "__main__":
    main()
