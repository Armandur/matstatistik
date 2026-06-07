# GEO-PLAN - PostGIS + SCB (geo-lagret)

Plan för geo-/kartlagret. Beslutat 2026-06-07: **PostGIS på matbutikers DB** (användarens val),
byggt via **dump -> restore i en ny container** (säkrast, ingen musl->glibc-kollationsrisk).

## Status

- **Fas 1 (PostGIS-migrering): KLAR 2026-06-07.** Disk utökad (194 GB, 137 GB ledigt). Migrerat
  `postgres:16-alpine` (musl, 16.14) -> `postgis/postgis:16-3.5` (glibc, 16.9) via dump/restore.
  Alla 34 app-tabeller + sekvenser verifierade identiska, PostGIS 3.5 aktivt, matstat read-only OK.
- **Fas 2 (SCB-ingestion): ej påbörjad.**
- **Fas 3 (analys + karta): ej påbörjad.**

### Rollback-artefakter (behåll tills allt körts grönt ett tag)

- Gammal container: `matbutiker-pg-old` (stoppad) + volym `matbutiker_pgdev` (orörd). Rulla tillbaka:
  stoppa nya `matbutiker-pg-dev`, döp om gamla tillbaka, starta den.
- Ny volym (i drift): `matbutiker_pgdev_gis`.
- Off-volym-dump: `/mnt/vmworkspace/backup/fyndkartan_20260607.dump` (619 MB, host-storage).

Städa när tryggt: `docker rm matbutiker-pg-old && docker volume rm matbutiker_pgdev`.

## Fas 1: PostGIS-migrering (dump -> restore) - UTFÖRT

PG-containern `matbutiker-pg-dev` (manuell `docker run`, image `postgres:16-alpine`, volym
`matbutiker_pgdev`, port 5433->5432, env user/pw/db = fyndkartan). Data = 12 GB, **observationer
ej återskapbara** (catalog_price_observations 20M, offer_observations 395k - se STATS.md).

1. Dumpa som backup till host-storage (24 TB, ej lokal disk):
   `docker exec matbutiker-pg-dev pg_dump -Fc -U fyndkartan fyndkartan > /mnt/vmworkspace/backup/fyndkartan_<datum>.dump`
2. **Stoppa matbutikers app** (dev-server 8700, så inga writes mitt i migreringen).
3. Starta NY container `postgis/postgis:16-3.5`, NY volym, temp-port 5434, samma env.
4. `pg_restore` dumpen in i den; `CREATE EXTENSION postgis;`.
5. **Verifiera**: radantal matchar (catalog_price_observations, offer_observations,
   catalog_store_prices, stores), `SELECT postgis_version();`.
6. Cutover: stoppa gamla containern (BEHÅLL dess volym som rollback), starta nya på **5433** som
   `matbutiker-pg-dev`. Connection strings (matbutiker + matstat) oförändrade.
7. Återskapa `matstat`-rollen (read-only) - överlever inte den nya datadiren. SQL i README.
8. Skapa schema `matstat` för geo-tabeller; grant SELECT till matstat-rollen.

## Fas 2: SCB-ingestion (icke-destruktiv)

Tabeller i `matstat`-schemat (ej matbutikers `public`):
- `matstat.lan`, `matstat.kommun` - administrativa gränser (GeoJSON -> PostGIS geometry).
  Källa: SCB/Lantmäteriet, eller GitHub-GeoJSON (verifierat nåbart). SRID 4326.
- `matstat.tatort` - tätortsavgränsning + folkmängd (SCB) -> urbanitetsklass.
- `matstat.store_geo` - per (chain, store_id): point-in-polygon mot ovan (ST_Contains) ur
  `public.stores` lat/lng -> kommun/län/tätort + urbanitetsklass + folkmängd. Materialiserad.

## Fas 3: Analys + karta

- Geo-queries: prisnivå per län/kommun/urbanitet (join store_geo mot per-butik-prisindex),
  butikstäckning per region, "är landsbygdsbutiker dyrare?".
- Leaflet-karta (CDN, som matbutikers kart-app): butiker färgade per kedja / per prisnivå.

## Noterat

- musl->glibc: dump/restore bygger om index nativt under glibc -> ingen kollationsmismatch, ingen
  REINDEX. (In-place-swap undveks just pga den risken + att observationerna ej är återskapbara.)
- Per-butik-prisindex (pris/produkt-snitt) över catalog_store_prices tog ~33 s i test - cacha/
  materialisera, kör inte per request.
- **Lärdomar från Fas 1-körningen:**
  - `postgis/postgis`-imagen aktiverar PostGIS i `POSTGRES_DB` redan vid initdb (postgis,
    postgis_topology, fuzzystrmatch, postgis_tiger_geocoder) -> inget separat `CREATE EXTENSION` behövs.
  - matstat-rollen skapades i nya containern **före** restore -> dumpens table-ACLs (GRANT SELECT
    TO matstat) applicerades automatiskt. Annars hade `--exit-on-error` haltat på okänd roll.
  - Image är PG 16.9, dumpen 16.14 (minor *nedåt* inom samma major). `-Fc` är logisk replay -> ren
    restore, tom stderr. OK inom major.
  - Kör `vacuumdb --analyze-only` efter restore: fräsch restore saknar planner-statistik -> annars
    patologiskt långsamma queries tills autovacuum hinner ikapp.
