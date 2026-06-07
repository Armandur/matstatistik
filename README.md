# Matstatistik

Statistik- och analysapp ovanpå [matbutiker](../matbutiker)-datan. Visualiserar svensk
dagligvarudata: prisjämförelse mellan kedjor, sortiment, ursprung och (planerat) geografiska
mönster och prisutveckling över tid.

Appen är **helt fristående** från matbutiker - den delar bara **Postgres (read-only)**. Den
skriver aldrig till matbutikers tabeller och anropar aldrig matbutikers API. Tunga aggregat går
direkt mot Postgres (se [STATS.md i matbutiker](../matbutiker/STATS.md) för bakgrund och hårda
begränsningar).

## Första analysen: prisjämförelse mellan kedjor

Tvärsnitt ur katalogdatan (ej tidsserie - historiken är än så länge bara några dagar):

- **Kedjeöversikt** - antal katalogvaror per kedja, snittpris, hur många som matchar en annan kedja.
- **Vem är billigast** - andel matchade varor (samma EAN i >= 2 kedjor) där varje kedja har lägst pris,
  plus parvisa tvekamper (hur ofta A < B, snittskillnad).
- **Per kategori** - vilken kedja vinner flest matchade varor per kanonisk kategori + median-prisspann.
- **Matchade varor** - bläddringsbar lista: pris per kedja, billigast, prisspridning. Filtrera/sortera.

Samma EAN = samma fysiska vara, så råpriset är direkt jämförbart mellan kedjor. Grupper med
osannolikt pris-spann (max/min > 10x = källskräp) utesluts konsekvent ur all statistik.

## Köra lokalt

```bash
uv venv && uv pip install -e .
cp .env.example .env   # fyll i DATABASE_URL (read-only matstat-roll, se nedan)
.venv/bin/python -m uvicorn app.main:app --host 0.0.0.0 --port 8800
```

Nås på `ubuntu-ai:8800`. Servern förvärmer ett katalog-snapshot i minnet vid uppstart
(~10 s, ~180k varor; cachas och laddas om enligt `CATALOG_TTL_SECONDS`).

## Read-only Postgres-roll

Appen kör som rollen `matstat` som bara har `SELECT`. Skapa den en gång (som superuser/`fyndkartan`):

```sql
CREATE ROLE matstat LOGIN PASSWORD '<välj>';
GRANT CONNECT ON DATABASE fyndkartan TO matstat;
GRANT USAGE ON SCHEMA public TO matstat;
GRANT SELECT ON ALL TABLES IN SCHEMA public TO matstat;
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT ON TABLES TO matstat;
```

Lösenordet ligger i `.env` (incheckas inte). Verifierat read-only: `CREATE TABLE`/`UPDATE` nekas.

## Geo-lager (PostGIS)

Geo-/kartlagret ligger i schemat `matstat` (PostGIS), separat från matbutikers `public`. Ingestion
körs som **skrivande roll** (`MATSTAT_WRITE_DSN` i `.env`, t.ex. `fyndkartan`), inte den read-only
app-rollen:

```bash
uv sync --group ingest                     # engångs: geopandas + Excel-läsare (bara för ingestion)
.venv/bin/python -m scripts.ingest_geo     # geometri: län/kommun/tätort/småort/DeSO/RegSO + store_geo
.venv/bin/python -m scripts.ingest_kommun  # kommun_klass (klassificeringar; kräver ingest_geo först)
.venv/bin/python -m scripts.ingest_socioek # deso_stat (socioekonomi; kräver ingest_geo först)
```

`ingest_geo` laddar län (21) + kommun (290, okfse) + tätort (2017) + småort (3097) + RegSO (3363) +
DeSO (6160, SCB öppna geodata, reprojicerad till 4326) och beräknar `matstat.store_geo` (kommun/län/
tätort/småort/DeSO/RegSO + härledd urbanitetsklass per butik). `ingest_kommun` bygger
`matstat.kommun_klass` (290): folkmängd (PXWeb), täthet, kommuntyp, SKR-grupp, FA-region,
storstadsområde (join på kommunkod). `ingest_socioek` bygger `matstat.deso_stat` (ekonomisk standard
per DeSO, join på deso_kod). Alla idempotenta. Plan och fler datakällor: se `GEO-PLAN.md`.

## Status

Steg 1 (prisjämförelse) byggt. Planerat: private label vs branded, ursprung/svenskandel,
sortimentsbredd, geo/SCB-lager (karta), och tidsserier när historiken vuxit. Se `ROADMAP.md`.
