"""Postgres-anslutning (read-only matstat-roll). Tunn helper ovanpå SQLAlchemy Core.

Appen SKRIVER ALDRIG till matbutikers tabeller - rollen saknar dessutom rättigheten.
Behöver appen egna tabeller (SCB-enrichment m.m.) ska de ligga i en separat databas
eller eget schema, inte här."""
from sqlalchemy import create_engine, text

from .config import DATABASE_URL

# pool_pre_ping: dev-PG kan ha stängt en idle-anslutning mellan sidladdningar.
engine = create_engine(DATABASE_URL, pool_pre_ping=True, future=True)


def query(sql, params=None):
    """Kör en SELECT, returnerar lista av rader (mappning-access: r['kol'])."""
    with engine.connect() as conn:
        return conn.execute(text(sql), params or {}).mappings().all()


def scalar(sql, params=None):
    with engine.connect() as conn:
        return conn.execute(text(sql), params or {}).scalar()
