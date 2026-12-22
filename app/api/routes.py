"""JSON endpoints used by the dashboard pages."""

from __future__ import annotations

import asyncio
import calendar
import csv
import io
import json
import logging
from collections.abc import AsyncIterator
from datetime import date, datetime, timedelta
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import StreamingResponse

from ..config import settings
from ..limits import limiter
from ..services import analytics
from ..services.sensors_client import SensorsAfricaClient
from .schemas import (
    DailyResponse,
    HealthResponse,
    MonthlyResponse,
    Period,
    ScatterSeries,
    StationsResponse,
    SummaryResponse,
    YearlyResponse,
    YearSeries,
)

logger = logging.getLogger(__name__)

router = APIRouter()

VALID_VALUE_TYPES = {"P0", "P1", "P2", "humidity", "temperature"}
VALID_UNITS = {"aqi", "raw"}
VALID_INTERVALS = {"hour", "day", "month"}
VALID_FORMATS = {"csv", "json"}


async def get_sensors_client(request: Request) -> AsyncIterator[SensorsAfricaClient]:
    """One API client per request, closed when the response is done."""
    client = SensorsAfricaClient(
        base_url=request.app.state.api_base_url,
        token=request.app.state.api_token,
    )
    try:
        yield client
    finally:
        await client.close()


def _check_value_type(value_type: str) -> str:
    if value_type not in VALID_VALUE_TYPES:
        raise HTTPException(status_code=400, detail=f"Unknown value_type: {value_type}")
    return value_type


def _check_units(units: str) -> str:
    if units not in VALID_UNITS:
        raise HTTPException(status_code=400, detail=f"Unknown units: {units}")
    return units


def _check_interval(interval: str) -> str:
    if interval not in VALID_INTERVALS:
        raise HTTPException(status_code=400, detail=f"Unknown interval: {interval}")
    return interval


def _checked_range(start: date, end: date) -> tuple[date, date]:
    if end < start:
        raise HTTPException(status_code=400, detail="The end date is before the start date.")
    return start, end


def _value_types_for(value_type: str) -> list[str]:
    return [value_type] if value_type == "temperature" else [value_type, "temperature"]


@router.get("/stations", response_model=StationsResponse)
@limiter.limit(settings.rate_limit)
async def stations(
    request: Request,
    city: str | None = Query(default=None, description="City slug, optional"),
    client: SensorsAfricaClient = Depends(get_sensors_client),
) -> StationsResponse:
    """Cities and stations (nodes) from the public node list."""
    cities = await client.get_cities()
    station_rows = await client.get_stations(city)
    return StationsResponse(cities=cities, stations=station_rows)


@router.get("/summary", response_model=SummaryResponse)
@limiter.limit(settings.rate_limit)
async def summary(
    request: Request,
    city: str = Query(..., min_length=1, description="City slug, for example accra"),
    start: date = Query(..., alias="from", description="First day, inclusive"),
    end: date = Query(..., alias="to", description="Last day, inclusive"),
    interval: str = Query("day", description="hour, day or month"),
    value_type: str = Query("P2", description="P0, P1, P2, humidity or temperature"),
    units: str = Query("aqi", description="aqi or raw"),
    client: SensorsAfricaClient = Depends(get_sensors_client),
) -> SummaryResponse:
    """Aggregated series for one city and one measurement."""
    start, end = _checked_range(start, end)
    _check_interval(interval)
    _check_value_type(value_type)
    _check_units(units)
    if interval == "hour" and (end - start) > timedelta(days=31):
        raise HTTPException(
            status_code=400,
            detail="Hourly data is limited to 31 days. Use a daily interval for longer ranges.",
        )

    series = await client.get_air_stats(
        city, start, end, interval, _value_types_for(value_type)
    )
    points = analytics.convert_points(series.get(value_type, []), value_type, units)
    temperature = (
        [] if value_type == "temperature" else series.get("temperature", [])
    )
    return SummaryResponse(
        city=city,
        value_type=value_type,
        units=units,
        interval=interval,
        points=points,
        temperature=temperature,
        stats=analytics.summarise(points),
    )


@router.get("/yearly", response_model=YearlyResponse)
@limiter.limit(settings.rate_limit)
async def yearly(
    request: Request,
    city: str = Query(..., min_length=1),
    value_type: str = Query("P2"),
    units: str = Query("aqi"),
    from_year: int | None = Query(default=None, alias="from_year"),
    to_year: int | None = Query(default=None, alias="to_year"),
    client: SensorsAfricaClient = Depends(get_sensors_client),
) -> YearlyResponse:
    """Average value per month for a set of years, plus daily value against temperature."""
    _check_value_type(value_type)
    _check_units(units)

    today = date.today()
    last = min(to_year or today.year, today.year)
    first = from_year or max(last - 2, 2015)
    if first > last:
        first, last = last, first
    if last - first > 9:
        first = last - 9
    selected_years = list(range(first, last + 1))

    gate = asyncio.Semaphore(3)

    async def fetch_year(year: int) -> tuple[int, dict[str, list[dict[str, Any]]], dict]:
        async with gate:
            window_start = date(year, 1, 1)
            window_end = min(date(year, 12, 31), today)
            monthly = await client.get_air_stats(
                city, window_start, window_end, "month", [value_type]
            )
            daily = await client.get_air_stats(
                city, window_start, window_end, "day", _value_types_for(value_type)
            )
            return year, monthly, daily

    results = await asyncio.gather(*(fetch_year(year) for year in selected_years))

    year_series: list[YearSeries] = []
    scatter: list[ScatterSeries] = []
    all_points: list[dict[str, Any]] = []
    for year, monthly, daily in results:
        points = analytics.convert_points(
            monthly.get(value_type, []), value_type, units
        )
        all_points.extend(points)
        year_series.append(YearSeries(year=year, months=analytics.month_buckets(points)))

        daily_values = analytics.convert_points(
            daily.get(value_type, []), value_type, units
        )
        scatter.append(
            ScatterSeries(
                year=year,
                points=analytics.scatter_points(daily_values, daily.get("temperature", [])),
            )
        )

    return YearlyResponse(
        city=city,
        value_type=value_type,
        units=units,
        from_year=first,
        to_year=last,
        years=year_series,
        scatter=scatter,
        stats=analytics.summarise(all_points),
    )


def _month_window(text: str, today: date) -> tuple[date, date]:
    try:
        year_text, month_text = text.split("-")
        year, month = int(year_text), int(month_text)
        start = date(year, month, 1)
    except (AttributeError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=f"Bad month: {text}") from exc
    end = date(year, month, calendar.monthrange(year, month)[1])
    return start, min(end, today)


@router.get("/monthly", response_model=MonthlyResponse)
@limiter.limit(settings.rate_limit)
async def monthly(
    request: Request,
    city: str = Query(..., min_length=1),
    value_type: str = Query("P2"),
    units: str = Query("aqi"),
    month_a: str = Query(..., pattern=r"^\d{4}-\d{2}$"),
    month_b: str | None = Query(default=None, pattern=r"^\d{4}-\d{2}$"),
    client: SensorsAfricaClient = Depends(get_sensors_client),
) -> MonthlyResponse:
    """Daily ranges for one month, or two months to compare."""
    _check_value_type(value_type)
    _check_units(units)

    today = date.today()
    labels = [month_a] + ([month_b] if month_b else [])

    async def fetch(label: str) -> Period:
        start, end = _month_window(label, today)
        if end < start:
            raise HTTPException(
                status_code=400, detail=f"{label} is in the future, there is no data yet."
            )
        series = await client.get_air_stats(
            city, start, end, "day", _value_types_for(value_type)
        )
        value_points = analytics.convert_points(
            series.get(value_type, []), value_type, units
        )
        return Period(
            label=label,
            start=start,
            end=end,
            value=value_points,
            temperature=[] if value_type == "temperature" else series.get("temperature", []),
        )

    periods = await asyncio.gather(*(fetch(label) for label in labels))
    return MonthlyResponse(
        city=city, value_type=value_type, units=units, periods=list(periods)
    )


@router.get("/daily", response_model=DailyResponse)
@limiter.limit(settings.rate_limit)
async def daily(
    request: Request,
    city: str = Query(..., min_length=1),
    value_type: str = Query("P2"),
    units: str = Query("aqi"),
    day: date = Query(..., alias="date", description="One calendar day"),
    client: SensorsAfricaClient = Depends(get_sensors_client),
) -> DailyResponse:
    """Hourly ranges for one day."""
    _check_value_type(value_type)
    _check_units(units)

    series = await client.get_air_stats(city, day, day, "hour", _value_types_for(value_type))
    points = analytics.convert_points(series.get(value_type, []), value_type, units)
    return DailyResponse(
        city=city,
        value_type=value_type,
        units=units,
        day=day,
        value=points,
        temperature=[] if value_type == "temperature" else series.get("temperature", []),
        stats=analytics.summarise(points),
    )


@router.get("/download/readings")
@limiter.limit(settings.rate_limit)
async def download_readings(
    request: Request,
    sensor_id: int = Query(..., ge=1),
    start: datetime = Query(...),
    end: datetime = Query(...),
    format: str = Query("csv"),
    client: SensorsAfricaClient = Depends(get_sensors_client),
) -> StreamingResponse:
    """Stream raw readings for one sensor as CSV or newline separated JSON."""
    if format not in VALID_FORMATS:
        raise HTTPException(status_code=400, detail="format must be csv or json")
    if end <= start:
        raise HTTPException(status_code=400, detail="The end time is before the start time.")

    filename = f"sensors_africa_{sensor_id}_{start:%Y%m%d}_{end:%Y%m%d}.{format}"
    headers = {"Content-Disposition": f'attachment; filename="{filename}"'}

    if format == "csv":
        return StreamingResponse(
            _csv_stream(client, sensor_id, start, end),
            media_type="text/csv; charset=utf-8",
            headers=headers,
        )
    return StreamingResponse(
        _json_stream(client, sensor_id, start, end),
        media_type="application/json",
        headers=headers,
    )


async def _csv_stream(
    client: SensorsAfricaClient, sensor_id: int, start: datetime, end: datetime
) -> AsyncIterator[str]:
    columns = analytics.READING_COLUMNS
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(columns)
    rows = 0
    async for reading in client.iter_readings(sensor_id, start, end):
        row = analytics.reading_row(reading)
        writer.writerow([row.get(column, "") for column in columns])
        rows += 1
        if rows % 100 == 0:
            yield buffer.getvalue()
            buffer.seek(0)
            buffer.truncate(0)
    if rows:
        yield buffer.getvalue()


async def _json_stream(
    client: SensorsAfricaClient, sensor_id: int, start: datetime, end: datetime
) -> AsyncIterator[str]:
    query = {
        "sensor_id": sensor_id,
        "from": start.isoformat(),
        "to": end.isoformat(),
        "exported_at": datetime.utcnow().isoformat() + "Z",
    }
    yield f'{{"query": {json.dumps(query)}, "readings": ['
    first = True
    async for reading in client.iter_readings(sensor_id, start, end):
        if not first:
            yield ","
        first = False
        yield json.dumps(analytics.reading_row(reading))
    yield "]}"


@router.get("/health", response_model=HealthResponse)
async def health(
    request: Request,
    client: SensorsAfricaClient = Depends(get_sensors_client),
) -> HealthResponse:
    return HealthResponse(
        status="ok",
        api_reachable=await client.check_connection(),
        token_configured=bool(request.app.state.api_token),
    )
