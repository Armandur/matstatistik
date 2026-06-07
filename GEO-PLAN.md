# GEO-PLAN - PostGIS + SCB (geo-lagret)

Plan för geo-/kartlagret. Beslutat 2026-06-07: **PostGIS på matbutikers DB** (användarens val),
byggt via **dump -> restore i en ny container** (säkrast, ingen musl->glibc-kollationsrisk).

## Status

- **Fas 1 (PostGIS-migrering): KLAR 2026-06-07.** Disk utökad (194 GB, 137 GB ledigt). Migrerat
  `postgres:16-alpine` (musl, 16.14) -> `postgis/postgis:16-3.5` (glibc, 16.9) via dump/restore.
  Alla 34 app-tabeller + sekvenser verifierade identiska, PostGIS 3.5 aktivt, matstat read-only OK.
- **Fas 2 (SCB-ingestion): KLAR (bred) 2026-06-07.** Två idempotenta scripts:
  - `scripts/ingest_geo.py` - geometri: län (21), kommun (290, okfse), tätort (2017) + småort
    (3097, SCB öppna geodata) -> `matstat.store_geo` via PIP mot kommun/tätort/småort (2720 butiker,
    härledd urbanitetsklass: Storstad/Större stad/Stad/Mindre tätort/Småort/Landsbygd).
  - `scripts/ingest_kommun.py` - kommun-klassificeringar -> `matstat.kommun_klass` (290): folkmängd
    (SCB PXWeb), areal/täthet, Tillväxtverket kommuntyp (3+6-klass), SKR kommungrupp (9+3),
    SCB FA-region (FA25), SCB storstadsområde (Stor-Sthlm/Gbg/Malmö = 26/13/12). Joinas på kommunkod.
  - DeSO 2025 (6160) + RegSO 2025 (3363) geometri laddas i ingest_geo (store_geo får deso_kod/
    regso_kod, 0 utan träff). `scripts/ingest_socioek.py` -> `matstat.deso_stat` (ekonomisk standard
    per DeSO, SCB HE0110I, 0 % suppression). Joinas på deso_kod -> "pris vs låginkomstområde".
- **Fas 3 (analys + karta): KLAR 2026-06-07 (webbläsarbekräftad).** Geo-flik: per-butik-prisindex
  per urbanitet/format/kommuntyp/storstad/län (ICA/Coop), pris vs ekonomisk standard, tillgång (alla
  kedjor: kedje-mix, avstånd till discounter, butikstäthet, lågpris vs deprivation), Leaflet-karta
  med färgläge + choropleth (län/kommun × prisindex/täthet). Se Fas 3 nedan.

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

Tabeller i `matstat`-schemat (ej matbutikers `public`). Skrivs av `scripts/ingest_geo.py` som kör
som **skrivande roll** (fyndkartan, `MATSTAT_WRITE_DSN` i .env) - matstat-rollen är read-only.

- `matstat.lan` (21), `matstat.kommun` (290) - **KLART.** Administrativa gränser från
  okfse/sweden-geojson (Polygon/MultiPolygon -> `ST_Multi(ST_SetSRID(...,4326))`). Join län<->kommun
  på zero-paddad länskod. GiST-index på kommun.geom.
- `matstat.store_geo` - **KLART (kommun/län).** Per (chain, store_id) point-in-polygon
  (`ST_Contains`, lng FÖRST i `ST_MakePoint`) ur `public.stores`. DISTINCT ON skyddar mot
  dubbelträff på kommungräns. LEFT JOIN -> 2720 rader, 2 utan kommun (gränsfall). Tätort-kolumnerna
  (`tatort_namn`, `folkmangd`, `urbanitetsklass`) finns men är NULL - backfillas nedan.
- `matstat.tatort` (2017) - **KLART.** SCB:s öppna geodata (CC0) via geoserver-WFS som GeoPackage,
  native SWEREF99 (EPSG:3006), reprojiceras till 4326 med geopandas (`uv sync --group ingest`;
  vald väg (b)). Attribut: `folkmangd` (SCB `bef`), `area_ha`, kommun/län-kod. GiST-index. Not:
  samma WFS kan även ge GeoJSON i 4326 (`srsName=EPSG:4326`) -> geopandas inte strikt nödvändigt,
  men gpkg = alla features i en fil (ingen WFS-paging) + återanvändbart för DeSO/RegSO.
- `store_geo` tätort-kolumner fylls i **samma** ingest-körning (LATERAL-PIP mot tatort), INTE en
  separat `UPDATE` (den skrivs över av nästa full-refresh).
- **urbanitetsklass** är en HÄRLEDD bucketing ur tätortens folkmängd, inte en officiell SCB-klass:
  Storstad (>=200k = Sthlm/Gbg/Malmö) / Större stad (50-200k) / Stad (10-50k) / Mindre tätort
  (200-10k) / Småort (utanför tätort men i småort) / Landsbygd (ingetdera). Fördelning butiker:
  1003/593/529/452/54/89.
- **Tätort spänner kommuner.** Storstadstätorterna täcker flera kommuner men har EN tilldelad
  `kommun` i SCB-datan. Därför: `store_geo.kommunkod` kommer alltid från kommun-PIP (okfse),
  `tatort` ger urban kontext. (Korsvalidering okfse-kommun vs SCB-tätortkommun: 92,8% - resten är
  just storstads-förorter, korrekt i båda.)

### SCB-datakatalog

Allt under CC0 via SCB:s geoserver-WFS (`https://geodata.scb.se/geoserver/stat/wfs`, GeoJSON i 4326
med `srsName=EPSG:4326` eller GeoPackage), SCB PXWeb-API, eller nedladdade Excel-filer (cachas i
`tmp/geo_cache/`). Kommunkod normaliseras till 4-siffrig nollutfylld sträng från alla källor.

**Ingestat (Fas 2):**
- **Smaorter_2023** (3097) - matstat.smaort. Förfinar Landsbygd -> Småort/ren landsbygd.
- **Tillväxtverket kommuntyp 2026** (`KommuntyperStadLand_2026.xlsx`) - 3- och 6-klass stad/land.
- **SCB storstadsområden** (`storstadsomr.xls`, 2005 års indelning, 3-block-layout).
- **SCB FA-regioner** (`fa-regioner-2025-ar-indelning.xlsx`, FA25).
- **SKR kommungruppsindelning 2023** (`kommungruppsindelning-2023.xlsx`, 9+3 grupper).
- **SCB PXWeb** (`BE0101A/BefolkningNy`) - kommun-folkmängd senaste år (utelämnade dimensioner
  aggregeras av API:t -> alla 290 i ett anrop). Täthet beräknas ur kommun-areal (geometri, 3006).

**Ingestat (Fas 2, socioekonomi-enheten):**
- **DeSO_2025** (6160, koder) + **RegSO_2025** (3363, namngivna) - matstat.deso / matstat.regso,
  geometri via WFS-gpkg (native 3006 -> 4326). store_geo-PIP ger deso_kod/regso_kod (0 utan träff -
  SCB-tiling täcker hela landet, även de 2 butiker som okfse-kommun missar).
- **SCB HE0110I/Tab4InkDesoRegso** -> matstat.deso_stat: ekonomisk standard per DeSO (% låg/hög,
  antal personer), senaste år. DeSO-koder i SSD har suffix `_DeSO2025` (måste filtreras, annars dras
  2018-data på 2025-geometri). 0 % suppression vid DeSO. Joinas på deso_kod.

SEMANTIK-FALLGROP: låg ekonomisk standard != fattigdom i student-DeSO (studenter = låginkomst, t.ex.
en Uppsala-DeSO på 87 %). "Pris vs låginkomstområde" blandar då studenttäta och genuint utsatta
områden. Fas 3: åldersfiltrera (Alder 20-64) eller flagga små DeSO med hög andel.

**Återstår som kandidater (mekaniskt, samma DeSO/RegSO-familj - offereras vid behov):**
- **Utbildningsnivå** per DeSO/RegSO (SCB UF0506/UtbSUNBefDesoRegso) - identisk join som deso_stat.
- **Djupare PXWeb-uttag** - fler inkomst-/demografivariabler per kommun/DeSO/RegSO.

## Fas 3: Analys + karta - KLAR 2026-06-07 (webbläsarbekräftad)

Geo-flik (`app/analysis/geo.py` + `/api/geo/*` + Leaflet i index.html). Läser matstat-tabellerna
direkt (små+indexerade, ej in-memory). `scripts/ingest_price_index.py` materialiserar
`matstat.store_price_index` (per-butik-prisindex ICA/Coop, median butikspris/kedjesnitt per vara,
~85 s, joinas på (chain, store_id)).

PRIS (ICA/Coop):
- **Per-butik-prisindex per urbanitet** - ICA U-form (dyrast storstad ~103 + landsbygd ~103,
  billigast mellanstad ~98).
- **per butiksformat** - Maxi 93 / Kvantum 96 / Supermarket 100 / Nära 103 (förklarar U-formen).
- **per kommuntyp** (Tillväxtverket) **/ storstadsområde / län** (dyrast län överst).
- **vs ekonomisk standard** (deso_stat, per kedja) - i princip platt.

TILLGÅNG (alla kedjor - opåverkat av Coops e-handelsurval):
- **Kedje-/format-mix per urbanitet** - glesbygd = nästan inga discounters (Landsbygd 4 av 89).
- **Avstånd till närmaste Lidl/Willys** (KNN, geog-kolumn) - Mindre tätort 30% inom 5km/median 11km
  vs stad 100%/1km.
- **Butikstäthet per kommuntyp** - glesbygd har FLER butiker/capita (9,3 vs 1,9 per 10k).
- **Lågpris-andel per deprivation** - stiger med deprivation (16% rikast -> ~40% utsatta).

KARTA: alla 2720 butiker (färg per kedja ELLER prisläge), popup, + choropleth (Områdeslager):
län/kommun × ICA-prisindex (divergerande grön-röd kring 100) eller kommun-butikstäthet
(5 kvantil-klasser, robust mot små-kommun-outliers). Choro i egen pane under markörerna (klickbara).

**TVÅ urvalsförbehåll i geo-prisdatan (UI flaggar dem):**
- Per-butik-pris bara ICA/Coop. De nationella kedjorna har samma pris överallt (geografisk
  priseffekt = tillgång, fångas i täcknings-vyn).
- **Coop = bara e-handelsbutiker** (214/722). Små landsbygds-Coop utan e-handel saknas i
  catalog_store_prices -> Coops glesbygdssiffror tunna OCH systematiskt skeva. ICA ~full täckning.
  (Rasmus 2026-06-07.) Täcknings-vyn använder ALLA butiker (public.stores) -> opåverkad.

Pris-index är materialiserat (= senaste script-körning, inte live katalog-TTL); `updated` visas i UI.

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
