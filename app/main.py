"""FastAPI-app: statistik/analys ovanpå matbutiker-datan (Postgres read-only).

Serverar en liten frontend (Jinja-skal + vanilla JS + Chart.js/Leaflet via CDN) och ett
internt JSON-API som frontend hämtar från. All tung aggregering sker mot katalog-snapshotet
i minnet (catalog.py), aldrig live mot PG per request."""
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Query
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from starlette.requests import Request

from .analysis import (assortment, catalog, dispersion, geo, offers, origin, price_compare,
                       private_label, timeseries, trends)
from .normalize import load_maps

BASE = Path(__file__).resolve().parent
templates = Jinja2Templates(directory=str(BASE / "templates"))


@asynccontextmanager
async def lifespan(app: FastAPI):
    load_maps()       # kategori/tillverkar-mappning ur PG
    catalog.warm()    # förvärm katalog-snapshotet (annars lat vid första request)
    trends.warm()     # förvärm nationell observations-pull (annars ~7 s vid första Trender-klick)
    yield


app = FastAPI(title="Matstatistik", lifespan=lifespan)
app.mount("/static", StaticFiles(directory=str(BASE / "static")), name="static")


@app.get("/", response_class=HTMLResponse)
def index(request: Request):
    return templates.TemplateResponse(request, "index.html")


@app.get("/healthz")
def healthz():
    return {"ok": True, "cache_age_seconds": catalog.cache_age_seconds()}


@app.get("/api/summary")
def api_summary():
    return price_compare.chain_summary()


@app.get("/api/head-to-head")
def api_head_to_head(min_chains: int = Query(2, ge=2, le=5)):
    return price_compare.head_to_head(min_chains=min_chains)


@app.get("/api/categories")
def api_categories(min_chains: int = Query(2, ge=2, le=5)):
    return price_compare.category_comparison(min_chains=min_chains)


@app.get("/api/price-level")
def api_price_level():
    return price_compare.price_level()


@app.get("/api/assortment")
def api_assortment():
    return assortment.assortment_breadth()


@app.get("/api/private-label")
def api_private_label():
    return private_label.private_label_overview()


@app.get("/api/origin")
def api_origin():
    return origin.origin_overview()


@app.get("/api/offers")
def api_offers():
    return offers.offer_overview()


@app.get("/api/dispersion")
def api_dispersion():
    return dispersion.store_dispersion()


@app.get("/api/repricing")
def api_repricing():
    return timeseries.repricing()


@app.get("/api/trends/product-search")
def api_trends_product_search(q: str = "", limit: int = Query(20, ge=1, le=50)):
    return trends.product_search(q, limit=limit)


@app.get("/api/trends/product-series")
def api_trends_product_series(ean: str):
    return trends.product_series(ean)


@app.get("/api/trends/price-index")
def api_trends_price_index():
    return trends.price_index()


@app.get("/api/trends/activity")
def api_trends_activity():
    return trends.repricing_activity()


@app.get("/api/trends/category-heatmap")
def api_trends_category_heatmap():
    return trends.category_heatmap()


@app.get("/api/geo/price-urbanitet")
def api_geo_price_urbanitet():
    return geo.price_by_urbanitet()


@app.get("/api/geo/presence")
def api_geo_presence():
    return geo.chain_presence()


@app.get("/api/geo/socioek")
def api_geo_socioek():
    return geo.price_vs_socioek()


@app.get("/api/geo/map")
def api_geo_map():
    return geo.map_points()


@app.get("/api/geo/distance-discount")
def api_geo_distance_discount():
    return geo.distance_to_discount()


@app.get("/api/geo/density")
def api_geo_density():
    return geo.store_density()


@app.get("/api/geo/discounter-deprivation")
def api_geo_discounter_deprivation():
    return geo.discounter_by_deprivation()


@app.get("/api/geo/price-format")
def api_geo_price_format():
    return geo.price_by_format()


@app.get("/api/geo/price-kommuntyp")
def api_geo_price_kommuntyp():
    return geo.price_by_kommuntyp()


@app.get("/api/geo/price-storstad")
def api_geo_price_storstad():
    return geo.price_by_storstad()


@app.get("/api/geo/price-lan")
def api_geo_price_lan():
    return geo.price_by_lan()


@app.get("/api/geo/region-geojson")
def api_geo_region_geojson(level: str = "lan", metric: str = "price"):
    return geo.region_geojson(level=level, metric=metric)


@app.get("/api/products")
def api_products(
    category: str | None = None,
    min_chains: int = Query(2, ge=2, le=5),
    sort: str = "spread",
    limit: int = Query(100, ge=1, le=500),
    offset: int = Query(0, ge=0),
):
    return price_compare.matched_products(
        category=category or None, min_chains=min_chains, sort=sort, limit=limit, offset=offset
    )
