# Repository Guidelines

## Project Structure & Module Organization

`
SA-dap/
├── app/                    # Main application package
│   ├── api/               # API routes and schemas
│   │   ├── routes.py      # FastAPI route handlers
│   │   └── schemas.py     # Pydantic models for requests/responses
│   ├── services/          # External service clients
│   │   └── sensors_client.py  # Sensors.AFRICA API client
│   ├── static/            # Static assets (CSS, JS)
│   ├── templates/         # Jinja2 HTML templates
│   ├── config.py          # Pydantic Settings (env-driven config)
│   └── main.py            # FastAPI app factory & lifespan
├── tests/                 # Pytest test suite
│   └── test_api.py        # API endpoint tests
├── docs/                  # Deployment guides
├── .github/workflows/     # CI pipelines (lint, test, build)
├── requirements.txt       # Python dependencies
├── docker-compose.yml     # Local Docker setup
├── Dockerfile             # Container image
└── .env.example           # Environment variable template
`

## Build, Test, and Development Commands

| Command | Purpose |
|---------|---------|
| python -m venv venv && source venv/bin/activate | Create & activate virtual environment |
| pip install -r requirements.txt | Install dependencies |
| cp .env.example .env | Configure environment (add API_TOKEN) |
| uvicorn app.main:app --reload | Run dev server at http://localhost:8000 |
| pytest tests/ -v | Run test suite with verbose output |
| uff check . | Lint code (run in CI) |
| docker-compose up --build | Build & run with Docker |

## Coding Style & Naming Conventions

- **Python**: Follow PEP 8, enforced by **Ruff** (CI step). 4-space indentation.
- **Type hints**: Required on all public functions; use rom __future__ import annotations.
- **Naming**: snake_case for functions/variables, PascalCase for classes, UPPER_SNAKE for constants.
- **Async**: Use sync def for I/O-bound functions; prefer httpx.AsyncClient.
- **Config**: All settings via pydantic-settings in pp/config.py (env vars prefixed with APP_).
- **Logging**: Use stdlib logging with module-level logger = logging.getLogger(__name__).

## Testing Guidelines

- **Framework**: pytest + pytest-asyncio + pytest-mock.
- **Coverage**: Aim for ≥ 80% on API routes and services.
- **Naming**: Test files 	est_*.py; test functions 	est_<feature>_<scenario>.
- **Fixtures**: Shared fixtures in conftest.py (or inline for single-file suites).
- **Mocking**: Patch at the import site (e.g., patch('app.api.routes.get_sensors_client')).
- **Run locally**: pytest tests/ -v (requires .env or mocks for API token).

## Commit & Pull Request Guidelines

- **Commits**: Conventional Commits (eat:, ix:, docs:, efactor:, 	est:, chore:).
- **Scope**: Optional but encouraged (eat(api): add export endpoint).
- **PR Requirements**:
  - Clear description of changes and motivation
  - Link related issue (Closes #123)
  - All CI checks pass (lint, test, build)
  - Screenshots for UI changes
  - Update docs/README if behavior changes

## Security & Configuration Tips

- **Never commit .env** — contains API_TOKEN for Sensors.AFRICA API.
- **Token management**: Stored in-memory via /settings page; not persisted to disk.
- **Rate limiting**: slowapi enabled globally (10 req/s per IP by default).
- **CORS**: Configure CORS_ORIGINS in .env for production.
- **Docker**: Runs as non-root user; healthcheck at /health.
