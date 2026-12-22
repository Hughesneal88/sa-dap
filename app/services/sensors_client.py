"""Async client for the sensors.AFRICA API v2.

The client owns three concerns:

* build requests against the ``/v2`` root exactly once (the configured base URL may
  or may not include ``/v2``),
* follow the API's cursor pagination for readings and statistics,
* keep a short lived cache for the node list and the aggregated statistics.
"""

from __future__ import annotations

import asyncio
import logging
import time
from datetime import date
from typing import Any
from urllib.parse import parse_qsl, urlparse

import httpx

from ..config import settings

logger = logging.getLogger(__name__)


class SensorsAPIError(RuntimeError):
    """Raised when the sensors.AFRICA API cannot serve a request."""

    def __init__(self, message: str, status_code: int = 502) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def slugify(text: str) -> str:
    return "-".join(text.lower().split())


class SensorsAfricaClient:
    """Small wrapper around the sensors.AFRICA v2 REST API."""

    def __init__(
        self,
        base_url: str,
        token: str = "",
        timeout: float | None = None,
        cache_ttl: int | None = None,
    ) -> None:
        root = base_url.rstrip("/")
        if root.endswith("/v2"):
            root = root[: -len("/v2")]
        self.root = root
        self.token = (token or "").strip()
        self.timeout = timeout or settings.request_timeout_seconds
        self.cache_ttl = settings.cache_ttl_seconds if cache_ttl is None else cache_ttl
        self._client: httpx.AsyncClient | None = None
        self._cache: dict[Any, tuple[float, Any]] = {}

    # ------------------------------------------------------------------ helpers

    @property
    def base_url(self) -> str:
        return f"{self.root}/v2"

    def _url(self, path: str) -> str:
        return f"{self.base_url}/{path.lstrip('/')}"

    def _headers(self, auth: bool = True) -> dict[str, str]:
        headers = {
            "Accept": "application/json",
            "User-Agent": "sensors-africa-dashboard/2.0",
        }
        if auth and self.token:
            headers["Authorization"] = f"Token {self.token}"
        return headers

    def _cache_get(self, key: Any) -> Any | None:
        hit = self._cache.get(key)
        if hit is None:
            return None
        stored_at, value = hit
        if time.time() - stored_at > self.cache_ttl:
            self._cache.pop(key, None)
            return None
        return value

    def _cache_set(self, key: Any, value: Any) -> None:
        self._cache[key] = (time.time(), value)

    async def _http(self) -> httpx.AsyncClient:
        if self._client is None:
            self._client = httpx.AsyncClient(
                timeout=self.timeout,
                headers=self._headers(auth=False),
                follow_redirects=True,
            )
        return self._client

    async def close(self) -> None:
        if self._client is not None:
            await self._client.aclose()
            self._client = None

    async def _get(
        self,
        path: str,
        params: dict[str, Any] | None = None,
        auth: bool = True,
    ) -> Any:
        client = await self._http()
        url = self._url(path)
        # Public routes reject a bad token, so only send it where it is needed.
        headers = self._headers(auth=auth)
        for attempt in range(3):
            try:
                response = await client.get(url, params=params, headers=headers)
            except httpx.HTTPError as exc:
                raise SensorsAPIError(f"Cannot reach sensors.AFRICA: {exc}") from exc

            if response.status_code in (401, 403):
                raise SensorsAPIError(
                    "sensors.AFRICA rejected the API token. Check it on the Settings page.",
                    401,
                )
            if response.status_code == 429:
                if attempt == 2:
                    raise SensorsAPIError(
                        "sensors.AFRICA rate limit reached. Try again in a minute.", 429
                    )
                wait = min(float(response.headers.get("Retry-After", "5") or 5), 30.0)
                logger.warning("Rate limited by sensors.AFRICA, retrying in %.0fs", wait)
                await asyncio.sleep(wait)
                continue
            if response.status_code >= 400:
                logger.error("sensors.AFRICA %s returned %s", url, response.status_code)
                raise SensorsAPIError(
                    f"sensors.AFRICA returned HTTP {response.status_code} for this query."
                )
            try:
                return response.json()
            except ValueError as exc:
                raise SensorsAPIError("sensors.AFRICA returned a non-JSON response.") from exc
        raise SensorsAPIError("sensors.AFRICA did not answer. Try again later.")

    # ------------------------------------------------------------------- nodes

    async def get_nodes(self) -> list[dict[str, Any]]:
        """Public node list. No token required."""
        cached = self._cache_get("nodes")
        if cached is not None:
            return cached
        payload = await self._get("nodes/list-nodes/", auth=False)
        if isinstance(payload, dict):
            nodes = payload.get("nodes") or payload.get("results") or []
        else:
            nodes = payload or []
        nodes = [node for node in nodes if isinstance(node, dict)]
        self._cache_set("nodes", nodes)
        return nodes

    @staticmethod
    def _node_city(node: dict[str, Any]) -> tuple[str, str]:
        city = (node.get("location") or {}).get("city") or {}
        name = (city.get("name") or "").strip()
        slug = (city.get("slug") or "").strip() or slugify(name)
        return name, slug

    async def get_cities(self) -> list[dict[str, Any]]:
        cached = self._cache_get("cities")
        if cached is not None:
            return cached
        cities: dict[str, dict[str, Any]] = {}
        try:
            nodes = await self.get_nodes()
        except SensorsAPIError:
            logger.exception("Cannot load the public node list")
            return []
        for node in nodes:
            name, slug = self._node_city(node)
            if not slug:
                continue
            entry = cities.setdefault(
                slug,
                {"slug": slug, "name": name or slug.title(), "station_count": 0},
            )
            entry["station_count"] += 1
        result = sorted(cities.values(), key=lambda item: item["name"].lower())
        self._cache_set("cities", result)
        return result

    async def get_stations(self, city_slug: str | None = None) -> list[dict[str, Any]]:
        cache_key = ("stations", city_slug or "")
        cached = self._cache_get(cache_key)
        if cached is not None:
            return cached
        try:
            nodes = await self.get_nodes()
        except SensorsAPIError:
            logger.exception("Cannot load the public node list")
            return []

        stations: list[dict[str, Any]] = []
        for node in nodes:
            city_name, slug = self._node_city(node)
            if city_slug and slug != city_slug:
                continue
            stats = node.get("stats") or []
            sensor_ids = sorted(
                {int(stat["sensor_id"]) for stat in stats if stat.get("sensor_id") is not None}
            )
            if not sensor_ids:
                continue
            meta = node.get("node") or {}
            location = node.get("location") or {}
            stations.append(
                {
                    "id": meta.get("id") or node.get("id"),
                    "uid": meta.get("uid") or node.get("uid"),
                    "name": location.get("name") or node.get("name") or f"Node {meta.get('id')}",
                    "city": city_name,
                    "city_slug": slug,
                    "latitude": location.get("latitude"),
                    "longitude": location.get("longitude"),
                    "sensor_ids": sensor_ids,
                    "value_types": sorted(
                        {stat.get("value_type") for stat in stats if stat.get("value_type")}
                    ),
                    "last_seen": node.get("last_data_received_at"),
                }
            )
        stations.sort(key=lambda item: (item["name"] or "").lower())
        self._cache_set(cache_key, stations)
        return stations

    # -------------------------------------------------------------- statistics

    @staticmethod
    def _normalise_point(point: dict[str, Any]) -> dict[str, Any]:
        def number(field: str) -> float | None:
            value = point.get(field)
            try:
                return None if value is None else float(value)
            except (TypeError, ValueError):
                return None

        return {
            "start": point.get("start_datetime"),
            "end": point.get("end_datetime"),
            "average": number("average"),
            "minimum": number("minimum"),
            "maximum": number("maximum"),
        }

    async def get_air_stats(
        self,
        city: str,
        start: date,
        end: date,
        interval: str = "day",
        value_types: list[str] | None = None,
    ) -> dict[str, list[dict[str, Any]]]:
        """Aggregated air statistics per value type, newest first from the API."""
        value_types = value_types or ["P2"]
        cache_key = (
            "stats", city, start.isoformat(), end.isoformat(), interval, tuple(value_types)
        )
        cached = self._cache_get(cache_key)
        if cached is not None:
            return cached

        series: dict[str, dict[str, dict[str, Any]]] = {vt: {} for vt in value_types}
        page = 1
        while page <= 60:
            payload = await self._get(
                "data/stats/air/",
                {
                    "city": city,
                    "from": start.isoformat(),
                    "to": end.isoformat(),
                    "interval": interval,
                    "value_type": ",".join(value_types),
                    "page": page,
                    "page_size": 500,
                },
            )
            results = payload.get("results") or []
            for group in results:
                for value_type in value_types:
                    for point in group.get(value_type) or []:
                        normalised = self._normalise_point(point)
                        if normalised["start"]:
                            series[value_type][normalised["start"]] = normalised
            if not results or not payload.get("next"):
                break
            page += 1

        ordered = {
            value_type: sorted(points.values(), key=lambda item: item["start"])
            for value_type, points in series.items()
        }
        self._cache_set(cache_key, ordered)
        return ordered

    # ---------------------------------------------------------------- readings

    async def iter_readings(
        self,
        sensor_id: int,
        start,
        end,
        max_rows: int | None = None,
    ):
        """Yield raw readings for one sensor, newest first, following the cursor."""
        limit = settings.export_max_rows if max_rows is None else max_rows
        params: dict[str, Any] = {
            "format": "json",
            "sensor": sensor_id,
            "sensor__public": "true",
            "timestamp__gte": start.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "timestamp__lte": end.strftime("%Y-%m-%dT%H:%M:%SZ"),
        }
        emitted = 0
        while True:
            payload = await self._get("data/", params)
            results = payload.get("results") or []
            for reading in results:
                yield reading
                emitted += 1
                if emitted >= limit:
                    return
            next_link = payload.get("next")
            if not results or not next_link:
                return
            # Rebuild the cursor as query parameters. The API may hand out http links.
            params = dict(parse_qsl(urlparse(next_link).query))
            params["format"] = "json"

    async def get_auth_token(self, username: str, password: str) -> str:
        """Exchange a sensors.AFRICA username and password for an API token."""
        client = await self._http()
        url = f"{self.root}/get-auth-token/"
        try:
            response = await client.post(
                url,
                json={"username": username, "password": password},
                headers=self._headers(auth=False),
            )
        except httpx.HTTPError as exc:
            raise SensorsAPIError(f"Cannot reach sensors.AFRICA: {exc}") from exc

        if response.status_code >= 400:
            message = "sensors.AFRICA rejected the credentials."
            try:
                detail = response.json()
            except ValueError:
                detail = None
            if isinstance(detail, dict):
                errors = (
                    detail.get("non_field_errors")
                    or detail.get("detail")
                    or detail.get("error")
                )
                if errors:
                    message = str(errors[0] if isinstance(errors, list) else errors)
            raise SensorsAPIError(message, 401 if response.status_code < 500 else 502)

        try:
            payload = response.json()
        except ValueError as exc:
            raise SensorsAPIError("sensors.AFRICA returned a non-JSON response.") from exc
        token = payload.get("token") or payload.get("key") or payload.get("auth_token")
        if not token:
            raise SensorsAPIError("sensors.AFRICA did not return a token.")
        return str(token)

    async def check_connection(self) -> bool:
        try:
            await self.get_nodes()
            return True
        except SensorsAPIError:
            return False
