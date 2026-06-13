"""Normalisering: EAN, jämförenhet, kategori, tillverkare.

Frikopplat från matbutikers `api/`-paket (STATS.md "väg b"): de små rena funktionerna
(`normalize_ean`, `norm_unit`) är kopierade från `api/matching.py`, och kategori-/
tillverkar-mappningarna läses direkt ur PG-tabellerna `category_map`/`manufacturer_map`.
Kanonisk derivering är något enklare än matbutikers (ingen majoritetsröstning över kedjor)
men räcker för aggregat-statistik."""
import re

from .db import query

# --- EAN (kopierat från api/matching.normalize_ean) ---------------------------------


def normalize_ean(raw):
    """Giltig GTIN i kanonisk 13-form, annars None. Rejekta GS1 '2'-prefix (butiksintern
    viktvara) och ogiltiga längder; GTIN-14 med ledande 0 -> 13."""
    if raw is None:
        return None
    s = "".join(ch for ch in str(raw) if ch.isdigit())
    if len(s) == 14 and s[0] == "0":
        s = s[1:]
    if len(s) not in (8, 12, 13, 14):
        return None
    if s[0] == "2":
        return None
    return s


# --- jämförenhet (kopierat från api/matching._norm_unit) ----------------------------

_UNIT_CANON = {
    "l": "l", "liter": "l", "lit": "l",
    "kg": "kg", "kilo": "kg",
    "g": "g", "gram": "g",
    "hg": "hg",
    "m": "m", "meter": "m",
    "st": "st", "styck": "st", "stk": "st", "styckpris": "st",
}
_UNIT_NONE = {"inget", "ingen", "-", "n/a"}


def norm_unit(u):
    """Kanonisk basenhet (kg/l/g/st...) eller None."""
    t = (u or "").strip().lower()
    if not t:
        return None
    first = re.split(r"[\s,./+]", t, maxsplit=1)[0]
    if first in _UNIT_NONE:
        return None
    return _UNIT_CANON.get(first, first or None)


# --- kategori (logik kopierad från api/categories, map ur PG) ------------------------

CANONICAL_CATEGORIES = [
    ("frukt_gront", "Frukt & Grönt"),
    ("mejeri_agg", "Mejeri & Ägg"),
    ("kott_chark", "Kött & Chark"),
    ("fisk_skaldjur", "Fisk & Skaldjur"),
    ("brod_bageri", "Bröd & Bageri"),
    ("skafferi", "Skafferi"),
    ("dryck", "Dryck"),
    ("fryst", "Fryst"),
    ("godis_snacks", "Godis & Snacks"),
    ("fardigmat", "Färdigmat"),
    ("vegetariskt", "Vegetariskt"),
    ("farskvaror", "Färskvaror (övr.)"),
    ("halsa_skonhet", "Hälsa & Skönhet"),
    ("hem_hushall", "Hem & Hushåll"),
    ("barn", "Barn"),
    ("djur", "Djur"),
    ("ovrigt", "Övrigt"),
]
CATEGORY_LABELS = dict(CANONICAL_CATEGORIES)
_AXFOOD = ("willys", "hemkop")

_CATEGORY_MAP = {}        # (chain_key, raw_key) -> kanonisk nyckel
_MANUFACTURER_MAP = {}    # grupperingsnyckel -> display-override
_PRIVATE_BRANDS = {}      # chain -> set(manufacturer_key(brand)) för kedjans egna märken

# ICA saknar brand-fält helt i katalogen; deras egna märken har istället EAN-prefix 731869
# ("ICA Basic"/"ICA Gott Liv"/...). Övriga kedjor identifieras via private_brands-tabellen.
_ICA_PRIVATE_PREFIX = "731869"


def load_maps():
    """Läs mappnings-tabellerna ur PG till minnet (anropas vid uppstart)."""
    global _CATEGORY_MAP, _MANUFACTURER_MAP, _PRIVATE_BRANDS
    _CATEGORY_MAP = {(r["chain_key"], r["raw_key"]): r["canonical"]
                     for r in query("SELECT chain_key, raw_key, canonical FROM category_map")}
    _MANUFACTURER_MAP = {r["key"]: r["canonical"]
                         for r in query("SELECT key, canonical FROM manufacturer_map")}
    pb = {}
    for r in query("SELECT chain, brand FROM private_brands"):
        pb.setdefault(r["chain"], set()).add(manufacturer_key(r["brand"]))
    _PRIVATE_BRANDS = pb


def is_private_label(chain, brand, ean):
    """True om varan är kedjans egna märke. ICA: EAN-prefix 731869 (brand saknas);
    övriga: normaliserad brand finns i kedjans private_brands."""
    if chain == "ica":
        return bool(ean and ean.startswith(_ICA_PRIVATE_PREFIX))
    return manufacturer_key(brand) in _PRIVATE_BRANDS.get(chain, ())


def _raw_key(chain, raw):
    if chain in _AXFOOD:
        return "axfood", (raw.split("|")[0].lower() if raw else "")
    return chain, (raw or "")


def category_for(chain, raw):
    """Kanonisk kategori-nyckel för (chain, råkategori); 'ovrigt' om omappad/saknas."""
    if not raw:
        return "ovrigt"
    return _CATEGORY_MAP.get(_raw_key(chain, raw), "ovrigt")


def category_for_catalog(chain, raw):
    """Kategori för KATALOG-data (catalog_products/catalog_store_prices). Katalog-crawlen lagrar
    nav-departement (Coop 'Skafferi'/'Dryck', ICA 'Mejeri & Ägg') som ligger under chain_key
    '<chain>_nav' i category_map - inte under '<chain>' (där bor offer-nivåns grova nycklar
    Kolonial/Färsk/Nonfood). Prova standard först (oförändrat beteende), fall tillbaka på nav-varianten
    bara när standard ger 'ovrigt' -> ren förbättring, ingen regression för befintliga vyer."""
    c = category_for(chain, raw)
    if c != "ovrigt":
        return c
    return _CATEGORY_MAP.get((f"{chain}_nav", raw), "ovrigt")


def category_label(key):
    return CATEGORY_LABELS.get(key, key)


# --- tillverkare (kopierat från api/manufacturers, map ur PG) ------------------------

_LEGAL = r"(?:ab|aktiebolag|gmbh|a/s|a/b|oy|ab oy|ltd|inc|co|& co|kb|hb|as|bv|n\.?v\.?|s\.?a\.?|s\.?l\.?|spa)"
_REGION = r"(?:sverige|sweden|nordic|norden|scandinavia|skandinavien|international|europe|nordics)"
_LEGAL_RX = re.compile(rf"\s+(?:{_REGION}\s+)?{_LEGAL}\.?\s*$", re.I)
_WS = re.compile(r"\s+")


def _strip_legal(s):
    prev = None
    while prev != s:
        prev = s
        s = _LEGAL_RX.sub("", s).strip()
    return s


def manufacturer_key(raw):
    if not raw:
        return ""
    s = _strip_legal(raw.strip())
    s = re.sub(r"[.,&]", " ", s.lower())
    return _WS.sub(" ", s).strip()


def manufacturer_canonical(raw):
    if not raw:
        return None
    key = manufacturer_key(raw)
    if key in _MANUFACTURER_MAP:
        return _MANUFACTURER_MAP[key]
    return _strip_legal(raw.strip()) or raw.strip()
