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

## Nästa (tvärsnitt, signal direkt - ingen historik krävs)

- ~~Jämförpris-anomalier (samma EAN)~~ - UTGÅR: för samma EAN är förpackningen identisk, så
  jämförpris-spridningen är proportionell mot råpris-spridningen som redan visas i "Matchade varor".
  En meningsfull variant kräver matchning av OLIKA EAN (substitut) eller outlier-detektion inom
  kategori - större jobb, ej prioriterat.

## Senare

- **Geo / SCB-lager (karta)** - butik -> tätort/kommun/län/urbanitet via point-in-polygon (shapely +
  GeoJSON, eller PostGIS *efter att ha frågat Rasmus*). Egen `store_geo`-tabell i EGEN db/schema,
  joinad mot matbutikers `stores.lat/lng`. Leaflet-karta. "Är landsbygdsbutiker dyrare?", prisspridning
  per region, kedjornas täckning.
- **Tidsserier (när historiken vuxit)** - prisutveckling/inflation per kategori/kedja ur
  `catalog_price_observations` (append-on-change -> window/LAG, fyll luckor). Shrinkflation (jämförpris
  upp men styckpris stilla). Matpris-index över en kurerad varukorg över tid. **Vänta** - 2026-06-07
  fanns bara ~4 dagars historik, blir platt.
- **Erbjudande-intensitet** - rea-frekvens/snittbesparing/djup per kedja ur `offer_observations`.
- **Medlemspris-effekt** - klubbpris-rabatt per kedja (`member_price`/`savings` i offers).

## Tekniska noter / framtida förbättringar

- **Representativt ICA/Coop-pris** är just nu **snitt** över butiker. Median vore robustare mot
  butiks-outliers men dyrare (percentile_cont över 20M rader). Överväg materialiserad vy om det blir
  en flaskhals - men det kräver skrivrättighet -> fråga Rasmus (STATS.md punkt 4).
- **Stats-cache:** katalog-snapshotet laddas om var `CATALOG_TTL_SECONDS`. Vid fler tunga vyer,
  överväg materialiserade resultat i en egen db/schema istället för in-memory.
- **Metabase/Grafana** mot read-only-rollen är fortfarande ett bra komplement för utforskande analys
  innan en vy byggs egen.
