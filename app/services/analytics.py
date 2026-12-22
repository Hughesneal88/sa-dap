"""Shaping helpers that turn API statistics into chart and export data."""

from __future__ import annotations

from statistics import mean
from typing import Any

from .aqi import PM_VALUE_TYPES, concentration_to_aqi

VALUE_LABELS = {
    "P0": "PM10",
    "P1": "PM1",
    "P2": "PM2.5",
    "humidity": "Humidity",
    "temperature": "Temperature",
}

VALUE_UNITS = {
    "P0": "µg/m³",
    "P1": "µg/m³",
    "P2": "µg/m³",
    "humidity": "%",
    "temperature": "°C",
}


def convert_point(point: dict[str, Any], value_type: str, units: str) -> dict[str, Any]:
    """Copy a point, converting PM concentrations to AQI when asked."""
    converted = dict(point)
    if units == "aqi" and value_type in PM_VALUE_TYPES:
        for field in ("average", "minimum", "maximum"):
            aqi = concentration_to_aqi(value_type, converted.get(field))
            converted[field] = None if aqi is None else round(aqi, 1)
    return converted


def convert_points(
    points: list[dict[str, Any]], value_type: str, units: str
) -> list[dict[str, Any]]:
    return [convert_point(point, value_type, units) for point in points]


def summarise(points: list[dict[str, Any]]) -> dict[str, Any]:
    """Maximum, minimum and mean of the average values, with the dates."""
    rows = [point for point in points if point.get("average") is not None]
    if not rows:
        return {
            "average": None,
            "maximum": None,
            "minimum": None,
            "max_at": None,
            "min_at": None,
        }
    highest = max(rows, key=lambda point: point["average"])
    lowest = min(rows, key=lambda point: point["average"])
    return {
        "average": round(mean(point["average"] for point in rows), 1),
        "maximum": round(highest["average"], 1),
        "minimum": round(lowest["average"], 1),
        "max_at": highest.get("start"),
        "min_at": lowest.get("start"),
    }


def month_buckets(points: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """One bucket per calendar month (1-12) for a single year of monthly points."""
    buckets: list[dict[str, Any]] = [
        {"month": month, "average": None, "minimum": None, "maximum": None}
        for month in range(1, 13)
    ]
    for point in points:
        start = point.get("start")
        if not start or len(start) < 7:
            continue
        try:
            month = int(start[5:7])
        except ValueError:
            continue
        if 1 <= month <= 12:
            buckets[month - 1] = {
                "month": month,
                "average": point.get("average"),
                "minimum": point.get("minimum"),
                "maximum": point.get("maximum"),
            }
    return buckets


def scatter_points(
    value_points: list[dict[str, Any]], temperature_points: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    """Pair each day's minimum temperature with that day's highest value."""
    temperature_by_day = {
        point["start"]: point for point in temperature_points if point.get("start")
    }
    rows: list[dict[str, Any]] = []
    for point in value_points:
        start = point.get("start")
        temperature = temperature_by_day.get(start)
        if not start or not temperature:
            continue
        x = temperature.get("minimum")
        y = point.get("maximum")
        if x is None or y is None:
            continue
        rows.append({"x": round(x, 1), "y": round(y, 1), "date": start[:10]})
    return rows


def reading_row(reading: dict[str, Any]) -> dict[str, Any]:
    """Pivot one API reading into a flat row: timestamp plus one column per value type."""
    location = reading.get("location") or {}
    row: dict[str, Any] = {
        "timestamp": reading.get("timestamp"),
        "sensor_id": reading.get("sensor"),
        "location_id": location.get("id"),
        "country": location.get("country"),
    }
    for value in reading.get("sensordatavalues") or []:
        value_type = value.get("value_type")
        if not value_type:
            continue
        try:
            row[value_type] = float(value.get("value"))
        except (TypeError, ValueError):
            row[value_type] = None
    return row


READING_COLUMNS = ("timestamp", "sensor_id", "location_id", "country", "P0", "P1", "P2",
                   "humidity", "temperature")
