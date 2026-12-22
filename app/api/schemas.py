"""Pydantic models for the dashboard JSON API."""

from __future__ import annotations

from datetime import date, datetime

from pydantic import BaseModel, Field


class Point(BaseModel):
    start: datetime | None = None
    end: datetime | None = None
    average: float | None = None
    minimum: float | None = None
    maximum: float | None = None


class Stats(BaseModel):
    average: float | None = None
    maximum: float | None = None
    minimum: float | None = None
    max_at: datetime | None = None
    min_at: datetime | None = None


class City(BaseModel):
    slug: str
    name: str
    station_count: int = 0


class Station(BaseModel):
    id: int | None = None
    uid: str | None = None
    name: str
    city: str = ""
    city_slug: str = ""
    latitude: float | None = None
    longitude: float | None = None
    sensor_ids: list[int] = Field(default_factory=list)
    value_types: list[str] = Field(default_factory=list)
    last_seen: datetime | None = None


class StationsResponse(BaseModel):
    cities: list[City] = Field(default_factory=list)
    stations: list[Station] = Field(default_factory=list)


class SummaryResponse(BaseModel):
    city: str
    value_type: str
    units: str
    interval: str
    points: list[Point] = Field(default_factory=list)
    temperature: list[Point] = Field(default_factory=list)
    stats: Stats = Field(default_factory=Stats)


class MonthBucket(BaseModel):
    month: int
    average: float | None = None
    minimum: float | None = None
    maximum: float | None = None


class YearSeries(BaseModel):
    year: int
    months: list[MonthBucket] = Field(default_factory=list)


class ScatterPoint(BaseModel):
    x: float
    y: float
    date: str


class ScatterSeries(BaseModel):
    year: int
    points: list[ScatterPoint] = Field(default_factory=list)


class YearlyResponse(BaseModel):
    city: str
    value_type: str
    units: str
    from_year: int
    to_year: int
    years: list[YearSeries] = Field(default_factory=list)
    scatter: list[ScatterSeries] = Field(default_factory=list)
    stats: Stats = Field(default_factory=Stats)


class Period(BaseModel):
    label: str
    start: date
    end: date
    value: list[Point] = Field(default_factory=list)
    temperature: list[Point] = Field(default_factory=list)


class MonthlyResponse(BaseModel):
    city: str
    value_type: str
    units: str
    periods: list[Period] = Field(default_factory=list)


class DailyResponse(BaseModel):
    city: str
    value_type: str
    units: str
    day: date
    value: list[Point] = Field(default_factory=list)
    temperature: list[Point] = Field(default_factory=list)
    stats: Stats = Field(default_factory=Stats)


class HealthResponse(BaseModel):
    status: str
    api_reachable: bool
    token_configured: bool
