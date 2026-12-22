# Sensors.AFRICA Dashboard

A dashboard for the Afri-SET team. View and download air quality data from the
[sensors.AFRICA API v2](https://api.sensors.africa/docs/).

## Views

| Page | What it shows |
|------|---------------|
| Yearly `/` | Average value per month for a range of years, a daily value and temperature scatter plot, and max/min/average cards. |
| Monthly `/monthly` | Daily minimum and maximum ranges for two months on the same day axis. |
| Daily `/daily` | Hourly ranges for one day, plus raw readings per station. |
| FAQs `/faqs`, About `/about` | Short help text. |
| Settings `/settings` | API token and base URL. |

Every page has a **Download** row that saves the data on screen as CSV or JSON.
The Daily page also downloads the raw readings of one station for one day.

## Quick start

```bash
python -m venv venv && source venv/bin/activate
pip install -r requirements.txt
cp .env.example .env        # Set API_TOKEN
uvicorn app.main:app --reload
# Open http://localhost:8000
```

The token is kept in the server process memory. You can paste it on the Settings
page instead of using `.env`. A token in `.env` is loaded at startup.

Get a token from <https://sensors.africa>, or create one on the Settings page
with your sensors.AFRICA username and password.

## JSON API

| Endpoint | Description |
|----------|-------------|
| `GET /api/health` | Status, API reachability, token present |
| `GET /api/stations?city=accra` | Cities and stations from the public node list |
| `GET /api/summary?city=&from=&to=&interval=&value_type=&units=` | Aggregated series |
| `GET /api/yearly?city=&value_type=&units=&from_year=&to_year=` | Monthly averages per year and daily scatter |
| `GET /api/monthly?city=&value_type=&units=&month_a=&month_b=` | Daily ranges for one or two months |
| `GET /api/daily?city=&value_type=&units=&date=` | Hourly ranges for one day |
| `GET /api/download/readings?sensor_id=&start=&end=&format=csv\|json` | Raw readings of one sensor |

`interval` is `hour`, `day` or `month`. `value_type` is `P0`, `P1`, `P2`,
`humidity` or `temperature`. `units` is `aqi` (default) or `raw` (µg/m³).

PM values are converted to the US EPA AQI. The statistics endpoint supports P1,
P2, humidity and temperature; PM10 (P0) is available in raw downloads.

## Development

```bash
pytest tests/ -v       # tests
ruff check .           # lint (CI runs this)
docker compose up --build
```

## Configuration

All settings come from environment variables (see `.env.example`):

| Variable | Default | Purpose |
|----------|---------|---------|
| `API_TOKEN` | empty | sensors.AFRICA token |
| `API_BASE_URL` | `https://api.sensors.africa/v2` | API root |
| `CACHE_TTL_SECONDS` | `3600` | Cache for node list and statistics |
| `REQUEST_TIMEOUT_SECONDS` | `45` | HTTP timeout |
| `EXPORT_MAX_ROWS` | `100000` | Cap for one raw download |
| `RATE_LIMIT` | `120/minute` | Per client, on the data endpoints |
| `CORS_ORIGINS` | empty | Comma separated origins; empty disables CORS |
| `LOG_LEVEL` | `INFO` | Logging level |

## Layout

```
app/
├── api/routes.py          JSON endpoints
├── api/schemas.py         Pydantic models
├── services/sensors_client.py  API client, pagination, cache
├── services/aqi.py        Concentration to AQI
├── services/analytics.py  Series shaping for charts and exports
├── static/css, static/js  Layout, charts, downloads
├── templates/             Pages
├── config.py              Settings
├── limits.py              Rate limiter
└── main.py                App factory and pages
```
