# ROADMAP - matstatistik

## Byggt

- **Skelett:** FastAPI + Jinja + vanilla JS, read-only Postgres (matstat-roll), katalog-snapshot
  i minnet med cross-chain EAN-index.
- **Steg 1 - Prisjämförelse mellan kedjor** (tvärsnitt): kedjeöversikt, "vem är billigast"
  (vinstandel + parvisa tvekamper), per-kategori-vinnare + median-prisspann, bläddringsbar lista
  över matchade varor med pris per kedja och prisspridning.

## Nästa (tvärsnitt, signal direkt - ingen historik krävs)

- **Private label vs branded** - prisgap mellan egna märkesvaror och branded per kategori/kedja.
  Egna märken matchar inte cross-chain (kedjeinterna EAN); använd `product_matches` (manuella
  paringar) + `private_brands` för private-label-detektion.
- **Ursprung / svenskandel** - andel svenskt per kedja/kategori ur `catalog_products.origin`
  (+ `ean_cache` för Axfood). Kräver landnormalisering (kopiera `api/countries` eller babel direkt).
- **Sortimentsbredd/täckning** - antal distinkta varor per kedja per kategori; vem har bredast utbud,
  vilka luckor.
- **Jämförpris-anomalier** - samma EAN, stor skillnad i `comparison_value` (kr/kg|l|st).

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
