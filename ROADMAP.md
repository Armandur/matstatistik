# ROADMAP - matstatistik

## Byggt

- **Skelett:** FastAPI + Jinja + vanilla JS, read-only Postgres (matstat-roll), katalog-snapshot
  i minnet med cross-chain EAN-index.
- **Steg 1 - Prisjämförelse mellan kedjor** (tvärsnitt): kedjeöversikt, "vem är billigast"
  (vinstandel + parvisa tvekamper), per-kategori-vinnare + median-prisspann, bläddringsbar lista
  över matchade varor med pris per kedja och prisspridning.
- **Sortimentsbredd** - distinkta EAN per kedja, andel unika (exklusiva) varor, kategori-matris.
- **Private label vs branded** - andel eget märke per kedja/kategori + median prisrabatt vs branded
  (jämförpris inom kategori+enhet-kohorter). PL-detektion: ICA via EAN-prefix 731869 (brand saknas
  i katalogen), övriga via `private_brands`. ICA/Coop-jämförpris hämtas som snitt ur
  `catalog_store_prices` (glest i `catalog_products`).

- **Ursprung / svenskandel** - svenskandel per kedja/kategori + topp-ursprungsländer. Origin ur
  `catalog_products.origin` (Axfood via `ean_cache`, code-join). Täckning visas (ICA bara ~8 %, tunt).
  Lättviktig landnormalisering (`.capitalize()`, svensk = "Sverige" i ursprungslistan), ingen babel.
- **Prisnivå-index** - hur mycket DYRARE än billigaste tillgängliga är varje kedja (median-index,
  100 = billigast i varan). Komplement till vinstandelen (magnitud vs frekvens). Per kedja + per kategori.
- **Flik-navigering** - panelerna är flikar (sticky nav), all data laddas upp front -> direkt växling.
- **Erbjudande-intensitet + medlemspris** (`offers.py`, flik "Erbjudanden") - tvärsnitt ur offers:
  erbjudanden/butik (normaliserat för butiksantal), medlemspris-andel per kedja (Coop 26 %, ICA 0 -
  ICA bär savings, Coop member_price), median-rabattdjup via savings/(price+savings) (ICA 25 %, Hemköp
  24 %, Willys 20 %, CG 15 %; Coop saknar savings -> djup "-"), per-kategori-fördelning + snittrabatt.
  Willys saknar kategori på erbjudanden -> exkluderas ur kategori-vyn (men ej per-kedje-talen).
- **Butiksspridning ICA/Coop** (`dispersion.py`, flik "Butiksspridning") - hur mycket samma vara varierar
  mellan kedjans butiker, möjliggjort av den fulla per-butik-crawlen. Mått = CV (median ICA ±7 %, Coop
  ±4 %), inte max/min-spann (extremvärdes-statistik + ICA-viktvaror). Fördelnings-hinkar, per kategori,
  topp-lista (verklig skillnad, max/min<=3). Tungt aggregat ~20s -> egen lazy TTL-cache.
- **Prisrörelser** (`timeseries.py`, flik "Prisrörelser") - omprissättnings-aktivitet + största rörelser,
  nationella kedjor (ICA/Coop = crawl-kadens-brus). EJ inflation - hårt flaggat (10 dagar + baslinje-
  artefakt; data övervägande sänkningar/volatila färskvaror). Ersätter inte "Tidsserier" nedan (riktig
  prisutveckling väntar fortfarande på historik), utan är den ärliga MVP:n med dagens data.
- **Geo / SCB-lager (karta)** - butiker lägesbestäms (PostGIS point-in-polygon) till kommun/län,
  tätort/småort, DeSO/RegSO via SCB:s öppna geodata. Geo-flik: per-butik-prisindex per urbanitet
  (ICA/Coop, U-form - dyrast i storstad + landsbygd, billigast i mellanstad), kedje-/format-tillgång
  per urbanitet (alla kedjor - glesbygden saknar discounters), prisläge vs områdets ekonomiska standard
  (deso_stat), Leaflet-karta. Datalagret byggs av `scripts/ingest_*.py` (se GEO-PLAN.md), allt i
  schemat `matstat` (PostGIS).

- **Trender** (`trends.py`, flik "Trender") - faktiska kurvor över tid: produkt-prisbana per kedja,
  prisindex för omprissatta varor (nationella kedjor, dag 0 = 100), reprissättnings-aktivitet per dag,
  kategori-heatmap. ICA/Coop är medvetet uteslutna ur index/aktivitet/heatmap (per-butik-kadens);
  produkt-prisbanan tar med dem, snittat över butiker.

## Nästa (tvärsnitt, signal direkt - ingen historik krävs)

- **Insikts-genomgång 2026-08-09** (backlog doc `01KZKCDC`, projekt matbutiker) - vad ~9 veckors
  historik låser upp, med mätt dataläge per kedja. Rangordnade kandidater: (1) verifierat rabattdjup
  (erbjudande x hyllpris - `offer_observations` mot `catalog_store_prices`/`ica_ecom_prices`, äkta
  per-butik för ICA/Coop, bara nationellt för Axfood/CG), (2) kampanjcykler ur enbart offers,
  (3) ta in ICA/Coop i tidsserierna (kräver aggregat per vara+dag före index, och ICA-serien måste
  börja 07-20 - hål 06-22..07-19), (4) geografisk prisutveckling, (5) shrinkflation som händelselista,
  (6) sortimentsomsättning ur `first_seen`/`last_seen`, (7) pris per näringsenhet (19% täckning,
  urvalsbias måste redovisas).
- ~~Jämförpris-anomalier (samma EAN)~~ - UTGÅR: för samma EAN är förpackningen identisk, så
  jämförpris-spridningen är proportionell mot råpris-spridningen som redan visas i "Matchade varor".
  En meningsfull variant kräver matchning av OLIKA EAN (substitut) eller outlier-detektion inom
  kategori - större jobb, ej prioriterat.

## Senare

- **Djupare SCB-lager (geo)** - bygger på Fas 2-datalagret, samma DeSO/RegSO-familj och join:
  - **Utbildningsnivå** per DeSO/RegSO (SCB UF0506/UtbSUNBefDesoRegso) - identisk join som deso_stat.
  - **Djupare PXWeb-uttag** - fler inkomst-/demografivariabler per kommun/DeSO/RegSO (ålder, härkomst,
    sysselsättning). Möjliggör t.ex. pris vs medelålder/barnfamiljer per område.
  - **Åldersfiltrerad ekonomisk standard** (Alder 20-64) för att undvika student-DeSO-fallgropen.
  - Mekaniskt, lågprioriterat (Rasmus 2026-06-07: "mest relevant med det vi har nu").
- **Riktig inflation (fortfarande INTE mogen 2026-08-09)** - prisutveckling per kategori/kedja som
  INDEX över tid (carry-forward av append-on-change-luckor), inte bara rörelse-räkning som dagens
  "Prisrörelser". Shrinkflation (jämförpris upp men styckpris stilla). Matpris-index över en kurerad
  varukorg över tid. **Vänta** - 2026-06-13 fanns ~10 dagars historik dominerad av onboardings-baslinjen;
  national-kedjorna har bara 1-3 % omprissatta varor -> en kurva blir platt/artefakt-tung. Bygg när det
  finns några veckor av steady-state-ändringar (ICA/Coop per-butik-crawlen schemalagd 2026-06-10).
  **Läget 2026-08-09:** fönstret är nu ~9 veckor, men ett inflationstal bär fortfarande inte - korgen
  i `price_index` innehåller bara varor som ÄNDRAT pris (selektionsbias nedåt), och ICA saknar
  observationer 06-22..07-19. Rörelse-vyerna är ärliga; kalla dem inte inflation.

## Tekniska noter / framtida förbättringar

- **Representativt ICA/Coop-pris** är just nu **snitt** över butiker. Median vore robustare mot
  butiks-outliers men dyrare (percentile_cont över 20M rader). Överväg materialiserad vy om det blir
  en flaskhals - men det kräver skrivrättighet -> fråga Rasmus (STATS.md punkt 4).
- **Stats-cache:** katalog-snapshotet laddas om var `CATALOG_TTL_SECONDS`. Vid fler tunga vyer,
  överväg materialiserade resultat i en egen db/schema istället för in-memory.
- **Metabase/Grafana** mot read-only-rollen är fortfarande ett bra komplement för utforskande analys
  innan en vy byggs egen.
