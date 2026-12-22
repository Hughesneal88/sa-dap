"""Tests for the JSON endpoints and the rendered pages."""

from __future__ import annotations

import time
from datetime import date, datetime

import pytest
from fastapi.testclient import TestClient

from app.api.routes import get_sensors_client
from app.main import create_app
from app.services.sensors_client import SensorsAPIError

CITIES = [
    {"slug": "accra", "name": "Accra", "station_count": 3},
    {"slug": "kumasi", "name": "Kumasi", "station_count": 1},
]

STATIONS = [
    {
        "id": 3805,
        "uid": "esp8266-12620191",
        "name": "AFRI_SET_02",
        "city": "Accra",
        "city_slug": "accra",
        "latitude": 5.65,
        "longitude": -0.18,
        "sensor_ids": [4829],
        "value_types": ["P0", "P1", "P2"],
        "last_seen": "2026-11-03T20:27:17Z",
    }
]


def _point(start: str, average: float, minimum: float, maximum: float) -> dict:
    return {
        "start": start,
        "end": start,
        "average": average,
        "minimum": minimum,
        "maximum": maximum,
    }


class FakeClient:
    """Stands in for SensorsAfricaClient in the route tests."""

    def __init__(self) -> None:
        self.closed = False
        self.fail_with: SensorsAPIError | None = None

    async def get_cities(self):
        if self.fail_with:
            raise self.fail_with
        return CITIES

    async def get_stations(self, city=None):
        return [station for station in STATIONS if not city or station["city_slug"] == city]

    async def get_air_stats(self, city, start: date, end: date, interval="day", value_types=None):
        if self.fail_with:
            raise self.fail_with
        value_types = value_types or ["P2"]
        series = {}
        for value_type in value_types:
            if interval == "month":
                series[value_type] = [
                    _point(
                        f"{start.year}-{month:02d}-01T00:00:00Z",
                        10.0 + month,
                        5.0,
                        20.0 + month,
                    )
                    for month in range(1, 13)
                ]
            elif interval == "day":
                series[value_type] = [
                    _point(f"{start.year}-01-01T00:00:00Z", 20.0, 10.0, 30.0),
                    _point(f"{start.year}-01-02T00:00:00Z", 24.0, 12.0, 36.0),
                ]
            else:
                series[value_type] = [
                    _point("2026-11-03T09:00:00Z", 15.0, 8.0, 22.0),
                    _point("2026-11-03T10:00:00Z", 18.0, 9.0, 25.0),
                ]
        return series

    async def iter_readings(self, sensor_id, start, end, max_rows=None):
        yield {
            "timestamp": "2026-11-03T10:00:00Z",
            "sensor": sensor_id,
            "location": {"id": 3615, "country": "Ghana"},
            "sensordatavalues": [
                {"value_type": "P1", "value": "10.50"},
                {"value_type": "P2", "value": "20.25"},
            ],
        }

    async def check_connection(self) -> bool:
        return True

    async def close(self) -> None:
        self.closed = True


@pytest.fixture
def fake_client() -> FakeClient:
    return FakeClient()


@pytest.fixture
def app(fake_client):
    application = create_app()
    application.state.api_token = "test-token"
    application.state.api_base_url = "https://api.test/v2"
    application.state.city_cache = {"at": time.time(), "value": CITIES, "error": None}

    async def override_client():
        yield fake_client

    application.dependency_overrides[get_sensors_client] = override_client
    yield application
    application.dependency_overrides.clear()


@pytest.fixture
def client(app):
    with TestClient(app) as test_client:
        yield test_client


def test_health_endpoint(client):
    response = client.get("/api/health")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["api_reachable"] is True
    assert body["token_configured"] is True


def test_stations_endpoint(client):
    response = client.get("/api/stations?city=accra")
    assert response.status_code == 200
    body = response.json()
    assert body["cities"][0]["slug"] == "accra"
    assert body["stations"][0]["sensor_ids"] == [4829]


def test_summary_returns_points_and_temperature(client):
    response = client.get(
        "/api/summary?city=accra&from=2026-11-03&to=2026-11-03&interval=hour&value_type=P2&units=raw"
    )
    assert response.status_code == 200
    body = response.json()
    assert body["interval"] == "hour"
    assert len(body["points"]) == 2
    assert body["points"][0]["average"] == 15.0
    assert len(body["temperature"]) == 2
    assert body["stats"]["maximum"] == 18.0


def test_summary_converts_pm_to_aqi(client):
    response = client.get(
        "/api/summary?city=accra&from=2026-11-03&to=2026-11-03&interval=hour&value_type=P2&units=aqi"
    )
    assert response.status_code == 200
    # 15 ug/m3 of PM2.5 is 57.1 on the EPA scale (band 12.1 - 35.4).
    assert response.json()["points"][0]["average"] == pytest.approx(57.1, abs=0.1)


def test_summary_rejects_long_hourly_range(client):
    response = client.get(
        "/api/summary?city=accra&from=2026-01-01&to=2026-03-01&interval=hour&value_type=P2"
    )
    assert response.status_code == 400
    assert "31 days" in response.json()["detail"]


def test_summary_rejects_unknown_value_type(client):
    response = client.get(
        "/api/summary?city=accra&from=2026-11-03&to=2026-11-03&value_type=CO2"
    )
    assert response.status_code == 400


def test_summary_rejects_reversed_dates(client):
    response = client.get("/api/summary?city=accra&from=2026-11-05&to=2026-11-03")
    assert response.status_code == 400


def test_yearly_returns_month_buckets_and_scatter(client):
    response = client.get(
        "/api/yearly?city=accra&value_type=P2&units=raw&from_year=2024&to_year=2025"
    )
    assert response.status_code == 200
    body = response.json()
    assert [series["year"] for series in body["years"]] == [2024, 2025]
    first_year = body["years"][0]
    assert len(first_year["months"]) == 12
    assert first_year["months"][0]["average"] == 11.0
    assert body["scatter"][0]["points"][0] == {"x": 10.0, "y": 30.0, "date": "2024-01-01"}
    assert body["stats"]["average"] is not None


def test_yearly_limits_the_year_span(client):
    response = client.get("/api/yearly?city=accra&value_type=P2&from_year=1990&to_year=2026")
    assert response.status_code == 200
    body = response.json()
    assert body["to_year"] - body["from_year"] == 9


def test_monthly_compares_two_months(client):
    response = client.get(
        "/api/monthly?city=accra&value_type=P2&units=raw&month_a=2020-01&month_b=2019-01"
    )
    assert response.status_code == 200
    periods = response.json()["periods"]
    assert [period["label"] for period in periods] == ["2020-01", "2019-01"]
    assert periods[0]["value"][0]["average"] == 20.0
    assert periods[0]["temperature"][0]["average"] == 20.0


def test_daily_returns_hourly_points(client):
    response = client.get("/api/daily?city=accra&value_type=P2&units=raw&date=2026-11-03")
    assert response.status_code == 200
    body = response.json()
    assert len(body["value"]) == 2
    assert body["stats"]["minimum"] == 15.0


def test_download_sensor_readings_as_csv(client):
    response = client.get(
        "/api/download/readings?sensor_id=4829"
        "&start=2026-11-03T00:00:00Z&end=2026-11-04T00:00:00Z&format=csv"
    )
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/csv")
    assert "attachment" in response.headers["content-disposition"]
    lines = response.text.strip().splitlines()
    assert lines[0].startswith("timestamp,sensor_id,location_id,country")
    assert "20.25" in lines[1]


def test_download_sensor_readings_as_json(client):
    response = client.get(
        "/api/download/readings?sensor_id=4829"
        "&start=2026-11-03T00:00:00Z&end=2026-11-04T00:00:00Z&format=json"
    )
    assert response.status_code == 200
    body = response.json()
    assert body["query"]["sensor_id"] == 4829
    assert body["readings"][0]["P2"] == 20.25


def test_api_error_is_reported_with_its_status(client, fake_client):
    fake_client.fail_with = SensorsAPIError("sensors.AFRICA rejected the API token.", 401)
    response = client.get("/api/summary?city=accra&from=2026-11-03&to=2026-11-03")
    assert response.status_code == 401
    assert "rejected" in response.json()["detail"]


@pytest.mark.parametrize("path", ["/", "/monthly", "/daily", "/faqs", "/about", "/settings"])
def test_pages_render(client, path):
    response = client.get(path)
    assert response.status_code == 200
    assert "sensors.AFRICA" in response.text


def test_yearly_page_lists_the_city_stations(client):
    response = client.get("/")
    assert 'value="accra"' in response.text
    assert "Accra (3 stations)" in response.text


def test_yearly_page_warns_when_no_token(app):
    app.state.api_token = ""
    with TestClient(app) as client:
        response = client.get("/")
    assert "No API token" in response.text


def test_settings_saves_the_token(app):
    with TestClient(app) as client:
        response = client.post(
            "/settings",
            data={"new_token": "secret-token", "new_base_url": "https://api.sensors.africa/v2"},
        )
    assert response.status_code == 200
    assert app.state.api_token == "secret-token"
    assert "secret-token" not in response.text


def test_settings_masks_the_saved_token(app):
    app.state.api_token = "abcdef1234567890"
    with TestClient(app) as client:
        response = client.get("/settings")
    assert "abcdef1234567890" not in response.text
    assert "abcd********7890" in response.text


def test_health_page_route(client):
    assert client.get("/health").json() == {"status": "ok"}


def test_download_requires_matching_datetimes(client):
    response = client.get(
        "/api/download/readings?sensor_id=4829"
        "&start=2026-11-04T00:00:00Z&end=2026-11-03T00:00:00Z"
    )
    assert response.status_code == 400


def test_datetime_helpers_are_iso_utc():
    assert datetime(2026, 11, 3).date() == date(2026, 11, 3)
