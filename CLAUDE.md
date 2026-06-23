# CLAUDE.md - matstatistik

Kodbasöversikt för utveckling. Statistik-/analysapp ovanpå [matbutiker](../matbutiker)-datan.
Läs `../matbutiker/STATS.md` först (bakgrund, datamodell, semantik-fallgropar, hårda begränsningar)
och `../matbutiker/CLAUDE.md` för datakälle-fakta.

## Hårda begränsningar (från STATS.md)

1. **Eget repo, max separation.** Delar bara Postgres (read-only) med matbutiker.
2. **Peta inte på matbutiker-API:t.** Inga ändringar i matbutikers `api/`, inga nya endpoints där.
3. **Skriv aldrig till databasen.** Rollen `matstat` har bara SELECT. Egna tabeller (SCB m.m.) ska
   ligga i en separat databas/eget schema, aldrig i matbutikers `public`.
4. **Behov av att ändra matbutiker** (kolumn/endpoint/PostGIS-extension) -> **fråga Rasmus först**.

## Stack

- **Backend:** Python 3.12 + FastAPI (uvicorn). SQLAlchemy Core mot Postgres (read-only), `psycopg`.
- **Frontend:** vanilla JS + HTML + CSS, ingen bundler. Statisk `app/static/` + Jinja2-skal.
- **Körning (dev) - Claude startar och startar om servrarna själv** (inte användaren):
  - matstatistik: `.venv/bin/python -m uvicorn app.main:app --host 0.0.0.0 --port 8800 > dev.log 2>&1`
    (bakgrund). Förvärmer katalog-snapshotet i lifespan (~10-30 s). Nås på `ubuntu-ai:8800`.
  - matbutiker (datakälla-appen): `cd ~/workspace/matbutiker && .venv/bin/python -m uvicorn
    api.main:app --host 0.0.0.0 --port 8700 > dev.log 2>&1` (notera `api.main`, ingen `.env` krävs).
  - Kör utan `--reload` -> efter Python-ändring: `pkill -f "uvicorn app.main"` och starta om
    (statiska filer/Jinja serveras färskt, så frontend-ändringar kräver bara webbläsar-reload).
    Verifiera via `curl -s localhost:8800/healthz` + kontrollera `dev.log`.
- **Ingen Gemini-delegering** (samma som matbutiker): Claude gör alla ändringar direkt.

## Filstruktur

```
app/
  main.py            # FastAPI-app, lifespan (load_maps + catalog.warm), routes (/ + /api/*)
  config.py          # env (DATABASE_URL, PORT, CATALOG_TTL_SECONDS), CHAINS-metadata, PRICED_CHAINS
  db.py              # SQLAlchemy-engine (read-only matstat-roll), query()/scalar()
  normalize.py       # EAN/enhet (kopierat från matbutikers api/matching), kategori-/tillverkar-
                     #   normalisering (logik kopierad, MAP läses ur PG: category_map/manufacturer_map).
                     #   category_for (offer-data) + category_for_catalog (katalog-data: nav-fallback till
                     #   chain_key '<chain>_nav' när standard ger 'ovrigt' - Coop/ICA-katalog lagrar nav-
                     #   departement; icke-invasivt, ändrar inte category_for/befintliga vyer)
  analysis/
    catalog.py       # katalog-snapshot i minnet (TTL-cache) + cross-chain EAN-index. Rättvist
                     #   representativt pris: ICA/Coop = snitt över butiker (catalog_store_prices),
                     #   Axfood/CG = nationellt (catalog_products.price). Prisgolv 1 kr (källskräp).
    price_compare.py # tvärsnitts-analys: chain_summary, head_to_head, category_comparison,
                     #   matched_products. _PLAUSIBLE_RATIO=10 utesluter junk-spann konsekvent.
    offers.py        # erbjudande-intensitet (tvärsnitt, direkt mot PG ur offers ~387k): per kedja
                     #   erbjudanden/butik + medlemspris-andel + median-rabattdjup (savings/(price+savings),
                     #   multibuy-säkert; Coop kodar rabatt som medlemspris -> djup saknas där) + per-kategori.
    dispersion.py    # per-butik prisspridning ICA/Coop (catalog_store_prices). MÅTT = CV (stddev/mean),
                     #   inte (max-min)/min (extremvärdes-statistik som växer med butiksantal + fångar ICA-
                     #   viktvaror). Egen TTL-cache (~20s, LAZY warm vid 1:a request, ej lifespan). Junk-
                     #   filter max/min<=10 i SQL; topp-lista capad max/min<=3 (verklig butiksskillnad).
    timeseries.py    # omprissättning/största rörelser (catalog_price_observations, LAG). NATIONELLA kedjor
                     #   endast (ICA/Coop = crawl-kadens-brus). EJ inflation - ~10 dagars historik + baslinje-
                     #   artefakt -> ärligt etiketterat som reprissättnings-aktivitet tills historiken vuxit.
    trends.py        # tidsserie-vyer (pris ÖVER TID, Chart.js i frontend): product_series (en varas pris dag
                     #   för dag, en linje/kedja, alla kedjor; axel ur varans egna datum - EJ _window: min/max
                     #   (observed_at) är 7s full scan på otext-indexerad kolumn, men idx_cpo_ean ~20ms),
                     #   price_index (medel-index OMPRISSATTA varor/kedja, national; platta varor exkluderas
                     #   annars fryser index på 100), repricing_activity (ändringar/dag), category_heatmap
                     #   (medel-rörelse bland varor som faktiskt ändrades/dag, national). De tre national-vyerna
                     #   delar EN cachad pull (_get_national, lås+TTL; chain IN national = full scan, warm:as i
                     #   lifespan). Forward-fill -> trappstegslinjer; ICA-linje kapas vid sista obs (crawl stannade).
    geo.py           # Fas 3 geo-analys: läser matstat-tabellerna DIREKT (små+indexerade, ej in-memory).
                     #   price_by_urbanitet (ICA/Coop per-butik-index), chain_presence (kedje/format-
                     #   tillgång alla kedjor), price_vs_socioek (deso_stat), map_points (Leaflet).
  templates/index.html
  static/app.js style.css
scripts/                 # Geo-ingestion (Fas 2). Kör som SKRIVANDE roll (MATSTAT_WRITE_DSN,
                       #   fyndkartan) mot schemat matstat - aldrig public. `uv sync --group ingest`
                       #   (engångs, geopandas+openpyxl utanför app-runtime) först.
  ingest_geo.py        #   Geometri: län/kommun (okfse-GeoJSON) + tätort/småort + RegSO/DeSO 2025
                       #   (SCB-gpkg, reprojicerad 3006->4326). Materialiserar matstat.store_geo (PIP
                       #   kommun/tätort/småort/DeSO/RegSO, härledd urbanitetsklass). Idempotent.
  ingest_kommun.py     #   Kommun-klassificeringar -> matstat.kommun_klass (290): folkmängd (PXWeb),
                       #   täthet, Tillväxtverket kommuntyp, SKR-grupp, FA-region, storstadsområde.
                       #   Kräver att ingest_geo körts först (läser matstat.kommun). Joinas på kommunkod.
  ingest_socioek.py    #   Socioekonomi -> matstat.deso_stat: ekonomisk standard per DeSO (SCB
                       #   HE0110I, % låg/hög, antal). Kräver ingest_geo (läser matstat.deso).
                       #   Joinas på deso_kod -> "pris vs låginkomstområde".
```

## Designbeslut

- **Frikopplad normalisering (STATS.md "väg b").** Istället för att importera matbutikers `api/`-paket
  läser `normalize.py` mappnings-tabellerna direkt ur PG och kopierar de små rena funktionerna
  (`normalize_ean`, `norm_unit`). Maximal separation; kanonisk derivering är något enklare än
  matbutikers (ingen majoritetsröstning) men räcker för aggregat. Uppdateras maparna i matbutiker
  slår de igenom här vid nästa `load_maps()` (uppstart).
- **Katalog-snapshot i minnet.** `catalog.py` laddar `catalog_products` (~190k) EN gång, normaliserar
  och bygger ett cross-chain EAN-index `{ean: {chain: row}}`. All analys går mot detta, inte mot PG
  per request. TTL-cache (`CATALOG_TTL_SECONDS`, default 1800 s). `warm()` i lifespan.
- **Rättvist pris per kedja.** ICA/Coop:s `catalog_products.price` är glest (en fast butik); det
  riktiga per-butik-priset finns i `catalog_store_prices`. Vi tar **snittet över butiker** (rättvist
  nationellt representativt; `price_min` vore "billigaste butik" -> skevt). Axfood/CG = nationellt pris
  rakt av. ~8 s aggregering över ~20M rader vid varje cache-laddning.
- **Samma EAN = direkt jämförbart råpris.** Till skillnad från erbjudanden (multibuy) är samma EAN
  samma vara -> `price` jämförs rakt. Junk-spann (max/min > 10x = grossist-/felpris) utesluts.
- **Rank-baserade headline-tal är robusta** mot pris-outliers (vinst = vem är billigast); bara
  magnitud-vyer (spridning, median-gap) känner av extremvärden, därför plausibilitets-gallret.
- **Geo-lager: två roller, en DB.** Appen läser allt (inkl. `matstat.*`) som read-only matstat-rollen.
  Ingestion (`scripts/`) är en separat admin-väg som skriver med fyndkartan-DSN (`MATSTAT_WRITE_DSN`)
  och rör BARA schemat `matstat` (PostGIS), aldrig matbutikers `public`. store_geo är materialiserad
  (point-in-polygon vid ingestion, inte per request). geopandas ligger i en egen uv-grupp (`ingest`)
  utanför app-runtime/Docker - bara ingestion behöver den. `urbanitetsklass` är en härledd heuristik
  (tätortens folkmängd), inte officiell SCB-klass. Geometri-PIP (store_geo) och kommun-klassificering
  (kommun_klass) är två separata idempotenta scripts; kommun_klass joinas mot store_geo på kommunkod
  i appen (denormaliseras INTE in i store_geo). Se `GEO-PLAN.md` (inkl. SCB-datakatalog).

## Vanliga ändringar

- **Ny analys-vy:** lägg en funktion i `app/analysis/<modul>.py` ovanpå `catalog.get_ean_index()`/
  `get_products()`, exponera som `/api/<namn>` i `main.py`, rendera i `static/app.js` + `index.html`.
- **Verifiera efter ändring:** `.venv/bin/python -c "from app.main import app; print('OK')"`, starta om
  servern, kontrollera `dev.log`. Frontend: testa i webbläsare (obscura blockerar localhost/privat-IP).
