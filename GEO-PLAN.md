# GEO-PLAN - PostGIS + SCB (geo-lagret)

Plan för geo-/kartlagret. Beslutat 2026-06-07: **PostGIS på matbutikers DB** (användarens val),
byggt via **dump -> restore i en ny container** (säkrast, ingen musl->glibc-kollationsrisk).

## Blockare just nu: disk

VM-disken var 93 % full (3,8 GB ledigt) 2026-06-07; en säker dump/restore behöver ~12-15 GB ledigt
för den nya volymen. **Väntar på att Rasmus utökar VM-disken** (växer `vda` på Unraid-hosten).

### Disk-layout (för resize)

Virtuell disk `vda` (60 GB) -> `vda3` -> LVM `ubuntu-vg/ubuntu-lv` (ext4, `/`). Allt är allokerat ut
till `/`. Efter att den virtuella disken växts på hosten (rekommendation: +30 GB -> 90 GB):

```bash
sudo growpart /dev/vda 3
sudo pvresize /dev/vda3
sudo lvextend -l +100%FREE /dev/ubuntu-vg/ubuntu-lv
sudo resize2fs /dev/ubuntu-vg/ubuntu-lv
df -h /                     # verifiera ~30 GB ledigt
```

## Fas 1: PostGIS-migrering (dump -> restore)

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
