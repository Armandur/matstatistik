"""Konfiguration: env + konstanter. Appen läser BARA Postgres read-only (matstat-rollen)."""
import os
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")

DATABASE_URL = os.getenv(
    "DATABASE_URL",
    "postgresql+psycopg://matstat:CHANGE_ME@localhost:5433/fyndkartan",
)
PORT = int(os.getenv("PORT", "8800"))

# Hur länge katalog-snapshotet cachas i minnet innan det laddas om ur PG.
# Datan är ett snapshot som ändras långsamt (crawl), så en lång TTL räcker.
CATALOG_TTL_SECONDS = int(os.getenv("CATALOG_TTL_SECONDS", "1800"))

# De sex kedjorna + visningsnamn/färg. Färgerna SPEGLAR matbutikers kanoniska palett
# (web/admin.js CHAIN_COLOR) så kedjorna har samma färg i båda apparna. Distinkta nyanser
# (Willys mörkröd, Hemköp orange, City Gross lila) - inte tre snarlika rödtoner - så linjerna
# i trend-diagrammen går att skilja åt.
CHAINS = {
    "ica": {"label": "ICA", "color": "#e3000b"},
    "coop": {"label": "Coop", "color": "#00a651"},
    "willys": {"label": "Willys", "color": "#b71c1c"},
    "hemkop": {"label": "Hemköp", "color": "#f57c00"},
    "citygross": {"label": "City Gross", "color": "#6a3d9a"},
    "lidl": {"label": "Lidl", "color": "#0050aa"},
}

# Pris är butiksspecifikt (en fast butik i katalogen) för ICA/Coop, nationellt för
# Willys/Hemköp/City Gross. Lidl saknar katalogpris. Se STATS.md "Coop OCH ICA: pris...".
PRICED_CHAINS = ("ica", "coop", "willys", "hemkop", "citygross")
