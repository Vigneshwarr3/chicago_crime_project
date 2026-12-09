# Chicago Crime Project

A dashboard for Chicago crime data that shows where crime happens, how it changes over time, and how many crimes to expect in the coming days. It also has a chat assistant that answers questions about the data in plain English.

Live site: https://chicagocrimeproject.vigneshwarr.com

## What it does

- **Forecast** (`/`): predicted daily crime counts for each area, by total and by crime type, on a map and in trend charts.
- **Analytics** (`/analytics`): KPIs, arrest rates, crime-type breakdowns and time-of-day / day-of-week heatmaps.
- **Chat** (`/chat`): ask questions such as "How many thefts were there in Lincoln Park last month?" and get an answer, the data behind it and a chart.
- **Architecture** (`/architecture`): how the pieces fit together, written for non-engineers.

## How it works

```
City of Chicago open data (Socrata)
        │  nightly Airflow DAGs
        ▼
MinIO (raw files) ──► Spark + Iceberg (clean, aggregate) ──► PostgreSQL / Neo4j
                                                                   │
                     LightGBM models (tracked in MLflow) ──────────┤
                                                                   ▼
                    FastAPI backend (/api)   RAG service (/rag-api)
                                   └───────┬───────┘
                                           ▼
                              React frontend (nginx)
```

- **Data pipeline:** Airflow DAGs pull new records nightly, validate them with Great Expectations, store raw Parquet in MinIO and build cleaned daily counts with Spark. The DAGs live in the sibling `airflow/` folder, not in this repo.
- **Forecasting:** one LightGBM model per area type (Poisson objective), trained and versioned in MLflow. They beat a "same day last week" baseline by about 25% MAE. See [backend/reports/evaluation_report.md](backend/reports/evaluation_report.md).
- **Chat assistant:** a LangGraph agent plans each question and routes it to a specialist: Cypher over a Neo4j graph of the last five years (through an MCP server), read-only SQL over the full history in Postgres, stored forecasts, or a vector-searched knowledge base. It uses at most three LLM calls per question (Groq `gpt-oss-120b`). The design is in [rag/DESIGN.md](rag/DESIGN.md).

## Repository layout

| Folder | What's in it |
|---|---|
| [backend/](backend/) | FastAPI API, ML training/prediction code (`ml/`), Alembic migrations, tests, Docker Compose for the whole stack |
| [frontend/](frontend/) | React 18 + TypeScript + Vite app (Leaflet maps, Recharts, Vega-Lite charts), served by nginx |
| [rag/](rag/) | Chat assistant service: FastAPI + LangGraph, Neo4j/Postgres tools, knowledge corpus |
| [.github/workflows/](.github/workflows/) | CI: ruff, black and pytest for the backend |

## Running locally

Prerequisites: Python 3.12, [uv](https://docs.astral.sh/uv/), Node 20+, and the Postgres, MinIO, Neo4j and MLflow services the app reads from (the compose file expects them on the external `data-infra-network` Docker network).

**Backend**

```bash
cd backend
cp .env.example .env          # fill in Postgres and MinIO credentials
uv sync
uv run uvicorn chicago_crime_backend.main:app --reload --port 8000
```

**Chat service**

```bash
cd rag
uv sync
uv run uvicorn chicago_crime_rag.api:app --reload --port 9540
```

It needs `GROQ_API_KEY`, Neo4j MCP, Postgres and embeddings settings in its environment (see `rag/src/chicago_crime_rag/config.py`).

**Frontend**

```bash
cd frontend
npm install
npm run dev                   # http://localhost:5173, proxies /api → :8000 and /rag-api → :9540
```

**Everything in Docker**

```bash
cd backend
docker compose up -d --build  # backend, frontend (127.0.0.1:9534), rag, mlflow
```

## Tests and linting

```bash
cd backend && uv run ruff check . && uv run black --check . && uv run pytest -q
cd rag && uv run pytest -q
cd frontend && npm run lint && npm run build
```

## Backend API

| Endpoint | Returns |
|---|---|
| `GET /api/health` | Service health |
| `GET /api/stats/summary` | Record counts and date range |
| `GET /api/map/{granularity}` | GeoJSON boundaries with crime counts / forecasts |
| `GET /api/trend/{granularity}` | Actual vs. predicted daily counts |
| `GET /api/analytics` | Arrests, crime types, temporal patterns |
| `GET /api/studio/{area_type}` | Per-area forecast snapshot |

The chat service exposes `POST /rag-api/chat` (server-sent events), `POST /rag-api/feedback` and `GET /rag-api/health`.

## Data source

[Chicago Police Department crime data](https://data.cityofchicago.org/Public-Safety/Crimes-2001-to-Present/ijzp-q8t2), 2001 to present, published on the City of Chicago open data portal.
