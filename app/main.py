"""FastAPI app factory: pages, settings and API wiring."""

from __future__ import annotations

import logging
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import date, timedelta
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Form, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from slowapi import _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded

from .api.routes import router as api_router
from .config import settings
from .limits import limiter
from .services.sensors_client import SensorsAfricaClient, SensorsAPIError

logger = logging.getLogger(__name__)

BASE_DIR = Path(__file__).resolve().parent
TEMPLATES_DIR = BASE_DIR / "templates"
STATIC_DIR = BASE_DIR / "static"

POLLUTANTS = [
    {"code": "P2", "label": "PM2.5"},
    {"code": "P1", "label": "PM1"},
    {"code": "temperature", "label": "Temperature"},
    {"code": "humidity", "label": "Humidity"},
]

templates = Jinja2Templates(directory=str(TEMPLATES_DIR))


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    logger.info("Sensors.AFRICA dashboard starting")
    yield
    logger.info("Sensors.AFRICA dashboard stopped")


def _configure_logging() -> None:
    level = getattr(logging, settings.log_level.upper(), logging.INFO)
    logging.basicConfig(
        level=level,
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
        force=True,
    )


async def _city_options(request: Request) -> tuple[list[dict[str, Any]], str | None]:
    """City list from the public node list, cached on the app for a few minutes."""
    cache = getattr(request.app.state, "city_cache", None)
    if cache and time.time() - cache["at"] < 300:
        return cache["value"], cache["error"]

    client = SensorsAfricaClient(
        base_url=request.app.state.api_base_url,
        token="",
    )
    cities: list[dict[str, Any]] = []
    error: str | None = None
    try:
        cities = await client.get_cities()
        if not cities:
            error = "The sensors.AFRICA node list came back empty or unreachable."
    except SensorsAPIError as exc:
        error = exc.message
        logger.warning("Cannot load cities: %s", exc.message)
    finally:
        await client.close()

    request.app.state.city_cache = {"at": time.time(), "value": cities, "error": error}
    return cities, error


async def _render(
    request: Request,
    template_name: str,
    active: str,
    page_title: str,
    defaults: dict[str, Any],
    page: str,
) -> HTMLResponse:
    cities, cities_error = await _city_options(request)
    context = {
        "request": request,
        "active": active,
        "page_title": page_title,
        "page": page,
        "cities": cities,
        "cities_error": cities_error,
        "token_configured": bool(request.app.state.api_token),
        "pollutants": POLLUTANTS,
        "base_url": request.app.state.api_base_url,
        "defaults": defaults,
    }
    return templates.TemplateResponse(request, template_name, context)


def create_app() -> FastAPI:
    _configure_logging()

    app = FastAPI(
        title="Sensors.AFRICA Dashboard",
        description="View and download air quality data from the sensors.AFRICA API v2.",
        version="2.0.0",
        lifespan=lifespan,
    )

    if settings.cors_origin_list:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=settings.cors_origin_list,
            allow_credentials=True,
            allow_methods=["*"],
            allow_headers=["*"],
        )

    app.state.limiter = limiter
    app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)
    app.state.api_token = settings.api_token
    app.state.api_base_url = settings.api_base_url
    app.state.city_cache = None

    @app.middleware("http")
    async def no_store_api(request: Request, call_next):
        """Sensor data is live: never let the browser serve a cached copy."""
        response = await call_next(request)
        if request.url.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
        return response

    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

    @app.exception_handler(SensorsAPIError)
    async def sensors_api_error_handler(request: Request, exc: SensorsAPIError) -> JSONResponse:
        return JSONResponse(status_code=exc.status_code, content={"detail": exc.message})

    app.include_router(api_router, prefix="/api")

    @app.get("/health")
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/", response_class=HTMLResponse)
    async def yearly_page(request: Request) -> HTMLResponse:
        today = date.today()
        return await _render(
            request,
            "yearly.html",
            "yearly",
            "Yearly comparison",
            {
                "city": "accra",
                "value_type": "P2",
                "units": "aqi",
                "from_year": today.year - 2,
                "to_year": today.year,
            },
            "yearly",
        )

    @app.get("/monthly", response_class=HTMLResponse)
    async def monthly_page(request: Request) -> HTMLResponse:
        today = date.today()
        this_month = f"{today.year:04d}-{today.month:02d}"
        last_year = f"{today.year - 1:04d}-{today.month:02d}"
        return await _render(
            request,
            "monthly.html",
            "monthly",
            "Monthly comparison",
            {
                "city": "accra",
                "value_type": "P2",
                "units": "aqi",
                "month_a": this_month,
                "month_b": last_year,
            },
            "monthly",
        )

    @app.get("/daily", response_class=HTMLResponse)
    async def daily_page(request: Request) -> HTMLResponse:
        yesterday = date.today() - timedelta(days=1)
        return await _render(
            request,
            "daily.html",
            "daily",
            "Daily view",
            {
                "city": "accra",
                "value_type": "P2",
                "units": "aqi",
                "day": yesterday.isoformat(),
            },
            "daily",
        )

    @app.get("/faqs", response_class=HTMLResponse)
    async def faqs_page(request: Request) -> HTMLResponse:
        return await _render(request, "faqs.html", "faqs", "FAQs", {}, "faqs")

    @app.get("/about", response_class=HTMLResponse)
    async def about_page(request: Request) -> HTMLResponse:
        return await _render(request, "about.html", "about", "About", {}, "about")

    @app.get("/settings", response_class=HTMLResponse)
    async def settings_page(request: Request) -> HTMLResponse:
        return templates.TemplateResponse(
            request,
            "settings.html",
            {
                "request": request,
                "active": "settings",
                "page_title": "Settings",
                "page": "settings",
                "token_configured": bool(request.app.state.api_token),
                "token_saved": bool(request.app.state.api_token),
                "masked_token": _mask(request.app.state.api_token),
                "api_base_url": request.app.state.api_base_url,
                "prompt": request.query_params.get("prompt") == "1",
            },
        )

    @app.post("/settings", response_class=HTMLResponse)
    async def save_settings(
        request: Request,
        new_token: str = Form(""),
        new_base_url: str = Form(""),
        username: str = Form(""),
        password: str = Form(""),
    ) -> HTMLResponse:
        request.app.state.api_base_url = (
            new_base_url.strip() or request.app.state.api_base_url or "https://api.sensors.africa/v2"
        )
        saved_token = request.app.state.api_token
        error: str | None = None
        if username.strip() and password:
            client = SensorsAfricaClient(
                base_url=request.app.state.api_base_url, token=""
            )
            try:
                saved_token = await client.get_auth_token(username.strip(), password)
            except SensorsAPIError as exc:
                error = exc.message
            finally:
                await client.close()
        elif new_token.strip():
            saved_token = new_token.strip()
        if error is None:
            request.app.state.api_token = saved_token
        request.app.state.city_cache = None
        return templates.TemplateResponse(
            request,
            "settings.html",
            {
                "request": request,
                "active": "settings",
                "page_title": "Settings",
                "page": "settings",
                "token_configured": bool(request.app.state.api_token),
                "token_saved": bool(request.app.state.api_token),
                "masked_token": _mask(request.app.state.api_token),
                "api_base_url": request.app.state.api_base_url,
                "saved": error is None,
                "error": error,
                "prompt": False,
            },
        )

    return app


def _mask(token: str) -> str:
    if not token:
        return ""
    if len(token) <= 8:
        return "*" * len(token)
    return f"{token[:4]}{'*' * 8}{token[-4:]}"


app = create_app()


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("app.main:app", host="0.0.0.0", port=8000, reload=True)
