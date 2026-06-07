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

# De sex kedjorna + visningsnamn/färg (matchar matbutikers paletter löst).
CHAINS = {
    "ica": {"label": "ICA", "color": "#e3000b"},
    "coop": {"label": "Coop", "color": "#00a13a"},
    "willys": {"label": "Willys", "color": "#e2001a"},
    "hemkop": {"label": "Hemköp", "color": "#d6121f"},
    "citygross": {"label": "City Gross", "color": "#0a4f9e"},
    "lidl": {"label": "Lidl", "color": "#0050aa"},
}

# Pris är butiksspecifikt (en fast butik i katalogen) för ICA/Coop, nationellt för
# Willys/Hemköp/City Gross. Lidl saknar katalogpris. Se STATS.md "Coop OCH ICA: pris...".
PRICED_CHAINS = ("ica", "coop", "willys", "hemkop", "citygross")
