# CLAUDE.md — Chicago Crime Dashboard / Prediction Platform

Progress tracker for the work extending the existing Chicago Crime data
pipeline with a FastAPI backend, ML prediction pipeline, and React frontend.
Updated as work proceeds — treat this as the source of truth for "what's
already here" before re-auditing from scratch.

## Real repo/folder layout (as of 2026-09-22 — differs from original plan!)

Everything lives under `/home/vicky/vscode_storage/`, **not** nested inside
`chicago_crime_project/` as originally assumed:

```
/home/vicky/vscode_storage/
├── airflow/              # Airflow DAGs — bind-mounted straight into the live containers
├── chicago_crime_project/  # git repo (github.com/Vigneshwarr3/chicago_crime_project) — currently just README.md + .gitignore
├── docker/                # ALL compose files (airflow, postgres, minio, spark-jupyter, vault) + Vault agent config
├── minio/                 # live MinIO server data dir (bind-mounted into the minio container)
├── notebooks/             # empty
├── scripts/               # real ETL scripts (source of truth, manually kept in sync with airflow/ copies) + checked-in .venv
├── spark/                 # empty except an empty jars/ dir — NOT used anywhere
└── sql_chatbot/           # separate git repo (github.com/Vigneshwarr3/sql_chatbot) — a COMPLETE, deployed text-to-SQL agent
```

`docker/`, `minio/`, `notebooks/`, `scripts/`, `spark/`, `sql_chatbot/` are
**siblings** of `chicago_crime_project/`, not children of it. Open decision:
whether to `git mv` them into `chicago_crime_project/` to match the intended
layout, or scaffold `backend/`/`frontend/` at the `vscode_storage/` root
instead. See "Open decisions" below.

## Live infrastructure (docker, `sudo docker ps`)

| Container | Image | Ports | Notes |
|---|---|---|---|
| `airflow_webserver` / `airflow_scheduler` | `custom-airflow-spark:2.7.1` | 9509→8080 | dags volume = `/home/vicky/vscode_storage/airflow` |
| `postgres_db` | `postgres:15` | 5432 | hosts multiple logical DBs: `cars_db` (compose default, unrelated car-api project), `chicago_crime`, `chicago_crime_new` |
| `minio` | `quay.io/minio/minio` | 9500 (API) / 9501 (console) | data dir = `/home/vicky/vscode_storage/minio` |
| `vault` / `vault_agent` | `hashicorp/vault:1.18.5` | 9511 | renders `docker/vault/rendered/*.env` from templates — **`docker/vault/token` root token sits in plaintext on disk** |
| `jupyter_notebook` | `jupyter/all-spark-notebook` | 9503 | |
| `sql-agent-web` | local build | 9533 | the deployed sql_chatbot production web app |
| `portainer`, `car-api-container` | — | — | unrelated to this project |

## Airflow — DAGs (updated 2026-09-23, see Session 4 for full history)

**Superseded:** the "2 DAGs" / duplicate-raw-fetch issue described below was
real as of 2026-09-22 but has since been resolved — see "Bronze
consolidation" and "Bronze DAG rename" in Session 4. Left in place as
historical record of the original finding; do not act on the "known issue"
below, it no longer applies.

Confirmed via `airflow/` source + scheduler logs through 2026-09-22 (no third
DAG source exists; a `chicago_crime_etl_minio_dag.py` shows up only as stale
`.pyc`/log residue from an earlier rename).

1. **`chicago_crime_raw_to_minio_dag`** (`chicago_crime_dag.py`)
   Socrata → MinIO bronze only, plus a Great Expectations check. Uses
   `chicago_crime_scripts/bronze/bronze_ingest_chicago_crime.py`.
   Schedule `30 0 * * *`, start `2025-02-17`, writes to
   `s3a://chicago-crime-data-nlp/raw/year=/month=/day=/crime_data_YYYYMMDD.parquet`.
   Does **not** touch Postgres.

2. **`chicago_crime_etl_dag`** (`chicago_crime_etl_dag.py`)
   Full 3-task pipeline: `ingest_raw` → `clean_raw` → `load_to_postgres`.
   Uses `raw_data_ingest.py` / `clean_raw_data.py` / `minio_to_postgres.py`
   (identical copies live in both `airflow/` and top-level `scripts/`).
   Schedule `30 1 * * *`, start `2026-05-11`. Writes raw to the **same**
   `chicago-crime-data-nlp/raw/...` path pattern as DAG #1, then
   `processed/...`, then upserts into Postgres `chicago_crime_new.crime_incidents`
   (idempotent delete-by-`PROCESS_DATE` + insert).

**⚠️ Known issue, RESOLVED (see Session 4):** both DAGs independently
fetched/wrote the same raw partition path in the same bucket, ~1h apart, both
`catchup=True`. DAG #1 was deleted; DAG #2 (now renamed to
`chicago_crime_bronze_etl_dag`) is the single source of bronze/raw data.

**⚠️ Hardcoded credentials:** both DAG files bake in real fallback defaults
(Socrata API key, Postgres password `admin@123`, host IPs) via
`Variable.get(..., default_var=os.getenv(..., "<real value>"))`. Works today
because Airflow Variables aren't set, but the secrets live in source. Not
fixed — flagged only.

Confirmed answer to "can new DAGs show up in the already-running container
without spinning up a new one": **yes, already true today.** `docker/airflow-docker.yaml`
bind-mounts `/home/vicky/vscode_storage/airflow` → `/opt/airflow/dags` for
`airflow-scheduler` and `airflow-webserver`. Any `.py` file dropped into that
host folder is picked up by the existing containers automatically (scheduler
DAG-file-processor polls periodically) — no compose changes needed.

## MinIO buckets

- `chicago-crime-data` — 1,371 files. `raw/` + a separate `aggregated/`
  and `agg/` + `boundaries/` prefix, partitioned `year=2001..2025/month=01..12`.
  Looks like an older/legacy bucket (not written by either currently-scheduled DAG).
- `chicago-crime-data-nlp` — 4,898 files. `raw/` and `processed/`,
  partitioned `year=/month=/day=`, `2020`-present. This is the bucket both
  live DAGs actually write to today, despite the misleading `-nlp` name and
  despite DAG docstrings referring to `chicago-crime-data` in prose.

## Postgres

Two logical databases relevant to this project on the same `postgres_db`
container:
- `chicago_crime` — flat single table, used by the Python/LangGraph sql_agent
  eval framework in `sql_chatbot/`.
- `chicago_crime_new` — normalized schema (`crime_incidents` fact table +
  `district_names`/`community_area_names`/`ward_names` lookups), used by the
  production `sql_chatbot/web` app **and** written by `chicago_crime_etl_dag`.
  This is almost certainly the "existing cleaned crime data table" for the
  predictions migration — **schema not yet pulled, pending user confirmation
  on how to connect** (see Open decisions).

## sql_chatbot/ — NOT partial work, it's a finished, deployed product

Full audit: this is a **complete, evaluated, already-deployed text-to-SQL
agent**, live at text2sql.vigneshwarr.com (Cloudflare Tunnel), currently
running as the `sql-agent-web` container. Own git repo + GitHub Actions
deploy-on-push workflow. Already has its own `CLAUDE.md`.

Architecture: LangGraph pipeline (relevance check → schema fetch → generate
SQL via Groq Llama-3.3-70B → validate/retry → run → synthesize answer).
**No embeddings, no vector store, no chunked-document retrieval** — this is
schema-introspection text-to-SQL, not RAG in the pgvector sense the original
plan assumed. Two independent implementations (Python/LangGraph targeting
`chicago_crime`, TypeScript in `web/` targeting `chicago_crime_new`) that
must be kept in sync manually per its own CLAUDE.md.

Prompt-engineering eval harness included (4 staged prompts, scored 62%→74%
exact-match accuracy across 100 hand-labeled questions).

## Vault — scaffolding already exists for exactly this next phase

`docker/vault/templates/*.ctmpl` + `docker/vault/rendered/*.env` already
define (but nothing is built/running yet — no compose files, no containers,
no app code found anywhere in the tree):
- **`backend-service`** — `CHICAGO_ANALYTICS_DB_{HOST,PORT,NAME,USER,PASSWORD}`,
  `GEOJSON_PATH`, `CORS_ORIGINS`. Currently rendered value of
  `CHICAGO_ANALYTICS_DB_NAME` is `car_db` — **stale, points at the unrelated
  car-api project's database, not a real chicago-crime DB.** Needs a real
  Vault secret written before this is usable.
- **`rag-api`** — `GROQ_API_KEY`, `MISTRAL_API_KEY`, `LANGSEARCH_API_KEY`,
  `NEO4J_USERNAME`/`PASSWORD`, `NEO4J_MCP_URL`, `CHECKPOINT_POSTGRES_URI`,
  Langfuse keys. Implies a **Neo4j graph-RAG** design (there are also
  unwired `chicago_crime_scripts/gold/build_gold_neo4j_nodes_edges.py`,
  `ensure_neo4j_indexes.py` scripts sitting in `airflow/`, not called by
  either live DAG) — a different shape than a pgvector-embeddings RAG chatbot.
- `mlflow`, `langfuse`, `neo4j` env templates also exist, also unbuilt.

This suggests Step 5 ("RAG chatbot") may already have been scoped elsewhere
as a Neo4j graph-RAG `rag-api` service rather than pgvector — **needs
confirmation with the user**, see Open decisions.

## Other findings

- `spark/` is genuinely empty (just an empty `jars/` dir) — not used by
  either live DAG or anything else found. Safe to ignore/repurpose.
- `chicago_crime_scripts/{bronze,silver,gold,gold_ml}/` and `great_expectations/`
  inside `airflow/` implement a much bigger medallion-architecture pipeline
  (BigQuery gold layer, Neo4j graph, Iceberg ML features, risk-scoring
  ML train/score/drift scripts) than either currently-scheduled DAG actually
  uses. Only `bronze_ingest_chicago_crime.py` (via DAG #1) and Great
  Expectations `bronze` validation are wired up; everything else in `gold/`,
  `gold_ml/`, `silver/` is unreferenced by any DAG — leftover/WIP, not active.
- `/home/vicky/chicago-crime-api` and `/home/vicky/chicago.py` (a directory,
  despite the `.py` name) exist directly in the home dir, outside both
  `airflow/` and `chicago_crime_project/` — a stray Node/Express + Groq +
  pg API project, not part of this project. Not investigated further; flagged
  only.

## Decisions (resolved 2026-09-22)

1. **Directory layout**: `scripts/`, `notebooks/`, `spark/` moved into
   `chicago_crime_project/` (git-staged, not yet committed). `docker/` and
   `minio/` **stay at `vscode_storage/` root, untouched** — moving them
   would require rewriting the absolute host paths in the compose yaml files
   that the *running* `minio` container is bind-mounted from, for marginal
   benefit. `sql_chatbot/` **stays at `vscode_storage/` root, untouched** —
   it has its own git repo and a GitHub Actions deploy workflow that SSHes
   into this machine (`100.90.162.48`, Tailscale) and hardcodes
   `cd ~/vscode_storage/sql_chatbot/web`; moving it would break the next
   production deploy. `airflow/` was never in scope to move (intentionally
   external per the original project description).
2. **Postgres access**: approved — using local `sudo docker exec postgres_db
   psql` for **read-only** schema introspection only. No live migration
   without separately confirming real connection details are still these
   local ones (they're the same machine, so likely yes, but not assumed).
3. **RAG chatbot scope** (future phase, not blocking Steps 3/4/6): Neo4j
   graph-RAG, matching the existing `rag-api` Vault scaffolding — not
   pgvector, not an extension of `sql_chatbot`. Relevant when we get to
   building the chatbot itself; doesn't change the Alembic migration, which
   still enables pgvector per the original spec (useful for the ML
   prediction pipeline regardless of the chatbot's retrieval architecture).
4. **Vault integration**: not yet decided — revisit when backend/ config
   loading is implemented.

## Postgres schema (read-only, via `sudo docker exec postgres_db psql`)

`postgres_db` hosts 4 relevant databases: `cars_db` (unrelated car-api
project), `chicago_crime` (flat table, Python sql_agent eval only),
`chicago_crime_new` (the real target — normalized schema, 1,576,569 rows in
`crime_incidents` as of 2026-09-22), plus `postgres`/template dbs. A role
`rupesh` has grants on `chicago_crime` — someone else has/had access; not
investigated further.

`chicago_crime_new.crime_incidents`: 38 columns, all UPPERCASE, all
nullable, **no primary key, no indexes at all**. Lookup tables
`district_names` (`district_id varchar(3)` PK), `community_area_names`
(`community_area_id varchar(2)` PK), `ward_names` (`ward_id varchar(2)` PK)
all have proper PKs. Only `plpgsql` extension installed — clean slate for
the migration.

**Blocker found and reported, not fixed:** the running `postgres_db`
container is the plain `postgres:15` Debian image — `postgis` and `vector`
extensions are **not available at all** (`pg_available_extensions` returns
0 rows for both). The Alembic migration is written correctly and is
idempotent, but running it against this container will fail today. Fixing
this means swapping the image (e.g. a custom Dockerfile layering
`postgis/postgis:15-3.4` + the pgvector `.deb`, same pattern as the existing
`docker/Dockerfile.airflow`) — a live-container change, intentionally not
done without separate sign-off.

## Disk space incident (2026-09-22, resolved)

Mid-scaffolding, host disk hit **100% full (53MB/53GB free)** — pre-existing,
not caused by this work (found while `npm install` was failing). Root cause:
Docker images/volumes/build-cache, largely from unrelated past projects.
Freed **~8.7GB** with user sign-off: `docker volume rm` on 5 volumes with
zero container references (running or stopped) — `ollama` (4.92GB),
`sage_chatbot_ollama_data` (2.02GB), `sage_chatbot_mysql_data` (197MB),
`code_data_postgres_data` (69.5MB), `docker_airflow_postgres_data` (50MB) —
plus `docker builder prune` (1.46GB old build-cache layers). Nothing
attached to a running container (`postgres_db`'s real volume is
`docker_postgres_data`, untouched) was touched. Now at 8.3GB free / 84%
used — still worth periodic `docker system df` monitoring given the large
images in use (`jupyter/all-spark-notebook` 5.68GB, `vigneshwarr/car-api`
2.28GB).

## backend/ — scaffolded

`uv`-managed (chosen over poetry: single static binary, no separate Python
install needed, faster resolver, native lockfile — matches the "modern,
low-friction tooling" bar for a fresh subproject). Src-layout package
`chicago_crime_backend`.

- `src/chicago_crime_backend/core/config.py` — `pydantic-settings` Settings,
  field names mirror the exact env vars `chicago_crime_etl_dag.py` reads
  (`PG_HOST`/`PG_PORT`/`PG_USER`/`PG_PASSWORD`/`PG_DB`, `MINIO_*`), so the
  same `.env` can work for both if ever wired up. Defaults to `pg_db =
  chicago_crime_new`.
- `src/chicago_crime_backend/db/models.py` — SQLAlchemy `Prediction` model
  matching the migration exactly, including the `geography_type` CHECK.
- `src/chicago_crime_backend/db/session.py` — plain SQLAlchemy engine/session.
- `src/chicago_crime_backend/main.py` — minimal FastAPI app, CORS from
  `CORS_ORIGINS`, `/health` endpoint.
- `alembic/env.py` — wired to `Settings.database_url`, `target_metadata =
  Base.metadata`, so future `alembic revision --autogenerate` works against
  the real models.
- `alembic/versions/0a10d9a532c5_..._add_.py` — the Step 5 migration.
  `CREATE EXTENSION IF NOT EXISTS postgis/vector`, `CREATE TABLE IF NOT
  EXISTS predictions (id SERIAL PK, date DATE, geography_id VARCHAR(10),
  geography_type VARCHAR(20) CHECK IN ('district','ward','police_district'),
  predicted_count DOUBLE PRECISION, model_name VARCHAR(100), created_at
  TIMESTAMPTZ)` + a composite index on `(date, geography_type,
  geography_id)`. Every statement uses `IF NOT EXISTS` — genuinely
  idempotent at the SQL level, not just via Alembic's version table. Does
  not touch `crime_incidents`. **Not run** — blocked on the postgis/vector
  extension gap above; verified only via `alembic history` (no DB needed).
- `.env.example` — var names only, no real secrets.
- `tests/test_health.py` — smoke test via `TestClient`, passes.
- `ruff` + `black` configured in `pyproject.toml` (line-length 100,
  target-version py312), both clean (`ruff check .` / `black --check .`
  pass with zero findings after one auto-fix pass on the Alembic
  boilerplate).

## frontend/ — scaffolded

Vite + React 18 + TypeScript, deliberately pinned to **Vite 5** rather than
the current `npm create vite@latest` default (Vite 8, rolldown-based) —
Vite 8's native rolldown binding requires Node `^20.19.0 || >=22.12.0`, and
the host's actual Node is **18.19.1**, which is too old for it. Vite 5 has
no such requirement and runs on Node 18. `npm run build` and `npm run lint`
both verified clean.

**Note for the user:** the host had `node` (v18.19.1, via the Ubuntu
`nodejs` apt package) but **no `npm` at all** — Debian/Ubuntu split them
into separate packages and only `nodejs` was ever installed. I don't have
password sudo (only passwordless sudo for the `docker` binary specifically,
per `sudo -l`), so I couldn't `apt-get install npm` myself; I used a
throwaway Node 22 tarball in the scratch dir to run the scaffolding/install/
build/lint commands, then deleted it. **You'll need `sudo apt-get install -y
npm` (or equivalent) on the host before you can run `npm install`/`npm run
dev` yourself** — this only adds the `npm` package, doesn't touch the
existing `nodejs` 18.19.1.

`npm audit` reports 2 vulnerabilities (1 moderate, 1 high) from Vite 5's
transitive deps — not fixed (the suggested fix is `--force` to a breaking
major version, which would reintroduce the Node-version problem above).
Worth a look later, low urgency (dev-dependency surface, not runtime).

`.env.example` — just `VITE_API_BASE_URL`.

## Status

Steps 1–2 (audit) complete. Directory reorg done (`scripts/`, `notebooks/`,
`spark/` moved; `docker/`, `minio/`, `sql_chatbot/` deliberately left in
place). `backend/` and `frontend/` scaffolded (Step 3/4/6 done: uv project,
FastAPI skeleton, `.env.example` × 2, pre-commit ruff+black scoped to
`backend/`, GitHub Actions CI for `backend/`). Alembic migration written
(Step 5) but **not run** — blocked on the postgres_db image lacking
postgis/vector extensions. Disk-space emergency hit mid-session and
resolved (~8.7GB reclaimed). All new files `git add`-ed, **not committed**
(per standing instruction: only commit when explicitly asked).

Not started: actually running the migration (needs the Postgres image
fixed first + explicit go-ahead), ML pipeline code, RAG chatbot (Neo4j
graph-RAG, deferred), Vault integration for `backend/`.

## Session 2 (2026-09-22, continued): FastAPI read path

**Re-verified before writing code (per user instruction, "don't touch the
scaffold" — this was read-only) — the predictions table / postgis / vector
premise from session 1's status did not hold:** `chicago_crime_new` still
has zero extensions beyond `plpgsql` and no `predictions` table exists in
any of the 4 databases on `postgres_db`. The container is still the exact
same image (`sha256:cafbe13c...`, unchanged since session 1). User decision:
**leave it, revisit later** — nothing in this session's 2 endpoints touches
`predictions` anyway. Still blocking for ML work whenever that starts.

**Granularity mapping resolved:** the endpoint spec's `district | ward |
police_district` doesn't correspond 1:1 to real columns — `crime_incidents`
only has `DISTRICT` (=police district), `WARD`, `COMMUNITY_AREA`. Decision:
`district` → `COMMUNITY_AREA`, `ward` → `WARD`, `police_district` →
`DISTRICT`. Encoded as `GRANULARITY_CONFIG` in `services/map_service.py`.

**Boundary GeoJSON already existed** — `minio/chicago-crime-data/boundaries/`
has `police_districts.geojson` (25 features incl. 3 fragments for disbanded
district "31" — same crime_count repeated across fragments, not a bug),
`wards.geojson` (50), `community_areas.geojson` (77), uploaded by
`scripts/download_boundaries_socrata.py`. No new boundary source needed.
ID formats: `police_districts.dist_num` is unpadded ("17") vs
`crime_incidents.DISTRICT` zero-padded ("007") — map_service casts both to
`Integer` to sidecar the mismatch; ward/community_area already match unpadded.

**Bug fixed in `core/config.py`** (from session 1, not previously exercised):
`database_url` didn't URL-encode credentials — the real Postgres password
`admin@123` contains `@`, which broke connection-string parsing (the `@`
got parsed as the userinfo/host separator). Fixed with `urllib.parse.quote_plus`
on user+password. Found and fixed while wiring up the async engine, since
that's what first actually exercised this code path against the real DB.

**Structure added under `src/chicago_crime_backend/`** (all additive —
`db/models.py`/`db/session.py`/`core/config.py`'s existing fields untouched):
- `models/existing.py` — `crime_incidents`/`district_names`/`ward_names`/
  `community_area_names` as bare SQLAlchemy `Table` objects on a **standalone
  `MetaData()`**, deliberately not `db.models.Base.metadata`. Reason:
  `alembic/env.py`'s `target_metadata = Base.metadata` drives autogenerate;
  if these tables (only partially mapped — just the columns this API needs)
  shared that metadata, `alembic revision --autogenerate` would see "the DB
  has columns not in the model" and could propose dropping them. Separate
  metadata makes that impossible — Alembic never sees these tables at all.
- `db/async_session.py` — pooled async engine (`postgresql+psycopg`, which
  supports both sync and async off the same URL depending on
  `create_engine` vs `create_async_engine` — no new driver dependency
  needed). `pool_size=5, max_overflow=10`. Why pooling matters: a fresh
  connection per request means paying a TCP+auth handshake (tens of ms)
  every time, and each in-flight request holds its own Postgres backend
  process — under concurrent load that exhausts `max_connections`
  independent of actual query volume. Pooling amortizes the handshake once
  per pooled connection and bounds concurrent backend processes.
- `schemas/` — Pydantic response models (`stats.py`, `geojson.py`).
- `services/` — query logic, framework-agnostic (no FastAPI imports):
  `stats_service.py`, `map_service.py`, `boundary_service.py` (loads the 3
  boundary GeoJSON files from MinIO once at FastAPI startup via `lifespan`
  in `main.py`, cached in memory — these change roughly once a decade, so
  per-request MinIO round-trips would be pure waste and add a failure mode
  the endpoint doesn't need).
- `routers/` — HTTP-only concerns (path/query parsing, dependency
  injection, response_model), delegates all logic to `services/`. The
  separation: routers know about HTTP, services know about SQL/business
  logic and are unit-testable without spinning up FastAPI at all, models
  know about table shape. Nothing in `services/` imports `fastapi`.

**Endpoints:** `GET /health`, `GET /api/stats/summary` (total count, top-5
`CRIME_TYPE_CLEAN` by count, `MIN`/`MAX(INCIDENT_DATE)`), `GET
/api/map/{granularity}` (`Literal["district","ward","police_district"]` path
param — FastAPI 422s invalid values before the service layer ever runs).
All three verified against the real `postgres_db`/`minio` containers, not
just fixtures — see below.

**Tests (`tests/`)** — two deliberately different strategies, tradeoff
explained in `conftest.py`'s docstring: service-layer tests
(`test_stats_service.py`, `test_map_service.py`) run real query logic
against a seeded in-memory SQLite (`aiosqlite`) — fast, hermetic, but won't
catch Postgres-specific SQL (fine today: only portable COUNT/GROUP BY/
CAST/MIN/MAX; will need a real Postgres fixture once PostGIS/pgvector
queries exist). Router-layer tests (`test_stats_router.py`,
`test_map_router.py`) monkeypatch the service functions and hit the app via
`httpx.AsyncClient` + `ASGITransport` — no DB at all, just verifies
HTTP/schema behavior including the 422 on bad granularity. 7/7 passing.

**Dockerfile + docker-compose.yml** — single `backend` service only (no new
Postgres/MinIO containers), joins the existing external `data-infra-network`,
overrides `PG_HOST=postgres_db`/`MINIO_ENDPOINT=http://minio:9000` in
`environment:` (container-name DNS inside the network, vs. `localhost`/
Tailscale-IP defaults in `.env` for non-Docker local dev). **Built and run
end-to-end against the real `postgres_db`/`minio` containers on the real
network** — all 3 endpoints returned correct data (1,576,569 total crimes;
50/77/25 features respectively for ward/district/police_district), then the
test container and image were removed after verification. User needs to
`cp .env.example .env` and fill in `PG_PASSWORD`/MinIO keys before running
`docker compose up --build` themselves — that real `.env` was created
locally this session (gitignored, confirmed via `git check-ignore`) purely
to run these verifications and was not committed.

**Not done / deferred:** `predictions` table still doesn't exist (see
above), no endpoint reads it yet (none of this session's endpoints needed
to). ML prediction pipeline, RAG chatbot, Vault integration — still
untouched, unchanged from session 1.

## Session 3 (2026-09-22, continued): ML training pipeline + predict_daily + 3rd DAG

Stopped mid-way through DAG verification at the user's request, to resume
next session. Everything up through the FastAPI endpoint change is done,
tested, and verified live. The Airflow DAG's *code* is done and fixed up
from real bugs found by actually triggering it, but a full end-to-end DAG
run was not confirmed due to an unrelated, pre-existing Airflow issue — see
"Not yet verified" below. Nothing was left broken; a stuck test DagRun
needs cleanup next session (see "Cleanup needed").

### Predictions table — created (decision: minimal unblock, not full fix)

Re-verified at session start: still no `predictions` table, still no
postgis/vector (unchanged from sessions 1–2). This session's work is
*writing* to that table, so it was genuinely blocking — user chose to
create just the table now (its own columns don't need postgis/vector at
all; those were bundled into the original migration for unrelated future
work) rather than fixing the Postgres image first.

Modified `alembic/versions/0a10d9a532c5_..._add_.py` (never successfully
applied before — confirmed no `alembic_version` row existed — so this
wasn't rewriting deployed history): each `CREATE EXTENSION` now runs in
its own SAVEPOINT via a new `_try_create_extension()` helper and logs a
warning + continues if the extension isn't available, instead of aborting
the whole migration. Also fixed `alembic/env.py`: it was routing the real
DB URL through `config.set_main_option()`/`engine_from_config()`, and
configparser's `%`-interpolation chokes on the URL-encoded password
(`admin%40123`) — replaced with a plain `DATABASE_URL` module constant fed
straight to `create_engine()`, bypassing configparser entirely.

**Ran for real** against `chicago_crime_new`: extensions skipped with a
warning (as designed), `predictions` table created with its PK, check
constraint, and index all present. `alembic_version` now shows
`0a10d9a532c5`.

### MLflow — new tracking server, set up and working

- `backend/mlflow/Dockerfile` — `ghcr.io/mlflow/mlflow:v2.19.0` +
  `psycopg2-binary`/`boto3` (client pinned to the exact same `mlflow==2.19.0`
  in `pyproject.toml` — REST API differs across major versions, not worth
  the drift).
- `backend/mlflow/entrypoint.sh` — builds `--backend-store-uri` itself in
  Python (`urllib.parse.quote_plus`) rather than via a `command:` override
  in docker-compose.yml — the same `admin@123`-breaks-URL-parsing issue as
  `core/config.py`, hit again here and fixed the same way, since plain
  docker-compose variable substitution can't URL-encode.
- Backend store: new `mlflow` Postgres database on the same `postgres_db`
  server (`CREATE DATABASE mlflow` — additive, doesn't touch anything
  else). Artifact store: new `mlflow` MinIO bucket. Both match the pattern
  `docker/vault/templates/mlflow.env.ctmpl` already anticipated.
- `docker-compose.yml` gained an `mlflow` service + `image:
  chicago-crime-backend:latest` on the `backend` service (explicit stable
  tag — needed so `predict_daily_dag`'s `DockerOperator` has a fixed name
  to reference).
- Running at `http://localhost:5000` (host) / `http://mlflow:5000` (in
  `data-infra-network`). `MLFLOW_TRACKING_URI` added to `core/config.py`.

### Training pipeline — `src/chicago_crime_backend/ml/` — run for real, results in

- `features.py` — shared by training and `predict_daily.py` (same
  functions both places, so train-time and serve-time features can't
  drift). `day_of_week`/`is_weekend`/`month`/`year`/`is_holiday` (via the
  `holidays` package, US calendar) + `lag_1`/`lag_7`/`lag_14` +
  `rolling_mean_7`/`rolling_mean_28` (both shifted so no feature for a date
  ever sees that date's own count). Warm-up rows with insufficient
  lag/rolling history are dropped, not imputed to 0.
- `train.py` — **LightGBM chosen over XGBoost**: native pandas-categorical
  support for `geography_id` (no one-hot blowup, no false ordinality from
  integer-encoding), generally faster training, and a Poisson objective
  suited to non-negative right-skewed count data (used here —
  `objective="poisson"`). **One model per granularity** (not one model
  + geography_type as a feature): `geography_id` values collide across
  granularities (ward "7" ≠ police district "7"), and the three
  granularities sit at different count scales (77 small community areas vs.
  25 larger police districts) — separate models avoid both issues for
  negligible extra cost at this data size. **Time-based split** (last 60
  days held out, not random): a random split leaks through the lag/rolling
  features (a held-out row's neighbors would routinely be in the training
  set) and doesn't measure what production actually does (predict forward
  from known history).
- `report.py` — writes `backend/reports/evaluation_report.md`.
- **Real results** (2020-01-29 through 2026-09-11 data, 60-day holdout):
  district MAE 2.37 (naive lag-7 baseline 3.14, +24.6%), ward MAE 3.04
  (baseline 4.12, +26.1%), police_district MAE 4.85 (baseline 6.37, +23.9%).
  Models registered in MLflow as `crime_count_{granularity}`, aliased
  `@champion`.

### predict_daily.py — run for real, predictions verified in the table

`ml/predict_daily.py`: loads each granularity's `@champion` model, builds
one "tomorrow" feature row per geography (same `features.py` functions,
applied to a stub row appended to real history), predicts, writes into
`predictions` with `model_name='gbm_v1'`, idempotent delete-then-insert by
`(date, geography_type, model_name)` — same pattern
`chicago_crime_etl_dag`'s `load_to_postgres` already uses.

Hit and fixed one real bug: the "tomorrow" stub row used `pd.NA` for the
not-yet-known `count`, which silently turned `count` — and every lag/rolling
column derived from it — into `object` dtype after `pd.concat`, and
LightGBM rejects non-numeric dtypes outright. Fixed with a plain `float`
NaN + an explicit `.astype(float)` after concat.

**Ran for real**, twice (to confirm idempotency — 150 rows both times, not
300): 77 district + 50 ward + 23 police_district predictions written for
2026-09-23.

### FastAPI endpoint — updated, tested, verified live

`GET /api/map/{granularity}` gained an optional `?date=` query param.
`map_service.py`: `get_map_geojson()` tries `get_predictions_geojson()`
first when a date is given, falls back to the original
`get_crime_counts_geojson()` (all-time historical) otherwise — no date, a
past date (predictions are never backfilled), or a future date
`predict_daily_dag` hasn't reached yet. Every feature's `properties` now
includes `"source": "historical"|"prediction"` so callers can tell which
they got. Shared boundary/name-merging logic extracted into
`_build_feature_collection()` to avoid duplicating it between the two
paths.

`db/models.py`'s `Prediction` ORM class is used directly for this (unlike
`models/existing.py`'s pipeline-owned tables) — `predictions` **is**
Alembic-managed by us, so there's no metadata-isolation concern here.

Tests: extended `conftest.py`'s `sqlite_session` fixture to also create
`db.models.Base.metadata` (the `predictions` table) alongside
`existing_metadata`, added 6 new service tests (`get_predictions_geojson`
found/not-found, `get_map_geojson` fallback in all 3 cases) + rewrote the
router tests to target `get_map_geojson` (the router no longer calls
`get_crime_counts_geojson` directly) and added one asserting the `date`
query param is forwarded correctly. 13/13 passing.

**Verified live** via local uvicorn against the real DB: no date →
historical (46,347 for district 17); `?date=2026-09-23` → prediction
(18.9); `?date=2099-01-01` (no prediction exists) → falls back to
historical. All 3 granularities checked.

### Airflow DAG — `airflow/predict_daily_dag.py` — code done, 2 real bugs found and fixed, full run not yet confirmed

Pattern: `ExternalTaskSensor` (waits on `chicago_crime_etl_dag`'s
`load_to_postgres`), not a change to that DAG — keeps this addition fully
self-contained. `DockerOperator` runs the existing
`chicago-crime-backend:latest` image as a one-off container on
`data-infra-network`, rather than installing lightgbm/mlflow/scikit-learn
into the shared Airflow image (`Dockerfile.airflow`) that every other DAG
in this instance also runs on.

**Infra fix required and applied:** `DockerOperator` needs `docker.sock`
access, which was broken — the socket's actual group on this host is
`root` (this host uses snap Docker; there is no `docker` group at all), but
`docker/.env`'s `DOCKER_GID=1005` didn't correspond to anything real here
(pre-existing misconfiguration, not from this session). With user
confirmation: changed `DOCKER_GID=0` in `docker/.env`, recreated
`airflow-init`/`airflow-scheduler`/`airflow-webserver` (checked for
in-flight DAG runs first — none). **Verified fixed**: `docker ps` from
inside `airflow_scheduler` now works, both existing DAGs still parse with
no import errors and are unaffected.

**2 real bugs found by actually triggering the DAG (not just parsing it):**
1. `start_date=2026-09-23` (I'd set it to "tomorrow", conflating the DAG's
   own schedulability with the fact that predictions target tomorrow's
   date) blocked the DAG from being schedulable at all today. Fixed:
   `start_date=2026-09-22`.
2. The `ExternalTaskSensor`'s default behavior matches the *same*
   logical_date in the external DAG — but `chicago_crime_etl_dag` runs on
   `"30 1 * * *"` and this DAG on `"0 4 * * *"`, different anchor times, so
   their logical_dates land on the same calendar date but never exactly
   coincide. The sensor sat in `up_for_reschedule` forever until this was
   caught. Fixed with `execution_date_fn=lambda logical_date:
   logical_date.replace(hour=1, minute=30, ...)`, mapping onto
   `chicago_crime_etl_dag`'s own schedule time on the same date.

### Not yet verified: a full DAG run through both tasks

While testing the fix above (via `airflow dags trigger`, since `airflow
tasks test` — see next paragraph — doesn't work here), hit `max_active_runs
=1` contention from the earlier stuck run and went looking for a way to
clear it. **Stopped here at the user's request** before running the raw-SQL
cleanup that was in progress — no metadata DB writes happened (the command
was rejected pre-execution). So: `DockerOperator` + the fixed sensor have
**not yet been confirmed to run end-to-end together** — everything else
(migration, MLflow, training, predict_daily.py, the endpoint) has been,
directly, against real data.

**Separately discovered, pre-existing, NOT caused by this session:**
`airflow tasks test` (the CLI's manual single-task-run command) fails with
`sqlalchemy.exc.NoReferencedTableError: ... could not find table
'ab_user'` — confirmed this is **not specific to the new DAG**: the exact
same command against the existing, long-working `chicago_crime_etl_dag`
fails identically. The Airflow metadata DB (confusingly, it's the `cars_db`
database on `postgres_db` — `AIRFLOW__DATABASE__SQL_ALCHEMY_CONN` points
there) appears to be missing Flask-AppBuilder's auth tables (`ab_user` and
likely siblings). This breaks any code path that does a full SQLAlchemy
ORM session commit touching mapped objects (`tasks test`, `tasks clear`,
and even an ad-hoc Python `session.commit()` tried during cleanup) — but
does *not* appear to break normal scheduler-driven execution (`dags
trigger` itself succeeded cleanly both times). Not investigated further,
not fixed — well outside this session's scope, flagging for awareness
since it likely also affects the Airflow **webserver's login** (FAB auth
depends on `ab_user` directly), which hasn't been checked.

### Cleanup needed next session

- One stuck `predict_daily_dag` run (`manual__2026-09-22T04:21:23+00:00`,
  state `running`, sensor task `up_for_reschedule` — stuck there because it
  hit bug #2 above before the fix landed) and a second queued run
  (`manual__2026-09-22T04:23:09+00:00`, blocked behind it by
  `max_active_runs=1`) are still sitting in the metadata DB. A third,
  `__airflow_temporary_run_2026-09-22T04:19:17...`, is left over from the
  `airflow tasks test` attempt. None of these are harmful as-is (the stuck
  sensor will hit its own 3-hour timeout and fail on its own eventually),
  but they should be cleared before relying on `predict_daily_dag` running
  cleanly. Given the `ab_user` issue breaks the normal CLI/ORM ways to do
  this, clearing them will likely need raw SQL against `cars_db` (the
  command that was about to do exactly this got interrupted, mid-investigation,
  by the request to stop).
- Then: retrigger, watch both tasks go through `success`, confirm a fresh
  `predict_daily` container run actually appears in `docker ps -a` and new
  rows land in `predictions` with a newer `created_at`.

### Everything else — staged, not committed

All new/modified files `git add`-ed (backend/ ml package, migration fix,
map_service/router changes, tests, docker-compose.yml, mlflow/,
airflow/predict_daily_dag.py is a new untracked file outside the
chicago_crime_project git repo — it lives in the separate `airflow/`
folder, not version-controlled by this repo at all, worth deciding on
separately). Nothing committed, per standing instruction.

## Session 4 (2026-09-22 → 2026-09-23): medallion architecture revival — Silver (Spark/Iceberg) live, bronze DAGs consolidated, bronze DAG renamed

**User decided against the lightweight Postgres-only medallion plan** originally
proposed — chose instead to revive a full Spark/Iceberg/(BigQuery→dropped)/Neo4j
pipeline that was already sitting dormant, unwired, in
`airflow/chicago_crime_scripts/{bronze,silver,gold,gold_ml}/` (only bronze
ingestion + GE bronze validation were previously wired into a live DAG). Full
plan/history in `/home/vicky/.claude/plans/go-through-the-claude-md-snoopy-marble.md`.

**BigQuery dropped, by user decision** — predictions already live in Postgres
(the `predictions` table, unchanged); BigQuery would only have served a
separate BI star-schema layer not needed at this project's scale. Deleted
`chicago_crime_scripts/gold/build_crime_dim_*.py`, `build_fact_crime_*.py`,
`merge_gold_from_staging.py`, `chicago_crime_scripts/bq_schema.py`; removed
`google-cloud-bigquery` and the BigQuery Spark connector JAR from
`docker/Dockerfile.airflow` (source-only edit, image not rebuilt). Neo4j
(self-hosted, new Docker service) stays in scope for Phase B, not yet built.

**Silver (Spark → Iceberg) is live and verified**, via a new
`airflow/chicago_crime_silver_dag.py`:
- New Iceberg JDBC catalog backed by a new `iceberg_catalog` Postgres database
  on `postgres_db` (additive, doesn't touch existing DBs), table data files in
  MinIO (`s3a://chicago-crime-data-nlp/warehouse`). Uses `HadoopFileIO`, not
  `S3FileIO` — the latter needs a separate `iceberg-aws-bundle` (AWS SDK v2)
  JAR this project doesn't have; `HadoopFileIO` works with the existing
  `hadoop-aws`/`aws-java-sdk-bundle` (SDK v1) JARs already pinned in
  `Dockerfile.airflow`.
- Spark cluster (`docker/spark-jupyter-docker.yaml`) brought up for the first
  time: `bitnami/spark:3.5.0` was retired from Docker Hub mid-project — now
  `bitnamilegacy/spark:3.5.0`, same version. Scaled down from the file's
  original 16g/2-core-per-worker to 4g/1-core (host only has 2 vCPU/31GB) —
  this scale-down is also why a stale `SPARK_EXECUTOR_MEMORY=6g` env var
  baked into the Airflow container became a real bug (every submitted app
  sat in `WAITING` forever) until `executor_memory`/`executor_cores` were set
  explicitly on the DAG's `SparkSubmitOperator` calls.
- Runs the pre-existing `chicago_crime_scripts/silver/chicago_silver_layer_etl.py`
  unmodified — only submit-time Spark conf was needed. Verified for real
  (not just parsed): `airflow dags test` end-to-end, 721 real incident rows
  enriched (crime taxonomy, severity, risk flags) and written to
  `chicago_crime.chicago_crime_silver`, idempotency confirmed (re-run same
  partition, no duplication), GE `silver_iceberg` validation ran and
  persisted its result JSON to MinIO (13/14 checks passed — the 1 failure,
  `latitude_bounds` at 97% vs 99% expected, is a genuine data-quality finding
  in the source data, not a pipeline bug).
- Fixed a real bug in `great_expectations/expectations/silver.py`'s
  `data_freshness` check: it compared the table's max date to `utcnow()`,
  which would *always* fail given bronze's 10-day source lag — now compares
  against the `process_date` argument instead.
- Geospatial (Sedona) enrichment deliberately not wired in yet — the script
  treats all boundary-path args as optional; landing the first proven run
  without them isolated "does Spark→Iceberg work" from "does the spatial
  join work" as separate failure domains.

**Bronze consolidation — `chicago_crime_bronze_dag` deleted, `chicago_crime_etl_dag`
is now the single bronze source.** User noticed two independently-built
pipelines were both fetching the same raw Socrata data to the same MinIO
path: their own `chicago_crime_etl_dag` (live, feeds the FastAPI backend) and
the dormant scaffold's bronze DAG (which the silver DAG was sensing on,
renamed mid-session from `chicago_crime_raw_to_minio_dag` to
`chicago_crime_bronze_dag` before being removed entirely). Confirmed via
grep that `sql_chatbot` has zero dependency on either. Decision: delete the
dedicated bronze DAG file; `chicago_crime_silver_dag`'s `ExternalTaskSensor`
now depends on `chicago_crime_etl_dag`'s `ingest_raw` task (not
`load_to_postgres`, which `predict_daily_dag` senses on — silver only needs
the raw MinIO file, not the full clean+load pipeline). Confirmed identical
output path/filename pattern and identical `DATA_LAG_DAYS=10` between the two
DAGs, so no change was needed to silver's `--input`/`--process_date` Jinja
math, only the sensor's target and its hour-offset mapping (00:30 → 01:30,
matching `chicago_crime_etl_dag`'s actual schedule). Re-verified end-to-end
against real `chicago_crime_etl_dag` data (2026-09-21 run, target date
2026-09-11, 721 records) after the rewire. `chicago_crime_scripts/bronze/`
and `great_expectations/expectations/bronze.py` left in place as unused dead
code (not deleted — not specifically asked, low cost to leave).

**Not yet done**: Phase B (Neo4j — credentials in Vault are unverified, user
unsure if still valid), Phase C (gold_ml generalization — already scoped in
the plan file: the dormant `gold_ml` scripts already support multi-target
(total/violent/property/drug/weapon count) and multi-horizon (1–10 day)
prediction, more sophisticated than the live LightGBM pipeline, but
`area_type` is hardcoded to `community_area` only and the MLflow registry
name collides across targets — both need generalizing). `chicago_crime_bronze_dag`
was still paused before removal, so bronze/silver was never live-scheduled in
production during this session — all verification was via manual
`dags test`/direct `spark-submit` runs. Whether to unpause `chicago_crime_etl_dag`'s
implicit bronze role changes nothing (it was already live/unpaused); whether
to unpause `chicago_crime_silver_dag` for real scheduled runs is still an
open question for the user.

### Bronze DAG rename (2026-09-23): `chicago_crime_etl_dag` → `chicago_crime_bronze_etl_dag`

After the consolidation above, the user renamed their own file and `dag_id`
directly in the IDE — `chicago_crime_etl_dag.py` → `chicago_crime_bronze_etl_dag.py`,
`dag_id="chicago_crime_etl_dag"` → `"chicago_crime_bronze_etl_dag"` — to make
"bronze" explicit in the DAG that's now the sole bronze source. This is the
**final name**; every reference elsewhere in this file to `chicago_crime_etl_dag`
predates this rename and describes history accurately for its own session,
but the live DAG today is `chicago_crime_bronze_etl_dag`.

Updated all dependents to match: `chicago_crime_silver_dag.py`'s
`wait_for_bronze` sensor and `predict_daily_dag.py`'s `wait_for_etl` sensor
both now point `external_dag_id="chicago_crime_bronze_etl_dag"`.

**Incident found and fixed while verifying the rename:** renaming a `dag_id`
makes Airflow treat it as a brand-new DAG with zero run history. With
`catchup=True` still set and the old `start_date=2026-05-11` untouched, the
scheduler started **replaying the entire historical backfill from scratch**
under the new dag_id — caught after it had completed 28 real days (through
2026-06-07), each one making real Socrata API calls, before being paused.
No data corruption resulted (`load_to_postgres` is idempotent: it deletes by
`PROCESS_DATE` before inserting), just wasted API calls. Given the choice of
backfilling the remaining ~4.5-month gap vs. skipping it, **the user chose to
skip the gap and resume live only** — `start_date` was moved forward to
`2026-09-22` (the day of the rename) with an explanatory comment in the file,
and the DAG was unpaused. Re-verified 2026-09-23: run count is 30 (28 old +
2 manual verification runs), all `success`, zero failures, zero runs stuck
`running`, no import errors — confirms the fix worked and no further
uncontrolled backfill occurred.

## Session 5 (2026-09-23): Phase C — gold_ml generalization (multi-granularity, multi-target prediction)

**Goal**: generalize the dormant `gold_ml/` scripts (previously hardcoded to
`community_area` only, single target) into a multi-granularity
(`community_area`/`ward`/`police_district`), multi-target
(total/violent/property/drug/weapon count) prediction pipeline — the actual
data shape the RAG chatbot needs. Runs **in parallel with** the live
LightGBM pipeline (`backend/.../ml/`, `predictions` table, `/api/map`) —
none of that was touched. Full design detail (all 12 sub-steps, C1–C12) is
in the plan file `/home/vicky/.claude/plans/go-through-the-claude-md-snoopy-marble.md`
under "Phase C" — this section is the status summary; that file is the
design reference.

**Decisions locked in for this rollout** (don't re-litigate without asking):
all 3 area_types AND all 5 prediction targets at once (15 models, not a
staged rollout); a **new** FastAPI endpoint (`/api/studio/{area_type}`)
rather than touching `/api/map`; a **new** Postgres database
`chicago_crime_analytics` for the serving table; **weekly** (Monday)
retraining with **auto-promote** of the newest model version to Production.

### What's built (code-complete)

- **New** `chicago_crime_scripts/gold_ml/area_types.py` — single source of
  truth for `AREA_TYPES`, `PREDICTION_TARGETS`, the area_type→silver-column
  map (`police_district` → silver's `district` column, a naming mismatch —
  Socrata's own field is just "district"), and `registered_model_name()`.
- **`build_area_risk_features.py`** generalized: `area_type` no longer
  hardcoded; loads the silver window **once per date** and loops over all 3
  area_types internally (`--area_types` comma-separated arg) instead of 3
  separate spark-submit jobs; gold table now `PARTITIONED BY (area_type,
  days(process_date))` instead of just `days(process_date)`.
- **`train_crime_risk_area_model.py`** generalized: new `--area_type`/
  `--prediction_target` args, `--label_col` removed (derived internally);
  per-`(area_type, target)` MLflow registered-model name (was one shared
  constant — training a 2nd combo used to silently overwrite the 1st's
  registry entry); feature columns now include the *matching* rolling
  category column (`property_count_7d` for a property model, not always
  `violent_count_7d`).
- **`score_crime_risk_area.py`** generalized: new `--area_type` arg,
  `--model_uri` defaults from `registered_model_name()` when omitted;
  results table now partitioned by `(area_type, days(process_date))`.
- **`evaluate_crime_risk_predictions.py`** generalized: new `--area_type`
  arg (optional, for backward-compat); `model_evaluation_runs` table now
  includes `area_type` and is partitioned by it; overwrite switched to the
  explicit `.option("overwrite-mode", "dynamic")` form (the old
  `spark.sql.sources.partitionOverwriteMode` global conf isn't confirmed to
  apply to Iceberg's v2 writer).
- **`load_studio_postgres.py`** generalized: new `--area_type` arg; adds
  `prediction_target` to the output rows (previously entirely missing —
  would have made multiple targets' rows for the same area indistinguishable);
  the `community_areas_path` name-enrichment join is now gated to
  `area_type=="community_area"` only (joining it for ward/district would
  attach a same-numbered *community area's* name by coincidence).
- **`build_gold_iceberg_ml_features.py`** (incident-level ML features,
  already area-agnostic) — unmodified logic, just needs scheduling; added a
  namespace-bootstrap helper for consistency with the others.
- **New** `chicago_crime_scripts/gold_ml/reports/generate_baseline_report.py`
  — reads `model_evaluation_runs` (doesn't recompute), writes a markdown
  summary to MinIO. This is the baseline doc for comparing a future TimesFM
  model against.
- **New 4th DAG** `airflow/chicago_crime_gold_ml_dag.py` (84 tasks,
  `schedule_interval="0 5 * * *"`, sensor on `chicago_crime_silver_dag`'s
  `run_silver_etl` task): build tasks → `BranchPythonOperator` (Monday =
  train+evaluate all 15 combos, else scoring-only) → score all 15 combos →
  load 3 studio snapshots → (Monday only) evaluate + baseline report.
  **Improved on the original plan while implementing it**: instead of one
  shared join task gating all 15 combos' scoring on "all promotions done",
  each combo gets its **own** `promotion_join_<area_type>_<target>` task —
  so one combo's training failure blocks only that combo's scoring, not the
  other 14.

### Catalog resolution (no new infra)

gold_ml tables live in a **new namespace** `chicago_crime_gold` inside the
**existing** `chicago_crime` JDBC catalog (same `iceberg_catalog` Postgres
DB, same MinIO warehouse Silver already uses) — not a second catalog. Table
refs are now the 3-part form `chicago_crime.chicago_crime_gold.<table>`.
Every script bootstraps its own namespace via `CREATE NAMESPACE IF NOT
EXISTS` before creating tables.

### Real bugs found and fixed during this session (not just the planned generalization)

- **Own refactor bug, caught by smoke test**: splitting `build_area_risk_features.py`'s
  silver-loading out of `_process_single_date` left `min_feature_date`/
  `max_needed_date` referenced-but-undefined in the calendar-densification
  step. Fixed by recomputing them (cheap date arithmetic) inside that function.
- **Iceberg dynamic-overwrite partition collision** (pre-existing in the
  dormant code): `feature_crime_risk_area_daily` was partitioned only by
  `days(process_date)` — writing `ward` then `police_district` for the same
  date would silently delete the first's rows (dynamic overwrite replaces
  the whole partition, not a filtered subset). Fixed via the `(area_type,
  days(process_date))` partition spec above.
- **Training always learned total count regardless of target** (pre-existing):
  the horizon-label lookup hardcoded `count_1d`. A "violent_count" model
  would have silently trained on total-count labels. Fixed via a
  target→actual-column map.
- **Overly-broad DELETE-before-append** (pre-existing) in both
  `score_crime_risk_area.py` and `load_studio_postgres.py`: scoped only to
  `process_date`, so looping per area_type/target would wipe out each prior
  combination's rows for that date. Fixed by scoping to `process_date AND
  area_type` (`fact_area_risk_predictions` also `AND prediction_target`).
- **Latent crash-on-missing-column bug** in `load_studio_postgres.py`
  (pre-existing): `_ref_area_name` was only ever created *inside* the
  `if community_areas_path:` block — omitting that arg entirely (its
  documented default) would have made the later `select()` fail outright.
  Fixed by defaulting the column to NULL before the conditional join.
- **Stale copy-paste default**: `CHICAGO_ANALYTICS_DB_NAME` defaulted to
  `"carvana_db"` (leftover from an unrelated project). Fixed to
  `"chicago_crime_analytics"`. **Left alone, deliberately**: the same stale
  value (`car_db`) also lives in `docker/vault/rendered/backend-service.env`
  — but that's a Vault-rendered artifact for scaffolding that isn't wired
  into the live backend container's `env_file` today (confirmed via
  `docker-compose.yml`), same "unverified, don't build on top of it yet"
  category as the Phase B Neo4j/BigQuery Vault secrets. Not touched.

### Verified for real this session

- `build_area_risk_features.py` run via direct `spark-submit` for
  2026-09-11 and 2026-09-12, all 3 area_types in one job: 77/51/23 rows
  (community_area/ward/police_district) — sane, matches Chicago's actual
  area counts. **Re-ran `ward` alone and inspected Iceberg's own partition
  metadata** (`SELECT * FROM ...feature_crime_risk_area_daily.partitions`):
  confirmed `community_area`/`police_district`'s partitions kept their
  original snapshot IDs/timestamps, untouched by the `ward`-only re-run —
  direct proof the partition-collision fix works.
- New DAG loads with **zero import errors** (`airflow dags list-import-errors`)
  and shows the expected **84 tasks**. Branch logic tested directly via
  `airflow tasks test ... branch_training_or_scoring <date>` for both a
  Monday (correctly selected all 15 train_* + 15 evaluate_* tasks) and a
  Wednesday (correctly selected only `scoring_only_marker`, skipping the
  other 30).
- `train_crime_risk_area_model.py` smoke-tested: runs cleanly and aborts
  gracefully ("Insufficient data") rather than crashing, for a window that
  genuinely has too little history. **This is a data-availability limit,
  not a code bug** — only 2 consecutive real dates exist in the silver
  table right now (2026-09-11/12; a 3rd, 2026-06-16, is isolated), which
  can't form a non-empty horizon-aware (1–10 day) train/val/test split.
  Same limitation Phase A's silver verification already accepted (proved on
  one synthetic date, full backfill deferred).

### Not yet verified for real (blocked on the same data-scarcity issue above)

`score_crime_risk_area.py`, `evaluate_crime_risk_predictions.py`,
`load_studio_postgres.py`, `generate_baseline_report.py`, and the full
train→promote→score→load_studio chain end-to-end. Needs either more days of
real bronze/silver data to accumulate naturally, or a deliberate bounded
backfill (bronze → silver → gold_ml features) across a wider date range.

### Not started

- **C11 — new `chicago_crime_analytics` Postgres database + `studio_area_snapshot` table.**
  Additive, same low-risk pattern as `iceberg_catalog`/`mlflow`, but I asked
  for explicit sign-off before creating it (per this project's own
  established pattern for live-container mutations) and **had not yet
  gotten an answer as of this note**. This blocks `load_studio_postgres.py`
  verification and all of C12.
- **C12 — new FastAPI endpoint `/api/studio/{area_type}`.** Fully designed
  in the plan file (new `schemas/studio.py`, `services/studio_service.py`,
  `routers/studio.py`, a **second** async DB engine/session in
  `db/analytics_session.py` pointed at `chicago_crime_analytics`, new
  settings in `core/config.py`) but zero code written yet. Key design point
  already settled: prediction batches overlap (a batch scored on day X
  covers target_dates X+1..X+11, next day's batch overlaps it), so the
  service must pick the freshest row per `(area_id, target_date,
  prediction_target)` via `DISTINCT ON ... ORDER BY process_date DESC`, not
  a naive filter.

### Next session should

1. Get the user's answer on C11 (create `chicago_crime_analytics` DB +
   `studio_area_snapshot` table) and act on it.
2. Build C12 (the FastAPI endpoint) once C11 exists to query against.
3. Either wait for more real daily bronze/silver/gold_ml runs to accumulate
   history, or do a deliberate bounded backfill, so `train_crime_risk_area_model.py`
   can be verified against a real (non-empty) train/val/test split — then
   verify `score_*`/`evaluate_*`/`load_studio_*` for real too.
4. Consider whether to unpause `chicago_crime_silver_dag` and the new
   `chicago_crime_gold_ml_dag` for live scheduled runs (both are currently
   only verified via manual `spark-submit`/`dags test`, same as Silver was
   before this session) — this is also what would naturally solve #3 above.

## Session 6 (2026-09-23, continued): per-crime-type prediction — 3-model architecture (supersedes Session 5's 15-model design)

**The ask changed**: predictions needed for **every specific crime type**
(THEFT, BATTERY, NARCOTICS, ... ~35 values), not just the 5 broad buckets
Session 5 built. Working through this produced a substantially **simpler**
architecture than Session 5's, not a bigger one.

### The architecture decision (and why) — this is the important part

The question that drove everything: **does combining two things into one
model add independent data, or just recount the same data?**

- **Crime types → pool them into one model.** A BATTERY and a THEFT are
  different events, so pooling gives the model more independent rows to
  learn shared patterns from (weekend/seasonal/area-risk effects). Rare
  types (HOMICIDE=4, ARSON=5 incidents citywide in all data so far) borrow
  statistical strength instead of each being trained in isolation on
  nearly nothing. This is the same pattern already used twice in this
  codebase: `horizon` as a feature (one model predicts 1-10 days out, not
  10 models) and the live LightGBM pipeline's `geography_id` categorical.
- **Area types → do NOT pool.** One real incident is counted once into its
  community_area's daily total, once into its ward's, once into its
  police_district's — three re-aggregations of the same event stream, not
  three independent populations. Pooling would triplicate the same
  information and make `area_id` ambiguous (ward 7 ≠ community area 7).
  The live LightGBM pipeline documents this same conclusion already.
- **Broad categories (violent/property/drug/weapon/total) → NOT trained
  values either**, same double-counting reason: "violent" isn't an event,
  it's BATTERY+ASSAULT+ROBBERY+... summed. They're computed at **serving
  time** by summing specific-type predictions.

**Result: exactly 3 models** (one per area_type), each with `crime_type` as
a categorical input feature covering ~35 specific types. Replaces Session
5's 15 models and avoids the ~90-model/volume-tiering design that was
initially drafted.

### What was built

- **`gold_ml/area_types.py`** — rewritten: `CRIME_TYPES` (34 known types +
  `UNKNOWN`), `BROAD_CATEGORY_GROUPS` (serving-time rollup map),
  `normalize_crime_type()`, `crime_type_kind` constants, and
  `registered_model_name(area_type)` now **1-arg**. Old target-selector
  machinery removed. Note: the type list was built from
  `crime_taxonomy.py`'s category lists **plus `PUBLIC INDECENCY`**, which a
  live query found in real silver data but which is missing from all of
  that module's lists (a pre-existing gap there, not introduced here).
- **New `gold_ml/build_crime_type_risk_area_features.py`** — LONG-format
  feature table (one row per area/crime_type/day) replacing the WIDE one,
  plus new `area_total_count_*` context columns (a rare type's own rolling
  count is nearly always 0, so the model also needs "how hot is this area
  overall").
- **New `gold_ml/ml/train_crime_type_risk_area_model.py`** — one model per
  area_type. `StringIndexer(handleInvalid="keep")` → Imputer →
  VectorAssembler → `SparkXGBRegressor(feature_types=[...,"c"])`.
- **New `gold_ml/ml/score_crime_type_risk_area.py`** + **new
  `gold_ml/crime_type_rollup.py`** (shared with evaluate) — scores all
  crime types in one model pass, then computes broad/total rollups.
- **`evaluate_crime_risk_predictions.py`** — rewritten for per-(area_type,
  crime_type) metrics, computed via a single groupBy aggregation rather
  than ~117 separate RegressionEvaluator passes.
- **`load_studio_postgres.py`** — updated for the new prediction shape
  (crime_type/crime_type_kind, 3-case context joins).
- **`chicago_crime_gold_ml_dag.py`** — **84 tasks → 24**, since crime_type
  is now internal to each model rather than a task fan-out dimension.
- Session 5's three most-reshaped scripts are preserved verbatim in
  `gold_ml/legacy_15model_design/` (this workspace isn't a git repo, so
  there's no other rollback path). They are reference only — they won't run
  as-is once `area_types.py`'s old constants are gone.

### Verified for real (actual Spark jobs, not code review)

- **Feature builder**: row counts exact (77/51/23 areas × 35 crime types),
  rare types get explicit zero rows via densification, and
  `sum(count_1d over all crime types) == area_total_count_1d` for all 151
  areas.
- **Training**: full fit → MLflow registration succeeded under the new
  1-arg name (`chicago_crime_area_risk_community_area` v1). The
  `crime_type` categorical feature confirmed present in the logged serving
  example.
- **Scoring**: 33,880 rows = 29,645 specific + 3,388 rollups + 847 totals
  (exact). `total_count == sum(specific)` verified to float precision.
- **Evaluation + report**: 3,080 predictions joined 1:1 against actuals; 40
  metric rows (35 specific + 4 broad + 1 total); report renders one clean
  row per area_type.
- **DAG**: 24 tasks, zero import errors, Monday/non-Monday branch logic
  tested directly.

### Real bugs found by these runs (all fixed)

- **Negative predictions → NaN intervals.** XGBoost's squared-error
  regression is unconstrained and predicts small negatives for
  always-zero rare types; `sqrt(negative)` then made both interval bounds
  NaN. Fixed by clamping `predicted_count` to ≥ 0 before any downstream
  math. This same latent bug exists in the superseded design's scorer — it
  just never ran far enough to hit it.
- **Rollup interval math.** Interval bounds must be recomputed from the
  *summed* count, not summed from per-type bounds (for Poisson,
  `sd(Σ) = sqrt(Σλ)`, not `Σsqrt(λ)`). Verified empirically: naive
  summing gives width 59.1 vs. the correct 19.1.
- **Baseline report would silently mislabel metrics.** Its top-1-per-group
  window would have picked one arbitrary crime type's metrics as the
  area's headline; now filtered to `crime_type_kind='total'`. Its
  formatter also crashed on the legitimately-NULL R² that always-zero
  crime types produce.
- **My own refactor bug**: `min_feature_date` went out of scope when
  splitting the feature builder's silver load out — caught by the smoke
  test, not by review.

### Infrastructure work (unplanned, needed to get training running at all)

The Spark **worker** containers had none of the Python deps XGBoost's Spark
integration needs — this was never discovered before because the old design
never got past "insufficient data" to reach an actual `pipeline.fit()`.
Installed on both workers: `pandas`, `pyarrow`, `scipy`, `scikit-learn`,
and `xgboost==3.2.0`.

**Important caveat — these were installed live via `docker exec pip
install`, so they live in the containers' writable layers and will be LOST
if the workers are recreated** (`docker compose up` with a changed config,
etc.). Making this durable (a small Dockerfile extending
`bitnamilegacy/spark:3.5.0`, or a compose-level init) is an outstanding
task.

`xgboost` was installed with **`--no-deps`** deliberately: its Linux wheel
declares a hard dependency on `nvidia-nccl-cu12` (~394MB/worker) that's
only used for multi-GPU training — useless on this CPU-only cluster. Only
`scipy`/`scikit-learn` were then added, the deps that actually get
imported. Verified `import xgboost` works fine without nccl.

### Disk

Started this session at 5.9GB free, dropped to **1.4GB (98%)** after the
dependency installs. Safe Docker cleanup (build cache, stopped containers)
recovered almost nothing — everything else was 0% reclaimable. Per user
decision, **removed the unused `jupyter_notebook` container and its 5.68GB
image** (nothing in this pipeline used it; everything goes through
`spark-submit` in the Airflow container). **Now at 7.1GB free (86%).**

### Still open

1. **C11 — create `chicago_crime_analytics` DB + `studio_area_snapshot`
   table.** Still needs explicit sign-off; still blocks verifying
   `load_studio_postgres.py` and all of C12. Updated DDL (with
   `crime_type`/`crime_type_kind`) is in the plan file.
2. **C12 — the `/api/studio/{area_type}` FastAPI endpoint.** Still unbuilt.
   Design holds, with `prediction_target` renamed to `crime_type` and the
   `DISTINCT ON` key becoming `(area_id, target_date, crime_type)`.
3. **A real (non-degenerate) training run.** Only ~3 days of silver data
   exist, so there's no valid train/val/test split yet. The registered
   model (`chicago_crime_area_risk_community_area` v1, currently in
   Production) is a **throwaway smoke-test model trained on
   train=val=test=one day** — its metrics are meaningless and it should be
   retrained, not trusted, once real history accumulates.
4. **Make the worker pip installs durable** (see Infrastructure above).
5. Only `community_area` has been exercised end-to-end; `ward` and
   `police_district` use identical code paths but haven't been run.

## Session 7 (2026-09-24): durable Spark image, all 3 area_types exercised, cleanup

Picked up Session 6's open items. Items 4 and 5 are now **done**; items 1-3
(C11 sign-off, C12 endpoint, real training data) remain.

### Worker Python deps are now durable (was Session 6 item 4)

Session 6 installed pandas/pyarrow/scipy/scikit-learn/xgboost into the
running Spark workers via `docker exec pip install` — which lives only in
each container's writable layer and dies on recreation. Replaced with a
proper image:

- **New `docker/Dockerfile.spark`** → `custom-spark-ml:3.5.0`, extending
  `bitnamilegacy/spark:3.5.0`. Versions pinned to exactly what was verified
  working. `xgboost` installed `--no-deps` deliberately (its Linux wheel
  hard-depends on `nvidia-nccl-cu12`, ~394MB of multi-GPU machinery useless
  on this CPU-only cluster), with scipy/scikit-learn — the deps it actually
  imports — added explicitly. The build ends with an import check so a
  broken image fails at build time, not at Spark-submit time.
- **`docker/spark-jupyter-docker.yaml`**: master + both workers now use an
  `x-spark-image` anchor (matching `airflow-docker.yaml`'s existing
  `x-airflow-image` convention) with `build:` + `image:` together.
- **Verified by actually recreating all 3 containers** and re-running the
  feature builder + training + scoring against the new image. Durability
  isn't assumed — the containers were destroyed and rebuilt, and the deps
  were still there.

Also **commented out (not deleted) the `jupyter-notebook` service** in that
compose file. Its 5.68GB image was removed in Session 6 to reclaim disk;
leaving the service defined meant the next `docker compose up` would
silently re-pull all 5.68GB. Commented with a restoration note so it stays
recoverable.

### All 3 area_types now exercised end-to-end (was Session 6 item 5)

`ward` and `police_district` had never been run — only `community_area`.
Both now go train → promote → score cleanly, with exact row math:

| area_type | areas | feature rows (35 types × 11 days) | scored rows |
|---|---|---|---|
| community_area | 78 | 30,030 | 34,320 |
| ward | 51 | 19,635 | 22,440 |
| police_district | 23 | 8,855 | 10,120 |

(scored = specific + 4 broad rollups + 1 total per area/day; every figure
matches its formula exactly). All three models are registered and in
Production: `chicago_crime_area_risk_{community_area,ward,police_district}`.

**These are still throwaway models** — see "Still open" below.

### New data arrived, and it measurably improved training

Bronze and silver both ran clean overnight (2026-09-23), adding
**2026-09-13** to silver. Built crime-type features for it, giving 3
consecutive feature dates (09-11/12/13). Concrete effect: the horizon
expansion now finds labels at 2 horizons instead of 1, so a train window on
09-11 yields 3,570 ward rows where it yielded 1,785 before. All three
train/val/test splits are non-empty for the first time (val and test still
point at the same date, so this is still not a methodologically valid
split — one more day of data fixes that).

**Small behavioral note worth knowing**: community_area produced 2,730
feature rows for 09-13 vs. 2,695 for 09-12 — 78 distinct area ids instead
of 77. Densification covers areas *observed in that date's 15-day window*,
not a fixed canonical list (unlike crime types, which do use a canonical
list). With real data volumes every area appears in any 15-day window, so
this is not a bug, but the asymmetry is deliberate to be aware of.

### Cleanup

Three `__airflow_temporary_run_*` DagRuns left over from Session 6's
`airflow tasks test` branch checks were stuck `queued` on the paused
gold_ml DAG. A direct ORM delete hit an Airflow FK-metadata quirk
(`dag_run_note.user_id` → missing `ab_user` in the scheduler's registry),
so they were cleared with `airflow dags delete` instead — the same
supported path used earlier in this project for orphaned DAG metadata. The
DAG re-registered from its file with 24 tasks, **still paused**, zero runs.

Disk: **8.2GB free (84%)**, up from 7.1GB — the custom Spark image shares
the bitnami base layers, so it cost far less than its nominal size.

### Still open (unchanged from Session 6)

1. **C11 — `chicago_crime_analytics` DB + `studio_area_snapshot` table.**
   Still needs sign-off; still blocks `load_studio_postgres.py` verification
   and all of C12. This is the one thing gating further progress.
2. **C12 — the `/api/studio/{area_type}` FastAPI endpoint.** Unbuilt.
3. **A real training run.** Still blocked on data volume: only 4 silver
   dates exist (3 consecutive). The registered Production models are
   smoke-test artifacts trained on a degenerate split — **retrain before
   trusting any metric from them**. One more daily silver run makes a valid
   (if tiny) 3-way split possible; meaningful accuracy needs months.

## Session 8 (2026-09-25): LightGBM prediction pipeline working end-to-end + frontend built

Scope, by user decision: make the **LightGBM** crime-count pipeline
(`backend/.../ml/` → `predictions` → `/api/map`) actually run end-to-end as a
skeleton the user trains better models into **manually** (no training done this
session), then build the frontend. gold_ml stays paused; chatbot not started.

### Found at session start (not recorded in Session 7)

- **C11 is done**: `chicago_crime_analytics` DB + `studio_area_snapshot` table
  exist (0 rows — gold_ml DAG is still paused).
- **C12 is written**: `db/analytics_session.py`, `models/studio.py`,
  `schemas/studio.py`, `services/studio_service.py`, `routers/studio.py`,
  registered in `main.py`. Returns an empty result today. No tests for it yet.
- **`predict_daily_dag` had failed every scheduled run** since it was unpaused:
  the backend image lacked `libgomp1` (LightGBM's OpenMP runtime), so
  `import lightgbm` crashed inside the DockerOperator container. The earlier
  "verified" runs were all on the host via `uv run`, never in the image. The
  Session 3 sensor fix does work (sensor succeeded every day).

### Pipeline fixes

- `Dockerfile`: installs `libgomp1`.
- **Forecast dates were wrong.** `predict_daily.py` labelled its output
  `today + 1`, but data ends ~10 days before today and pandas `shift()` is
  positional — the "tomorrow" row's `lag_1` was really the last data day's
  count. Rewritten: forecasts start at **last data date + 1** and run for
  `forecast_horizon_days` days (`core/config.py`, default **1**, env
  `FORECAST_HORIZON_DAYS`). Days 2..N are recursive (each prediction fed back
  as history). User's goal is 20 (≈10 days past today, weather-style); set to
  1 for now at their request. Changing it = edit config + `docker compose
  build backend`.
- **Zero-crime days were missing** from `load_daily_counts` (GROUP BY emits no
  row), so positional lags silently skipped days — ~9k community-area-days,
  ~2.4k police-district-days. New `features.fill_missing_days()` densifies per
  geography, used by both train and predict. **Current champions were trained
  before this fix — retrain.**
- `model_name` in `predictions` is now the exact registry version
  (`crime_count_<granularity>/v<N>`), not the constant `gbm_v1`. Writes replace
  any existing rows for the same (granularity, date) regardless of model, so the
  table holds the newest forecast per day.
- Model contract (for manual training): register under
  `crime_count_{granularity}`, move the `@champion` alias, served with no code
  change. Input = `features.FEATURE_COLUMNS` + categorical `geography_id`.
- Deleted the 150 old `gbm_v1` rows for 2026-09-23 (mislabelled output of the
  date bug).
- `pd.Timedelta(days=…)` → `pd.Timedelta(n, unit="D")`: the keyword form emits a
  NumPy 2.5 DeprecationWarning slated to become an error.

**Verified for real:** image rebuilt; `airflow dags trigger predict_daily_dag
-e 2026-09-24T05:00:00+00:00` → sensor + DockerOperator both `success`, 150 rows
for 2026-09-15 (77/50/23). Dry run at horizon 20 also works (~6s/granularity).
Community area "0" and police district "61" first appear in the source on
2026-08-30 (16 days of history) and are skipped for insufficient lag history —
likely placeholder codes; they have no boundary polygons either.

### New endpoint: `GET /api/trend/{granularity}?days=90&geography_id=`

Daily actual counts (zero-filled) for the last `days` days of real data plus
predictions from the window start onward; `last_actual_date` included.
`services/trend_service.py`, `routers/trend.py`, `schemas/trend.py`. Uses
`func.date(..., type_=Date)` so the same SQL works in Postgres and the SQLite
test DB. Backend container recreated with the new image. Tests: 21/21 (4 new ML
forecast tests with a fake model, 2 trend service, 2 trend router); ruff/black
clean.

### Frontend (`frontend/`) — built, verified in headless Chrome

Node 22.23.3 installed **user-local** at `~/.local/node` (checksum-verified),
PATH line appended to `~/.bashrc`; system Node 18 untouched. `npm run dev` →
http://localhost:5173, `/api` proxied to :8000 (no CORS needed). Panels: summary
tiles + top crime types, weather-style forecast strip (one card per predicted
date after the last data — grows automatically with the horizon), choropleth
(community areas / wards / police districts; forecast date or all-time totals;
click an area to focus everything on it), actual-vs-predicted trend chart, and
the gold_ml per-crime-type table (explanatory empty state while gold_ml is
paused). Light + dark mode from CSS tokens in `src/index.css`; palette validated
with the dataviz validator. Basemap is keyless OSM tiles, CSS-grayscaled
(CARTO basemaps now require an API key). Every chart/map has a table view.
`frontend/README.md` maps files to panels.

### Data-quality finding (not fixed)

`crime_incidents` has near-empty days: **2026-06-17 (8 rows)** and
**2026-06-19 (17 rows)** vs ~600 normally — each is a single PROCESS_DATE, so
likely partial bronze loads. Visible as dips in the trend chart and present in
training data. Options: re-run bronze for those two dates, or drop/mask them in
training.

### Still open

1. User retrains LightGBM (densified data) and promotes a better `@champion`.
2. Raise `forecast_horizon_days` to 20 when ready.
3. Decide on the two partial-load days above.
4. gold_ml (paused), Neo4j chatbot (not started), Postgres postgis/vector image —
   unchanged.
5. Nothing committed (standing instruction). `airflow/predict_daily_dag.py` is
   outside this repo.

## Session 9 (2026-09-25, continued): 2-year backtest, pipeline verification, frontend retheme

No training (user trains manually).

### `ml/backtest.py` — 2 years of predictions backfilled, pipeline verified

`uv run python -m chicago_crime_backend.ml.backtest --days 730 --train-end 2026-07-13`
predicts every past day from real data through the day before with the current
`@champion` models, writes into `predictions` (2024-09-15..2026-09-14, ~110k
rows, 18s), and scores in-sample vs. unseen dates separately. `predict_daily.py`
gained `predict_counts()`, now the single place the model is called (forecast +
backtest). `train.py` now logs a `train_end_date` param so future backtests find
the cutoff themselves; the current champions predate it, hence `--train-end`
(2026-07-13, from `reports/evaluation_report.md`). Re-run after promoting a new
champion to refresh the chart's history.

**Verification results (real data):**
- Live forecast path vs. backtest (training feature path), same day, 4 dates ×
  3 granularities: max difference **0.0** — no train/serve skew. Also locked in
  by `test_backtest_matches_live_forecast_for_the_same_day` (fake model that sums
  every feature). Tests 23/23.
- Unseen-period MAE reproduces the training evaluation: community area 2.37
  (report 2.37), ward 3.05 (3.04), police district 4.75 (4.85); ~22–26% better
  than naive lag-7. In-sample MAE is similar (2.40/3.11/4.82) — no sign of heavy
  overfitting.
- `predictions`: 731 days per granularity, every day has all 77/50/23 areas, no
  NULL/NaN/negative values.
- Citywide daily error ~40 crimes on ~640 (6.2%), correlation 0.66.

**Training notes surfaced by the worst-error days:**
- Three partial-load days: **2026-05-01 (10 rows), 2026-06-17 (8), 2026-06-19
  (17)** vs ~640 normal. Drop/mask them or re-run bronze for them.
- 1st of the month averages 698 vs 640 on other days (+9%, Chicago records
  unknown-date incidents on the 1st) — the model under-predicts these; an
  `is_first_of_month` feature would help.

### Frontend retheme

Matches the chat site (`sql_chatbot/web`): Inter via `@fontsource-variable/inter`
(self-hosted), `#050507` background with the 32px dot grid, `#0e0e12` cards,
red-600 brand + glow, sticky "CHICAGO CRIME" header and hero. Dark-only now.
Color roles: red = brand + map ramp (dark → bright red); green `#16a34a` =
predictions; white = actual; forecast cards show ▲ red / ▼ green vs. the same
weekday last week, always with a text label. Removed the summary panels (crimes
on record, records cover, most common crime types — `/api/stats/summary` stays
in the backend, unused by the UI). Trend chart is now full width, defaults to
"Last 2 years", dots only on true forecasts, shows the average daily miss.
Verified in headless Chrome (desktop + 390px, tooltip, area selection); lint and
build clean. Backend image rebuilt so the DAG runs the refactored code.

## Session 10 (2026-09-25, continued): 7-day forecast from today, one-line title, map ramp

- **Forecast anchored to today.** `forecast_horizon_days` (days past the last
  data) is replaced by `forecast_days_ahead` (default **7**, env
  `FORECAST_DAYS_AHEAD`): `predict_daily.py` forecasts every day from the last
  real data through today + 7, with "today" in **America/Chicago** (the DAG runs
  at 04:00 UTC = previous evening in Chicago). With data through 09-14 on 09-25
  that is 18 recursive steps (09-15..10-02); the in-between days are stored and
  shown on the chart as forecast dots. `days_to_forecast()` has a unit test
  (24/24). Verified via a real DAG run: 1386/900/414 rows for 09-15..10-02.
- **Frontend:** the forecast strip ("Next 7 days") shows predictions dated after
  today in Chicago; since "same day last week" has no real data yet, each card
  compares with the latest real day on the same weekday. The trend chart has a
  "Today" reference line. Hero is one line, "CHICAGO **CRIME** FORECAST" (crime
  red), `white-space: nowrap` + viewport-scaled size, checked at 1400/390/320px.
  Map ramp reversed: more crime = darker red (`#fee2e2` → `#7f1d1d`).

## Session 11 (2026-09-26): forecast staleness buffer, continuous map gradient, latency root-caused

### Forecast was falling 1 day short for most of each day — fixed

`predict_daily.py`'s "today" is fixed at whatever wall-clock instant the
pipeline runs (once nightly, ~23:00 Chicago, since the DAG is scheduled at
04:00 UTC). A viewer's own "today" keeps advancing for the ~23 hours until the
next run, so the old horizon math (`(today - last_data).days + days_ahead`)
delivered only 6 real days of forecast (not 7) for nearly the entire day —
confirmed by simulating the exact frontend filter against live data (6 cards,
missing Oct 3, at 2026-09-26 14:23 UTC). Fixed with `STALENESS_BUFFER_DAYS = 1`
added to `days_to_forecast()`: the pipeline now always forecasts one extra day
past `forecast_days_ahead`, so a full week ahead is available no matter when
in the day someone loads the page. Two new tests lock this in (25/25 total):
one for the exact step count, one proving the buffer survives a full day of
staleness. Frontend: added `FORECAST_DAYS_SHOWN = 7` in `forecast.ts` and
slices to it, so the card count and "Next 7 days" heading are now fixed
regardless of the (7 or 8) days actually available — previously the heading
read `days.length || 7` and would silently say "Next 6 days" during the stale
window. Verified live: rebuilt the image, ran `predict_daily` once directly
(not just via the DAG), predictions now run through 2026-10-04 (8 days past
today), frontend shows exactly 7 cards Sep 27–Oct 3.

### Choropleth: legend removed, discrete bins replaced with a continuous gradient

Per user request. `src/bins.ts` (quantile `classBreaks`/`binIndex`/
`legendLabels`) deleted; new `src/colorScale.ts` returns a value→color function
that interpolates continuously across the 5 `--seq-*` anchor colors by each
area's **rank** among the values on screen (not raw min/max), same
skew-resistance rationale the old quantile bins had, but every distinct value
now gets its own shade instead of snapping to 1 of 5 buckets — verified live,
77 areas produced 77 distinct fill colors. `CrimeMap.tsx`'s `style()` now
returns `fillColor`/`fillOpacity` directly (Leaflet presentation attributes)
instead of a `bin-N` class; CSS keeps only stroke/hover/selected rules on
`.area`. The `.map-legend`/`.legend-swatch`/`.bin-*` CSS is deleted; `.legend-item`
(shared with the trend chart's own Actual/Predicted/Forecast legend) was kept.

### Forecast-card click latency — root-caused, not fixed (user asked only to understand)

Measured, not guessed: clicking a card re-fetches `/api/map/{granularity}?date=`
in full — **2.07MB for district, of which 2.16MB is polygon geometry and only
~10KB (0.5%) is the properties that actually changed.** Server answers in
~20ms; the cost is transferring/parsing ~2MB of unchanged coordinates every
click, compounded by `CrimeMap.tsx`'s `<GeoJSON key={dataUrl+selectedId}>`
fully unmounting and remounting all ~77 SVG paths (react-leaflet only reads
`data` on mount) instead of just recoloring them. Not fixed — logged to
`to be learned.md` per standing instruction, with the fix sketched there (a
lean `{geography_id, crime_count}`-only endpoint + in-place style updates)
for whenever it's worth doing.

## Session 12 (2026-09-26, continued): typography from design.chicago.gov, new favicon

Per the user's link, fetched design.chicago.gov/typography: Chicago's design
system specifies **Big Shoulders** (Display+Text merged into one variable
family, weights thin→black) for headings/titles/banners, and **Roboto** or
**Lora** for body — chose Roboto (sans) over Lora (serif) as the better fit
for a dense data dashboard. Both self-hosted via `@fontsource-variable/
big-shoulders` (full 100–900 weight axis, one variable woff2) and `@fontsource/
roboto` (only 400/500/700 imported — every non-heading font-weight in
index.css was snapped to exactly these three so Roboto never needs
browser-side weight substitution). Replaced `@fontsource-variable/inter`
entirely; `main.tsx` now imports Big Shoulders + Roboto only.

Applied a new `--font-display` token (`'Big Shoulders Variable'`) to the 4
elements that are genuinely headings/banners/large numerals — wordmark, hero
`<h1>`, card `<h2>`s, and the forecast strip's big numbers — leaving every
other element on the body default (Roboto). Weight choice follows the page's
own guidance ("heavier weights for signage/banners... regular for other
display purposes"): wordmark/hero at 800 (banner treatment), card headings at
600 (lighter, per "regular for other display" — 400 read too thin at 16px
condensed-caps in a check), forecast numerals at 800 (banner-like stat
callout). Hero's font-size clamp and letter-spacing were both loosened
slightly (condensed font needed less negative tracking and a bit more size to
read the same as Inter did).

**Favicon:** found mid-session that `public/favicon.png` (a proper Chicago
flag star — accurate elongated 6-point shape, not a plain hexagram) and
`index.html`'s icon link already existed on disk, pointing at it, from outside
this session (not something I'd made). Its `type` attribute still said
`image/svg+xml` for a PNG file, though — fixed to `image/png`. Deleted the
unused `favicon.svg` I'd started drawing (a rougher hexagram approximation)
since the existing PNG is both more accurate and already wired up; no need for
two favicons.

Verified in headless Chrome: all 4 display elements render in "Big Shoulders
Variable", everything else in "Roboto", both `document.fonts.check()` true; no
console errors; no overflow at 390px; screenshots checked across header, hero,
forecast strip, map, and crime-type panels. Lint and build clean.

## Session 13 (2026-09-26, continued): Chicago star logo inlined beside the title

User supplied a new `public/favicon.svg` (Chicago flag star, Claude-signed
C2PA metadata stripped out for the inline version) from outside this session,
already wired into `index.html` — but with a leftover `type="image/png"`
mismatch, fixed to `image/svg+xml`. Deleted the now-superseded `favicon.png`
(nothing else referenced it).

New `src/components/ChicagoStar.tsx`: the star's path inlined as a React
component (`fill="currentColor"`, `aria-hidden` — purely decorative beside
text that already says "Chicago Crime"), so it can be recolored to exactly
`var(--red)` (the source file's own red, #E4002B, is close but not identical
to the site's #dc2626 — two near-matching reds side by side would read as a
mistake) and sized in `em`/px per placement rather than fixed to whatever the
source file happened to use.

Placed beside both the header wordmark (30x30px, fixed — the wordmark's own
font-size doesn't scale) and the hero title (sized `0.85em` — scales with the
hero's font-size clamp, so it stays proportionally large at every viewport
instead of a fixed px size that would look small on desktop or overflow on
mobile). Hit a real flexbox bug doing this: making `.wordmark`/`.hero h1` flex
containers (needed for icon+text alignment) silently collapsed the plain-text
inter-word spaces ("CHICAGOCRIME FORECAST" with no spaces) — flexbox drops
whitespace-only text nodes between flex items. Fixed by wrapping each word in
its own `<span>` and using `gap` on the container for all spacing (icon-to-word
and word-to-word alike), not relying on JSX text spaces at all. Verified in
headless Chrome: word spacing correct, icon color matches --red exactly, no
overflow at 1024/768/390/320px. Lint and build clean.

## Session 14 (2026-09-26, continued): star aligned to cap-height, per Chicago's own lockup spec

User showed Chicago's brand guideline: the star's bounding box sized to
exactly the wordmark's cap-height ("X" box), bottom-aligned to the baseline.
Measured Big Shoulders Variable's real cap-height via `canvas.measureText`'s
`actualBoundingBoxAscent` on "H" at weight 800 (not guessed): **0.8125 x
font-size**, with 0 descent below baseline (capitals sit exactly on the
baseline, as expected). `ChicagoStar.tsx`'s viewBox cropped from the padded
`0 0 100 100` to the star path's tight bounds (`15 18 70 80`) so sizing the
box to cap-height sizes the star itself, not empty margin. `.hero-star`/
`.wordmark-star` now set only `height` (`0.8125em` / `19.5px`) with
`width: auto` (preserves the 70:80 aspect ratio); `.hero h1`/`.wordmark`
switched from `align-items: center` to `align-items: baseline` so each
star's bottom edge (a replaced element's synthesized baseline) lands on the
text's actual baseline. Verified two ways: geometrically (measured star
top/bottom in the browser exactly matches baseline - cap-height math to the
pixel) and visually (screenshots at 1400px and 390px match the reference
image). Lint and build clean.

## Session 15 (2026-09-26, continued): gold_ml pipeline LIVE — all 3 models real, serving table populated

Executed the approved plan (`~/.claude/plans/can-you-tell-me-radiant-pie.md`). gold_ml
now runs end-to-end and the frontend's "Forecast by crime type" panel shows real data
for the first time. **`chicago_crime_gold_ml_dag` is now unpaused.**

### 1. Vault — root cause was NOT a stale key

The key in `docker/vault/vault_config.txt` was **correct all along**; it just never
reached the container. `vault_agent` was created **2026-04-22**, but `UNSEAL_KEYS` was
added to `vault-docker.yaml` on **2026-06-27** — docker captures env at creation time,
so the running container had no `UNSEAL_KEYS`, and `auto_unseal.sh`'s `${UNSEAL_KEYS:-<hardcoded>}`
fallback silently retried a **stale key from a dead Vault instance**, twice a minute,
forever, while every dependent DAG failed.

Fixes: recreated `vault_agent` (`--no-deps`, so `vault` itself wasn't restarted/resealed);
**removed the hardcoded fallback key** from `auto_unseal.sh` so a missing env var now hits
the existing "no valid unseal keys found" branch and says so loudly instead of failing
silently; updated `docker/vault/token` (held a stale token from a previous Vault, which is
what caused the agent's separate `permission denied`/`invalid token` spam).
**Verified durable**: restarted the `vault` container and the agent re-unsealed it
unattended in ~5s. Silver DAG then re-ran clean (619 records for 2026-09-15), with Spark
session init back to ~5s (the 62s stall that preceded the old crash is gone) — confirming
the sealed-Vault→silver-failure causal chain.

Remaining agent warnings are for `kv/secret/data/rag/*` templates belonging to the
never-built Neo4j chatbot phase — expected, harmless, not chased.

### 2. `load_studio_postgres.py` — two separate bugs, both fixed

- The orphaned bare `p.add_argument()` (TypeError at parser construction) — deleted; all
  9 of `main()`'s params already had working declarations.
- **A second bug the plan didn't know about**, found only by running it: `_db_creds_from_airflow_sqlalchemy_conn()`
  returned `urlparse().password` **still percent-encoded** (`admin%40123`), so JDBC got the
  literal string and Postgres rejected it with `password authentication failed for user "admin"`.
  Fixed with `unquote()`. This is the **mirror image** of the `quote_plus` bug this project
  already hit twice (backend `core/config.py`, mlflow `entrypoint.sh`) — same `admin@123`
  password, opposite direction.

### 3. community_area OOM — fixed, model is now real

Spark workers `4g` → **`12g`** each (`docker/spark-jupyter-docker.yaml`; host has 31G/24G
available). Train tasks' `executor_memory` `3g` → **`8g`** (train only — it's the only task
that OOMed; build/score/load_studio stay at 3g). Cores left at 1/worker — the host's 2 vCPUs
are already the ceiling. Training script only `.limit(5).toPandas()`s to the driver, so no
driver-memory bump needed.

**community_area retrained successfully** (no `exitStatus 143`): Val MAE 0.214 / R² 0.593,
**Test MAE 0.216 / R² 0.585** — genuinely comparable to ward's 0.596, and a real 3-way split
(train 2025-02-23→2026-08-17, val 08-18→08-24, test 08-25→08-31). Registered as v2 and
promoted to Production (v1 smoke test archived). **All 3 area_types now have real models.**

### 4. Training window: 170 days → 540 days (~18 months)

`_TRAIN_START = _date_expr(-195)` → `_date_expr(-565)` in the DAG. Kept as a *rolling*
window (per user decision) so retrain cost stays flat as history accumulates — full-history
retraining is what OOMed community_area in the first place. Verified via
`airflow tasks render`: train 2025-03-02→2026-08-24, val/test unchanged and non-overlapping.

### 5. First real end-to-end DAG run (this DAG had NEVER run before — 0 DagRuns ever)

Triggered `manual__2026-09-25T05:00:00` (a Friday → scoring-only branch). Note: a **paused
DAG will not execute triggered runs**, so the DAG had to be unpaused to verify it at all —
Steps 7 and 8 of the plan necessarily merged. Run went **success** end-to-end: sensor →
both feature builders → branch (correctly took `scoring_only_marker`) → all 3
`promotion_join_*` → all 3 `score_*` → all 3 `load_studio_*`.

`studio_area_snapshot`: **0 rows → 61,200 rows**, exact math per area_type
(78/51/24 areas × 40 crime types [35 specific + 4 broad + 1 total] × 10 forecast days =
31,200 / 20,400 / 9,600). Target dates 2026-09-16→09-25.

**Predictions sanity-check as real**, not noise: Near North Side (area 8) tops at 30.0
predicted with THEFT dominant; Austin (25) at 29.5 with BATTERY — matching Chicago's actual
crime geography. Per-type split for area 8: THEFT 12.65 > BATTERY 3.62 > CRIMINAL DAMAGE 2.08.
(On *very* low-count areas the "top crime type" is noise among near-zero values — e.g. an
area predicting 1.4 total crimes showed CRIMINAL SEXUAL ASSAULT first. Artifact of tiny
numbers, not a ranking bug.)

`GET /api/studio/{area_type}` returns real rows for all 3; frontend's empty state is gone
and the table renders 78 community areas with predictions, ranges, top-3 crime types and
safety scores.

### Known gaps / follow-ups (not blocking)

1. **`area_name` is NULL** for every row — the DAG never passes `--community_areas_path`
   to `load_studio_postgres.py`, so the frontend falls back to "Community area 8" instead
   of "Near North Side". Cosmetic but very visible; the names exist in Postgres
   (`chicago_crime_new.community_area_names`) and `/api/map` already joins them.
2. `compute_crime_risk_drift.py` still unwired, stale default table names.
3. Evaluation/baseline-report tasks only run on the Monday branch — **not yet exercised
   against the real models** (this run was a Friday). Next Monday's scheduled run will be
   the first real test of `evaluate_*` + `generate_baseline_report`, and of the training
   branch under the new 8g/18-month settings via the DAG's own templating.
4. `airflow tasks test` still fails at the end with the known pre-existing `ab_user`
   FK error — the Spark work completes fine, only Airflow's metadata write fails. Left a
   harmless `__airflow_temporary_run_*` (state=failed, terminal) in the run list.
5. `model_role`/`champion` tag vs. Production stage inconsistency — still cosmetic.

## Session 16 (2026-09-26, continued): real area names, matched cards, rich map tooltips, reordered layout

### 1. Real area names for all 3 area_types — embedded at write time, not joined at query time

Per user's explicit constraint ("don't do a SQL join to find the name, embed the
names in the backend table itself, I don't want latency"): `load_studio_postgres.py`
now reads the ETL pipeline's existing lookup tables in `chicago_crime_new`
(`community_area_names` / `ward_names` / `district_names`) over JDBC **during the
Spark load** and writes the result into `studio_area_snapshot.area_name`. The serving
endpoint stays a single-table read — zero added query latency.

Replaced the old approach entirely: it was a `--community_areas_path` **parquet** arg
that the DAG never passed (hence every name was NULL) and that was gated to
`community_area` only. New `_AREA_NAME_SOURCES` map + `_area_names_df()` helper covers
all three; ids are cast to int since every lookup id is varchar and `district_names`
zero-pads them ("001"). New `--names_jdbc_url` arg defaults to `chicago_crime_new` on
the same server; `--community_areas_path` removed as dead code.

Result: **0 NULL names** across all 61,200 rows. Ward names turn out to be genuinely
useful descriptive strings ("West Town / Wicker Park / Bucktown"), not just "Ward 1".
The 3 placeholder ids that legitimately have no name (community_area 0, ward 0,
police_district 61 — the "unknown area" codes in the source data) are now labelled
"Unknown area" rather than falling through to a meaningless "Community area 0".

### 2. Map + crime-type cards now the same height

`.grid-2` `align-items: start` → `stretch`, `.crime-types` made a flex column whose
`.table-scroll` flexes into the leftover space. **Careful bit**: simply removing the
table's `max-height` made *both* cards stretch to ~4,200px (78 unbounded rows drive
the grid row height). Fixed by introducing a `--map-height` token (480px / 380px
mobile) used by both `.map`'s height and the table's `max-height` cap, so the map
bounds the row and the table scrolls inside it. Verified: both cards exactly 618px,
across all 3 area_types.

### 3. Richer map hover tooltip

Now shows area name (display font, uppercase), Safety score, Predicted with its
likely range, and the top 3 **broad** crime categories — matching the reference
design. e.g. `JEFFERSON PARK / Safety 91 / Predicted 3 (0–5) / TOP CRIMES /
Property, Violent, Drug`.

Data plumbing: the per-area totals fetch was **lifted from `CrimeTypeTable` into
`App`** and passed to both components, so the map's tooltips and the table share one
request instead of two. `CrimeTypeTable` only makes its own call for the per-area
breakdown when an area is selected. Added `top_crime_1/2/3` to the `StudioItem` type
(the broad rollups; `top_specific_crime_*` already existed) and a `broadCrimeLabel()`
formatter ("property_count" → "Property"). Tooltip DOM is still built with
`textContent`, never `innerHTML`.

**Non-obvious**: `studioTotals` had to go into the `<GeoJSON key=...>` too — Leaflet
binds tooltips once at mount, and the studio fetch resolves *after* the map's own,
so without it the tooltips would render with no studio data and never update.

### 4. Layout reordered

`hero → filters → [map | crime types] → next-7-days forecast → trend chart`
(was: forecast → trend → map/crime-types).

Verified in headless Chrome across community_area / ward / police_district: names
render, heights match (diff 0), tooltips correct, no console errors, no overflow at
390px. Lint + build clean.

## Session 17 (2026-09-26, continued): gold_ml forecasts now reach the future AND vary by day

User: "why does forecast by crime type only have data until Sep 25? I want it to change
for all future dates like the map does." Two genuinely separate root causes, both fixed.

### Cause 1 — the horizon never reached the future (MAX_HORIZON 10 → 20)

gold_ml scored `process_date .. process_date + MAX_HORIZON` where process_date is the
**last date with data**. Source data lands ~10-11 days late, so a 10-day horizon from
Sep 15 stopped at **Sep 25 — one day before today**. gold_ml had literally never
forecast a future date; the scoring code even hard-capped at MAX_HORIZON ("beyond that
the model is extrapolating past anything it was trained on"), so it couldn't.

Raised MAX_HORIZON to 20 in all three places that must agree (the DAG,
`train_crime_type_risk_area_model.py`, `score_crime_type_risk_area.py`).

**Knock-on constraint the DAG encoded and I had to preserve**: training expands each row
to horizons 1..MAX_HORIZON, so a row dated D needs its label from D+MAX_HORIZON —
`test_end + MAX_HORIZON <= target_date` or the test set's labels are future dates that
don't exist. Doubling the horizon meant shifting every window back 10 days:
train `-575..-35`, val `-34..-28`, test `-27..-21` (was `-565..-25`, `-24..-18`,
`-17..-11`), eval window `-30..-21`. Coverage is now Sep 16 → **Oct 5**, which fully
contains the map's Sep 27 → Oct 3 forecast strip.

### Cause 2 — the real one: predictions were identical for every future date

Even after extending the horizon, every target_date returned the *same* number
(Near North Side = 30.699 for Sep 16–22, 30.622 for Sep 23 on). Not a plumbing bug:
scoring fans **one as-of snapshot** across horizons 1..N, so the only input that differs
between dates is `horizon` itself — and the model barely used it.

The model *did* have `day_of_week`/`is_weekend`/`month`, but those describe the **as-of
date**, and training assigned them the same way (feature row keeps its own calendar
columns; the label comes from `event_date + horizon`). So train/serve were consistent —
the model was simply never told *what day it was predicting*. A tree model can't derive
`(as_of_dow + horizon) mod 7` on its own.

Fix: added **target-date** calendar features — `target_day_of_week`,
`target_is_weekend`, `target_month`, computed from `event_date + horizon` in training
and `process_date + horizon` in scoring (identical expressions, so no train/serve skew).
New `DERIVED_FEATURE_COLS` set marks these (and `horizon`) as computed-during-expansion
so the Iceberg feature-table select doesn't try to read them — that select was the first
retrain's failure.

**Result** — forecasts now vary by date with a real weekly rhythm (Near North Side):
Sat 34.0, Sun 31.5, Mon 28.3, Tue 28.8, Wed 28.9, Thu 29.0, Fri 31.6, Sat 33.6.
Weekends busiest, midweek quietest. The area *ranking* even reorders by day (Austin
overtakes Near North Side midweek).

All 3 models retrained twice (once for the horizon change, once for the new features)
and promoted; **accuracy improved slightly** each time rather than degrading:
community_area mae 0.216→0.214 / r2 0.585→0.592, ward 0.290→0.289 / 0.596→0.600,
police_district 0.447→0.439 / 0.729→0.740.

### Frontend

`/api/studio` calls now pass the selected date (`endpoints.studio(..., { date })`), so
the crime-type card follows the map's date picker instead of always showing the
pipeline's newest date. Applies to both the totals list and the per-area breakdown.
Empty-state message rewritten — it still claimed the pipeline was paused.

### Note for future work

The two pipelines reach different end dates by design: LightGBM/map runs to
today+7 (+1 buffer) = Oct 4, gold_ml to last_data+20 = Oct 5. They overlap fully today,
but if the source lag grows past ~13 days, gold_ml's window would start falling short of
the map's again. Worth deriving both from one shared "days ahead of today" notion if it
ever drifts.

## Session 18 (2026-09-27): Analytics page — temporal patterns + arrest KPIs, on a materialized view

New `/analytics` page (first routed page in the app), built from the reference repo
github.com/Vigneshwarr3/chicago-crime-dashboard — a **Dash/Plotly** app, so nothing was
copied directly; what transferred was its *architecture*: it precomputes an aggregate
cube (`groupby(Year, Month, DayOfWeek, Hour, PrimaryType, District, CommunityArea,
Arrest).size()`) to parquet at build time and only ever does cheap secondary
aggregations against that. Same idea here, as a Postgres materialized view.

### The latency question (user asked: new table, or redundant?)

Measured before deciding. Live queries against `crime_incidents` (1.58M rows): hour-of-day
816ms, day-of-week 815ms, year×type 516ms, arrest-rate-by-type 441ms — **and a query
filtered to one year + one crime type still took ~500ms**. That last number is the whole
argument: `crime_incidents` has **zero indexes**, so Postgres seq-scans all 1.58M rows and
evaluates `EXTRACT()` on each regardless of how selective the WHERE clause is. Filtering
harder doesn't help without an access path.

Built `temporal_crime_stats` — a materialized view at grain
`year × crime_type × day_of_week × hour × arrest → incident_count`. **42,719 rows** vs
1.58M. Same queries now **6.7ms**, **41ms** end-to-end through the API. Cross-checked
against the raw table: arrest rate 13.022% both ways.

Materialized view rather than a hand-maintained table specifically because the refresh is
then one line (`REFRESH MATERIALIZED VIEW CONCURRENTLY`) instead of owned aggregation +
insert + idempotency code. `CONCURRENTLY` (which needs the unique index on the full grain)
because the backend serves this view to live traffic and a plain REFRESH holds an
exclusive lock for its ~2.3s. DDL lives in
`backend/src/chicago_crime_backend/sql/temporal_crime_stats.sql`, deliberately outside
Alembic for the same reason `models/existing.py` keeps ETL-owned tables out of it.
Refreshed nightly by a new 4th task on `chicago_crime_bronze_etl_dag`, chained after
`load_to_postgres` (so it auto-skips on no-data days via the default trigger rule).

Full reasoning written up in `to be learned.md` per standing instruction.

### Backend

`ARREST` (boolean) and `YEAR` were present in the DB but **unmapped** in
`models/existing.py` — added, plus a mapping for the new view. New `analytics`
vertical slice (schema/service/router) following the `stats` pattern; one combined
`GET /api/analytics?start_year=&end_year=&crime_type=` rather than four endpoints, since
all four payload pieces come from the same small view.

**Filter-scope decision worth knowing**: the crime-type filter scopes the heatmap and
pattern insights **only**. The KPI card and arrest-by-type chart are comparisons *across*
crime types ("which type has the highest arrest rate") — filtering them to one type would
compare it against itself and leave a one-bar chart. The UI caption says so on screen so
it doesn't read as a bug, and a test asserts the contract directly.

A minimum-volume floor (`MIN_VOLUME_FOR_RATE_RANKING = 30`) keeps the highest/lowest-rate
callouts meaningful — without it a crime type with 2 incidents and 2 arrests takes the
headline at "100%".

6 new service tests (31 total, all passing). `tests/conftest.py` needed a one-line fix:
it seeds every table in `existing_metadata` and did `LOOKUP_ROWS[table.name]`, which
KeyError'd once the view was mapped — now `.get()`, so tables without fixture rows are
created empty.

### Frontend

First routing in the app: added `react-router-dom` v6, wrapped in `BrowserRouter`. The
Forecast page's entire body was moved **verbatim** (sed-extracted, not retyped) into
`pages/ForecastPage.tsx`; `App.tsx` is now just the shared header + `<Routes>`. Verified
unchanged in-browser: same 5 sections, 77 map areas, 7 forecast cards, no console errors.
`.site-nav` became a real two-item `<nav>` with active states (additive CSS only).

New components: `TemporalHeatmap` (7×24 CSS grid — recharts has no heatmap primitive —
shaded by **reusing `colorScale.ts` unchanged**, same red ramp as the crime map),
`PatternInsights`, `KpiCard`, `ArrestByCrimeTypeChart` (recharts stacked bars, green
arrests / red no-arrest), plus two card wrappers. Year range is two `<select>`s rather
than a slider — no slider exists anywhere in this app and recharts has none, so this
reuses the existing `.field`/`<select>` pattern exactly.

### Data-quality finding (surfaced, not hidden)

Hour 0 is the "peak" hour (112,558 incidents) but **18,948 of 37,085 in 2023-24 sit at
exactly 00:00** — that's how the source records incidents with an unknown time. It's a
recording artifact, not a midnight crime wave. The heatmap carries a note saying so
rather than silently dropping or reweighting those rows.

Verified end-to-end in headless Chrome: 168 heatmap cells, real KPIs (13.8% overall
arrest rate; Liquor Law Violation highest at 97.1%, Intimidation lowest at 2.4% — both
plausible), year filter changes everything, crime-type filter changes only the heatmap
(Narcotics peaks Wed 11 AM vs the overall Fri 12 AM — proactive daytime drug policing,
a genuinely different and sensible pattern), direct `/analytics` URL load works, no
mobile overflow, no console errors. Lint + build clean both sides.

### Deployment note

`BrowserRouter` means any production static server for the built frontend must fall back
to `index.html` for unknown paths, or a hard refresh on `/analytics` 404s. Fine under
`vite dev`/`preview`; worth checking whenever this ships behind a real web server.

## Session 19 (2026-09-27, continued): public deployment at chicagocrimeproject.vigneshwarr.com

Served through the **existing** `vscode-tunnel` cloudflared tunnel — the same one already
fronting `code.vigneshwarr.com` and `text2sql.vigneshwarr.com` — rather than standing up
new infra. One more ingress rule, one more DNS CNAME.

### What was built

`frontend/Dockerfile` (multi-stage: node:22-alpine builds, nginx:1.27-alpine serves — the
final image has no node_modules/toolchain) + `frontend/nginx.conf` + `frontend/.dockerignore`.
New `frontend` service in `backend/docker-compose.yml`, image `chicago-crime-frontend:latest`,
container `chicago_crime_frontend`, published on **127.0.0.1:9534** (loopback-bound
deliberately — only the local cloudflared needs to reach it; nothing is published to the
public internet except through the tunnel).

nginx does three things:
1. **SPA fallback** (`try_files $uri $uri/ /index.html`) — without this a hard load of
   `/analytics` 404s, the exact gotcha flagged when routing was added in Session 18.
   Verified by loading `http://localhost:9534/analytics` directly, not just by clicking.
2. **`/api/` → `chicago_crime_backend:8000`** over `data-infra-network`. Same-origin, so
   **no CORS config is needed at all** and the backend's port doesn't need public exposure.
   The frontend build sets no `VITE_API_BASE_URL`, so it calls `/api` relative to its own
   origin.
3. **Cache headers**: `/assets/` (content-hashed) immutable for a year; `index.html`
   `no-cache`, or a browser keeps requesting asset hashes that no longer exist after a deploy.

### DNS

`cloudflared tunnel route dns vscode-tunnel chicagocrimeproject.vigneshwarr.com` — done,
CNAME → `b654722f-05a0-4a38-8c73-f55357c847a0.cfargotunnel.com`. Runnable as the `vicky`
user because `~/.cloudflared/cert.pem` exists; no root needed for this part.

### The one step that needs root (handed to the user)

`/etc/cloudflared/config.yml` is root-owned and this account only has passwordless sudo
for `/snap/bin/docker`, so the ingress rule and service restart were left for the user:

```
sudo cp ~/.cloudflared/config.yml /etc/cloudflared/config.yml
sudo systemctl restart cloudflared
```

`~/.cloudflared/config.yml` was already updated to the exact desired content (the two
copies were byte-identical beforehand; a timestamped `.bak-` backup was taken first), so
the cp is a safe one-liner rather than hand-editing. **Ingress order matters** — the new
hostname sits above the `- service: http_status:404` catch-all.

### Security posture

Audited before exposing: every route the API serves is **GET-only**
(`/api/analytics`, `/api/map/{granularity}`, `/api/stats/summary`,
`/api/studio/{area_type}`, `/api/trend/{granularity}`, `/health`) — no mutation surface.
The tunnel exposes only the three hostnames listed in its ingress; Postgres, MinIO,
Airflow, MLflow, Spark and Vault have no ingress rule and stay unreachable from the
internet.

Worth knowing: `/api/map/{granularity}` returns ~2MB (mostly polygon geometry, see the
latency note in `to be learned.md`). It's public now, so that's 2MB per uncached request
if anyone hammers it — Cloudflare caching rules or a small rate limit would be the fix if
it ever matters.

### Designed for the RAG chatbot to slot in later

`nginx.conf` carries a commented, ready-to-uncomment `location /chat/` block proxying to
`chicago_crime_rag:8000`, including the two settings streaming chat actually needs
(`proxy_buffering off`, `proxy_read_timeout 600s`) and the websocket variant alongside.

Deliberately a **path on this same hostname**, not a separate subdomain: the chatbot is
meant to be *embedded* in this dashboard, and same-origin means no CORS, no second tunnel
ingress rule, and no second hostname to manage. Turning it on later is: start the service
on `data-infra-network`, uncomment the block, rebuild the frontend image. **No DNS change,
no tunnel change, no root access needed** — which is the whole point, since root is the
one thing this account can't do unattended.

## Session 20 (2026-10-05): the 7-day Spark outage — `chicago_crime_gold_ml_dag` and `chicago_crime_silver_dag` had been failing since 2026-09-28

User report: "my gold ml dag is failing." It had been failing **every day for a week**, and
so had Silver. Neither DAG had a bug. The Spark cluster had been dead the whole time.

### The symptom chain (why the gold DAG looked like the problem)

`chicago_crime_gold_ml_dag` died on its **first** task, `wait_for_silver_dag`, on every run.
Every one of its log dirs from 2026-09-28 onward contains exactly one task:

```
airflow.exceptions.AirflowException: Some of the external tasks ['run_silver_etl']
in DAG chicago_crime_silver_dag failed.
```

That is the `ExternalTaskSensor` behaving **correctly** — `failed_states=["failed","skipped"]`
makes it fail fast instead of poking for 3 hours. The gold DAG was the messenger, not the
culprit. One level up, `chicago_crime_silver_dag.run_silver_etl` was failing in
`spark.read.parquet(input_path)` with:

```
py4j.protocol.Py4JJavaError: An error occurred while calling o43.read.
: java.lang.IllegalStateException: LiveListenerBus is stopped.
```

### Root cause 1 (the actual outage): the Spark containers had no restart policy

`docker inspect` across the whole stack — the single most useful command of this session:

| service | restart policy | started |
|---|---|---|
| airflow_scheduler, airflow_webserver, postgres_db, minio, mlflow, vault, backend, frontend, … | `unless-stopped` | 2026-10-04 01:25 |
| **spark_master, spark_worker_1, spark_worker_2** | **`no`** | 2026-10-05 14:49 |

`docker/spark-jupyter-docker.yaml` was the **only** compose file in the project whose
services had no `restart:` key. (The irony: the commented-out `jupyter-notebook` service in
that same file *did* have `restart: unless-stopped`.) So when the Docker daemon restarted,
every other container in the stack came back automatically and the three Spark containers
stayed down.

`docker logs spark_master` confirms the window exactly — its last line before the restart:

```
26/09/28 05:12:04 INFO Master: 9cbb1a6d6926:41837 got disassociated, removing it.
26/10/05 14:49:40 INFO Master: I have been elected leader! New state: ALIVE
```

The master served its last app at **2026-09-28 05:12:04** — seconds after the final
successful gold run ended (05:12:05) — and was not alive again until it was manually started
at **2026-10-05 14:49**. That is a precise match for the failure window: last green gold run
= logical date 2026-09-27, first failure = logical date 2026-09-28.

So `LiveListenerBus is stopped` meant: in `client` deploy mode the driver (inside the Airflow
container) tried to register with `spark://spark-master:7077`, retried for ~60s, gave up, and
stopped its own `SparkContext`. `getOrCreate()` still returned a `SparkSession` object, the
script logged "Spark session initialized.", and the *next* call touching `sharedState` —
`spark.read` — blew up on the already-stopped listener bus. The 62-second gap between
"Starting Chicago Crime Silver ETL" (02:12:20) and "Spark session initialized." (02:13:22) in
the task log is that registration timeout.

**Nothing in bronze was affected** — `chicago_crime_bronze_etl_dag` uses Socrata → MinIO →
Postgres with no Spark, so all 7 raw Parquet files (`day=18` … `day=24`) landed on schedule
throughout the outage. The data was never lost, only un-processed.

**Fix:** `restart: unless-stopped` on all three Spark services, added to the shared
`x-spark-image` anchor in `docker/spark-jupyter-docker.yaml` so master and both workers
inherit it (a master with no workers is just a slower version of the same outage). Applied to
the already-running containers with `docker update --restart unless-stopped spark_master
spark_worker_1 spark_worker_2` — which takes effect **without recreating them**, so no
downtime and no risk of a surprise image rebuild. `docker compose config` verified all three
services now resolve `restart: unless-stopped`.

### Root cause 2 (why it took a week to notice): all Spark driver logging was silently discarded

The task logs were close to useless, and this is the more interesting bug. Every Spark task
log in this project started with:

```
SLF4J: Failed to load class "org.slf4j.impl.StaticLoggerBinder".
SLF4J: Defaulting to no-operation (NOP) logger implementation
```

`geotools-wrapper-1.8.1-33.1.jar` bundles an **unshaded slf4j-api 1.7** at `org/slf4j/` —
confirmed by the 1.x-only classes inside it (`org/slf4j/spi/LoggerFactoryBinder.class`,
`org/slf4j/helpers/MarkerIgnoringBase.class`, both removed in slf4j 2.x) — and ships no
binding. Because `spark.driver.extraClassPath` is **prepended ahead of Spark's own jars**,
that 1.7 copy shadowed Spark's `slf4j-api-2.0.7.jar`; slf4j 1.7 then went looking for
`org.slf4j.impl.StaticLoggerBinder`, which Spark's `log4j-slf4j2-impl` does not provide, and
fell back to a NOP logger.

Net effect: **every Spark driver log line went to /dev/null.** The only output reaching the
Airflow task log was the job script's own Python `logging` calls. So the log jumped straight
from `INFO:__main__:Spark session initialized.` to a bare `LiveListenerBus is stopped`, while
Spark's own explanation — `All masters are unresponsive! Giving up.` — was thrown away. With
driver logging working, this outage would have been a 10-second diagnosis instead of a
week-long mystery.

**Fix:** both `chicago_crime_silver_dag.py` and `chicago_crime_gold_ml_dag.py` now build
`spark.driver.extraClassPath` from a parse-time glob of `/opt/airflow/jars/*.jar` with
`geotools-wrapper` filtered out, instead of the bare `/opt/airflow/jars/*` wildcard. Globbed
rather than hardcoded so a jar version bump in `Dockerfile.airflow` can't silently drop
something off the classpath, with a fallback to the old wildcard if the directory isn't
visible at parse time (e.g. linting the module outside the container).

Safe to exclude because **nothing either DAG submits uses Sedona/geotools**: the spatial
enrichment path in `chicago_silver_layer_etl.py` is gated behind `--*_path` args neither DAG
passes, and Sedona's SQL extensions aren't registered in `SPARK_CONF` either
(`spark.sql.extensions` is Iceberg-only), so `ST_*` would fail regardless. The script has no
`import sedona` at all. **If spatial enrichment is ever wired up, geotools has to go back on
the driver classpath — strip `org/slf4j/**` out of the jar when you do, or driver logging
goes dark again.** The executor classpath (`/opt/bitnami/spark/extra-jars/*`) was left alone;
executor logs don't land in the Airflow task log anyway.

Verified on the re-run of `run_silver_etl` for logical date 2026-10-02 (`attempt=4.log`,
first task to pick up the new conf), against `attempt=1.log` from the outage:

| | before | after |
|---|---|---|
| `StaticLoggerBinder` / NOP-logger warnings | 2 | **0** |
| Spark driver `INFO` lines in the task log | **0** | **142** |

and the previously-invisible lines that would have named the cause outright are now there:

```
INFO StandaloneAppClient$ClientEndpoint: Connecting to master spark://spark-master:7077...
INFO StandaloneSchedulerBackend: Connected to Spark cluster with app ID app-20261005151725-0008
INFO StandaloneSchedulerBackend: Granted executor ID .../0 ... with 1 core(s), 3.0 GiB RAM
```

The task still succeeded on the new classpath, so excluding the jar broke nothing.

### Recovery

No code changes were needed to make Spark work again — the first re-run of
`run_silver_etl` for 2026-09-28 succeeded on the **unmodified** DAG as soon as the cluster
was up, which is what confirmed the dead cluster was the sole cause rather than one of
several problems.

Both fixes above are therefore hardening, not the repair. The repair was re-running the
backlog. Silver was backfilled for all 7 stuck logical dates (2026-09-28 … 2026-10-04) with
`airflow tasks clear -t "run_silver_etl|validate_silver"`; `max_active_runs=1` serializes them
at ~2.5 min each. Safe to re-run because `chicago_silver_layer_etl.py` writes with Iceberg
**dynamic partition overwrite**, so a re-run replaces that `process_date` partition rather
than appending duplicates. Confirmed in MinIO — fresh data files and Iceberg snapshots for
`process_date_day=2026-09-18` … `2026-09-24`, closing the 7-day hole in the Silver table.

Gold was then backfilled for the same 7 logical dates. Also idempotent:
`build_crime_type_risk_area_features.py` and `build_gold_iceberg_ml_features.py` use dynamic
partition overwrite, `score_crime_type_risk_area.py` does `DELETE … WHERE` scoped to its
process_date before appending, and `load_studio_postgres.py` deletes its
`studio_area_snapshot` scope before reloading. Only **2026-09-28 is a Monday**, so exactly
one of the 7 runs takes the training branch and the other six are scoring-only. All three
registered models already had a `Production` version (v4 for each of
`chicago_crime_area_risk_{community_area,ward,police_district}`), so the scoring-only runs
had a model to score with.

### Note: a same-day manual trigger of the gold DAG can never succeed

Worth knowing before anyone tries to "just re-run it" from the UI. Both Spark DAGs' sensors
use `execution_date_fn` to map onto the upstream DAG's schedule time on the **same calendar
date** (gold 05:00 → silver 02:00 → bronze 01:30). But Airflow creates the run for logical
date D only *after* interval D closes — silver's logical-2026-10-05 run executes on
2026-10-06 at 02:00. So a gold run manually triggered at 14:50 on 2026-10-05 pokes for
`chicago_crime_silver_dag` at `2026-10-05T02:00:00`, which **does not exist yet**, and sits
in `up_for_reschedule` until its 3-hour timeout. That is exactly what the
`manual__2026-10-05T14:50:30` run in the history was doing. To re-run gold, clear the
tasks of an existing scheduled run (`airflow tasks clear chicago_crime_gold_ml_dag -s
<ts> -e <ts>`) rather than triggering a new one.

### Second, unrelated outage found the same day: `predict_daily_dag` and the double-encoded password

The user then reported "I can't see the forecast." Different DAG, different root cause, and it
had been failing **longer** — since logical date **2026-09-26**, two days *before* the Spark
outage. Bronze was healthy and the `wait_for_etl_dag` sensor passed; the `predict_daily` task
itself died after 13 seconds:

```
sqlalchemy.exc.OperationalError: (psycopg.OperationalError) connection failed:
FATAL:  password authentication failed for user "admin"
```

**Root cause: one Vault secret, two consumers with opposite encoding contracts.**
`kv/airflow/variables/PG_PASSWORD` held `admin%40123` — the **URL-encoded** form:

| consumer | what it did with `PG_PASSWORD` | result |
|---|---|---|
| `chicago_crime_bronze_etl_dag` | interpolated it straight into `postgresql://admin:{pw}@host` | `%40` → `@`, **worked** |
| `predict_daily_dag` → backend `core/config.py` | `quote_plus(pg_password)` | `admin%40123` → `admin%2540123`, **failed** |

The backend expects the **raw** password and encodes it itself — `config.py`'s own comment says
so ("this DB's actual password does [contain '@'], e.g. `admin@123`"). Bronze's default was
deliberately pre-encoded because it interpolates into a URL where a literal `@` would be parsed
as the host separator. Both were internally consistent; they just couldn't share one variable.
The DAG's `'admin@123'` fallback never fired, because the variable *existed* — just in the wrong
encoding for that consumer. Verified over TCP from the Airflow container: raw `admin@123`
authenticates, Vault's value did not.

Note `predict_daily_dag.py`'s mtime is **2026-09-26** — the same day the failures start. The
Sep 26 edit that moved it onto Vault-backed Variables is what introduced the mismatch.

**Fix — store the secret, encode at the boundary** (the direction `backend/core/config.py`
already had right), rather than keeping a pre-encoded secret and teaching the other consumer to
decode:

- `kv/airflow/variables/PG_PASSWORD` → raw `admin@123` (kv-v2, so v1 remains as a rollback point)
- `chicago_crime_bronze_etl_dag.py`: `quote_plus()` at **both** `pg_url` f-strings
  (`load_to_postgres` and `refresh_temporal_crime_stats`), default → `admin@123`
- `airflow/minio_to_postgres.py` **and** the identical `scripts/minio_to_postgres.py`:
  `quote_plus()` in `_pg_engine()`, default → `admin@123`. Easy to miss — this third URL-builder
  reads the same env var (bronze does `os.environ[k] = v` for every cred before importing it),
  and it is the one site not mentioned in the first pass of the diagnosis.
- `predict_daily_dag.py`: **no change needed** — it already passed the raw value through.

⚠️ These had to land together. Changing Vault alone breaks bronze (`postgresql://admin:admin@123@postgres_db:…`
— the `@` becomes the host separator); changing the code alone double-encodes.

Verified: both credential paths connect (raw → psycopg direct; `quote_plus` → URL segment
`admin%40123`), bronze's `load_to_postgres` + `refresh_temporal_crime_stats` re-ran green on the
new design, and `predict_daily_dag` went green through Airflow.

### The forecast needed no backfill — one run covers everything

Worth recording, because the instinct is to reach for `airflow dags backfill` and that is wrong
here. `predict_daily.py`'s `main()` takes **no date argument** and ignores `logical_date`
entirely. It derives its own window:

```python
today          = datetime.now(CHICAGO_TZ).date()        # 2026-10-05
last_data_date = max(crime_incidents.INCIDENT_DATE)      # 2026-09-24  (~10-day Socrata lag)
steps = (today - last_data_date).days + forecast_days_ahead + STALENESS_BUFFER_DAYS  # 11+7+1 = 19
```

and `write_predictions` does `DELETE … WHERE geography_type=… AND date IN (…)` before inserting,
so re-running is safe. One run therefore produced **2026-09-25 … 2026-10-13** — the past gap
*and* the next 7 days, in a single recursive chain. `airflow dags backfill` would have created N
runs that each recompute the identical window and overwrite the same rows (`catchup=False`, and
`logical_date` is unused).

The table had maxed out at 2026-10-04 — exactly what the last good run (09-26: today 09-26 + 7 +
1) produced, which is itself confirmation of the formula. After the fix: 2026-10-13 for all three
of `district` / `police_district` / `ward`, 150 geographies per future day.

Also: `ml/backtest.py --days N` is the tool for dates **on or before** the last real data
(one-step-ahead, scored against actuals for the trend chart; already populated back to
2024-09-15). It is not the tool for the live forecast gap — different purpose, easy to grab by
mistake.

### Still open (not fixed, deliberately)

**Nothing alerted.** Three DAGs failed silently — `chicago_crime_silver_dag` and
`chicago_crime_gold_ml_dag` for seven days, `predict_daily_dag` for nine — and the only detection
channel in all three cases was the user eventually noticing something missing in the UI. No DAG's
`default_args` has `on_failure_callback` or `email_on_failure`, and there's no Spark-master
healthcheck. The restart policy and the credential fix stop *those two* causes from recurring,
but the detection gap is the thing that turned both into week-long outages, and it is still
there. An `on_failure_callback` on the DAGs, or a healthcheck on `spark-master:8080`, is the
obvious follow-up — not done here because it's a new mechanism (needs a notification channel
chosen) rather than a repair of what broke.

**A same-day manual trigger can't satisfy any of these sensors** (see the note above for gold;
`predict_daily_dag` has the identical trap, mapping to bronze at `01:30` on a calendar date whose
bronze run isn't created until the next morning). Recovery is always `airflow tasks clear` on an
existing scheduled run, with **full `+00:00` timestamps** — bare dates like `-s 2026-10-04`
silently match nothing ("Nothing to clear") because the logical dates sit at 01:30/02:00/04:00/05:00.

## Session 21 (2026-12-08): RAG chatbot scoped; `crime_incidents` indexed

Work between Session 20 and here (committed as `21fd73c` on 2026-11-20) was not logged in
this file. Branch for the chatbot work: **`feat/rag-chatbot`** (commit only when asked).

### RAG chatbot decisions (user-confirmed; do not re-litigate)

- **Neo4j GraphRAG**, self-hosted **Community** edition in Docker. Graph holds a **rolling
  window of whole calendar years: the last 5 full years + current year-to-date** (today:
  2021-01-01 onward). New data is added to the graph nightly; data older than the window is
  pruned. Extends the existing unwired `airflow/chicago_crime_scripts/gold/build_gold_neo4j_nodes_edges.py`
  model (Crime/Date/Location/CrimeType) with **area nodes** (community area, ward, district,
  beat) and **ADJACENT_TO** links. NB: `prune_old_neo4j_data.py` defaults to a 365-day
  retention and must change.
- **Questions that touch any date before the window go to SQL** (`chicago_crime_new`, all
  2001+ data), **whole question to SQL** (no splitting), reusing `sql_chatbot`'s SQL-writing
  prompt + validate/retry loop (copied into Python; `sql_chatbot` itself stays untouched and
  live). Its relevance prompt says "2020 to present", which is stale: fix only in our copy.
  NB: `sql_chatbot` already runs `openai/gpt-oss-120b` (the "Llama-3.3-70B" note in the
  sql_chatbot section above is outdated).
- **Forecasts are read from Postgres**, not copied into Neo4j.
- **MCP:** the graph agent talks to Neo4j through Neo4j's official Cypher MCP server
  (matches the `NEO4J_MCP_URL` already in the Vault template). Write tool not exposed; read
  transactions + Cypher validation, since Community edition has no RBAC (no read-only users).
- **Multi-agent LangGraph** (Python): supervisor; graph analyst (text-to-Cypher); SQL analyst
  (pre-window); knowledge agent (Neo4j vector index over a small text corpus: glossary, area
  profiles, example question→Cypher pairs); forecast agent; chart agent; answer writer.
- **LLM:** Groq `openai/gpt-oss-120b`, **same Groq key as sql_chatbot** (free tier now;
  limits are shared with the live text2sql bot). **Embeddings:** Mistral API.
- **Charts:** agent emits **Vega-Lite** specs rendered client-side (`vega-embed`), never
  LLM-written code; query result rows are attached by the backend, not typed by the LLM.
- **Memory:** server-side LangGraph Postgres checkpointer keyed by a per-tab id held in
  `sessionStorage` (gone when the tab closes). Server-side expiry: **24 h of inactivity**.
- **Langfuse:** new project **"chicago crime project"**, tracing mirroring sql_chatbot (one
  `chat` trace per question, sessionId = tab id, per-LLM-call generations with token usage,
  outcome tag, 👍/👎 as `user_feedback` score). Langfuse is on `observability-network`, not
  `data-infra-network`: the chat service must join both.
- **Dedicated `/chat` page**, **public**, **no rate limits for now** (user will add later).
  The chat API moves to `/rag-api/` since `/chat` is now a page route (nginx's prepared
  `/chat/` block needs adjusting).
- **Secrets:** the user runs all Vault commands themselves (auto mode also blocks Claude from
  using the root token at `docker/vault/token`).

### `crime_incidents` indexes: done, measured

`backend/sql/001_crime_incidents_indexes.sql` (re-runnable): 7 indexes built `CONCURRENTLY`
(about 1 GB total, 1m40s): `INCIDENT_DATE`; `(YEAR, CRIME_TYPE)`; `CRIME_TYPE_CLEAN`;
`(COMMUNITY_AREA|DISTRICT|WARD, INCIDENT_DATE)`; and an **expression index on
`("PROCESS_DATE"::date)`** for the bronze DAG's nightly delete (verified via EXPLAIN: it is
now a bitmap index scan, not a full scan). Typical queries went from 1.3–2.7 s to 3–50 ms;
live `/api/stats/summary` ~5.4 s → 0.76 s, `/api/trend/district` ~2.5 s → 0.14 s. Full table
in `to be learned.md`.

### Findings (not fixed)

- **`postgres_db` `/dev/shm` raised 64 MB → 1 GB: FIXED same day.** `VACUUM (ANALYZE)` had
  failed with "could not resize shared memory segment … No space left on device" (shm, not
  disk), which would also have hit the chatbot's large parallel SQL queries. Added
  `shm_size: 1g` to `docker/postgres-docker.yaml` (backup `postgres-docker.yaml.bak-20261208`)
  and recreated with `docker compose -f postgres-docker.yaml up -d postgres` at 16:46 UTC
  (user-approved). Same image sha (`cafbe13c…`), same volume `docker_postgres_data`, ~2 s down.
  Verified: 8,678,026 rows + 7 valid indexes intact; `VACUUM (ANALYZE, PARALLEL 2)` now
  succeeds (2.1 s); dashboard, text2sql, Langfuse and MLflow all return 200 with no container
  restarts. `airflow_scheduler` crashed once on losing its metadata DB (`cars_db`) and its
  `unless-stopped` policy restarted it; `airflow jobs check` shows it alive, no import errors.
  Ignore compose's "orphan containers" warning (other services share project name `docker`);
  **never** pass `--remove-orphans` here.
- **`ai_agent` role** (user-created; there is no role named `agent`): SELECT-only on every
  `chicago_crime_new` table + the `temporal_crime_stats` view, can't write anywhere. Missing:
  no `statement_timeout`; no SELECT on `chicago_crime_analytics.studio_area_snapshot`
  (per-crime-type forecasts).
  User approved `statement_timeout = '15s'` + that GRANT; the user runs the commands
  (given in-session alongside the Vault commands, plus a new `chicago_crime_chat` DB /
  `chat_checkpointer` role for LangGraph checkpoints). **Not yet run as of 16:50 UTC.**
- `docker/vault/rendered/rag.env` was last rendered **2026-04-21** (old Vault instance);
  its values are stale and get replaced once the user writes the new secrets.
- `crime_incidents`: 8,678,026 rows but 8,678,020 distinct `INCIDENT_ID`s: **6 duplicates**.
  Not investigated.

### Phase 0 (Neo4j + MCP), started 2026-12-08

- **User ran all secret/DB commands.** Verified: `ai_agent` has `statement_timeout=15s` and
  SELECT on `chicago_crime_analytics.studio_area_snapshot`; `chat_checkpointer` role and
  `chicago_crime_chat` DB (owner `chat_checkpointer`) exist. Vault paths written by the user:
  `secret/data/rag/{mistral,groq,langfuse/client,checkpoint,postgres_agent}`,
  `secret/data/neo4j/admin` (KV-v2 mount `kv`).
- **`vault_agent` had stopped rendering.** No file in `docker/vault/rendered/` had changed since
  April, and the container had logged nothing since the Dec 5 host restart. After about 12
  failed retries on a missing secret the agent stops re-reading that template, so newly
  written secrets are never picked up until it restarts. Only `airflow-docker.yaml` consumes
  a rendered file (`airflow.env`, read only at container creation). **Restarting the agent is
  the user's step** (auto mode blocks Claude from doing it): `sudo docker restart vault_agent`.
- **Template changes** (backups: `docker/vault/templates.bak-20261208/`,
  `rendered.bak-20261208/`, `agent.hcl.bak-20261208`):
  - `rag.env.ctmpl`: LangSearch block wrapped in a template comment (a missing secret blocks
    the whole file and web search is out of scope); added `AGENT_PG_USER`/`AGENT_PG_PASSWORD`
    from `rag/postgres_agent`; `LANGFUSE_HOST` → `http://langfuse-web:3000` (the old
    `langfuse` name doesn't resolve).
  - `neo4j.env.ctmpl` now holds **only `NEO4J_AUTH`**. Tested: the neo4j image turns every
    `NEO4J_*` env var into a setting, and with `NEO4J_USERNAME`/`NEO4J_PASSWORD` present Neo4j
    5 exits with "Unrecognized setting … PASSWORD". Memory settings moved to the compose file.
  - New `neo4j-mcp.env.ctmpl` (`NEO4J_USERNAME`/`NEO4J_PASSWORD`, same secret), registered in
    `agent.hcl`, so the MCP container gets only the Neo4j credential.
- **`docker/neo4j-docker.yaml`** (compose project `neo4j`): `neo4j:5.26-community` (5.26.34,
  digest-pinned), APOC with `dbms.security.procedures.allowlist=apoc.meta.*` (no URL/file
  procedures), 2G heap + 2G page cache, ports 127.0.0.1:9536 (browser) / 9537 (bolt),
  `restart: unless-stopped`, healthcheck. `neo4j-mcp` = `mcp/neo4j-cypher` v0.6.0
  (digest-pinned), HTTP transport at `http://neo4j-mcp:8000/mcp/`, `NEO4J_READ_ONLY=true`
  (write tool hidden), 20 s read timeout, 3000-token response cap, allowed hosts
  `neo4j-mcp[:8000]`, no host port. Its read path classifies queries with `EXPLAIN` and
  blocks `query_type` containing "w", then runs with READ routing. Schema writes ("s") must
  be tested to confirm READ routing rejects them.

### Phase 0: DONE and verified (2026-12-08)

**Secrets** (checked by shape and live API calls, values never printed): Mistral key → HTTP 200
on `/v1/models`; Langfuse keys → project `chicago_crime_project`; checkpoint URI connects as
`chat_checkpointer` @ `chicago_crime_chat` and can create/drop tables; `ai_agent` connects with
`statement_timeout=15s`, reads `crime_incidents` and `studio_area_snapshot`, and gets
"permission denied" on CREATE TABLE and DELETE. **Groq key in Vault is wrong**: 57 chars with
whitespace (the copy command didn't strip a space from `sql_chatbot/web/.env`). The trimmed
value equals sql_chatbot's key; the user re-runs a corrected command. The agent re-reads
existing secrets every ~5 min, so no restart is needed after that.
`rendered/neo4j-mcp.env` is root-owned 0640 (fine for compose, which runs as root).

**Running:** `neo4j` (healthy, 5.26.34 community) + `neo4j-mcp`, via
`sudo docker compose -f docker/neo4j-docker.yaml up -d` (project `neo4j`).

**SECURITY BUG FOUND AND PATCHED in upstream mcp-neo4j-cypher v0.6.0.** `server.py` passes
`routing_control=RoutingControl.READ` to `execute_query`, but neo4j driver 6.1.0's keyword is
`routing_`. The unknown kwarg is silently sent as a Cypher *parameter*, so every "read" query
ran in **WRITE** mode. The tool's EXPLAIN pre-check only blocks `query_type` "w", so schema
writes ("s": CREATE/DROP INDEX, constraints) went through `read_neo4j_cypher` even with
`NEO4J_READ_ONLY=true`. Reproduced: CREATE INDEX via the read tool created a real index
(dropped). Ruled out first: EXPLAIN does not execute schema commands; Neo4j itself does reject
all writes when the access mode really is READ (bolt:// and neo4j:// alike). Fix:
`docker/neo4j-mcp/Dockerfile` → image `custom-neo4j-mcp:0.6.0-routingfix` (sed
`routing_control=` → `routing_=`, build fails if the patch doesn't apply). Also
`NEO4J_SCHEMA_SAMPLE_SIZE=1000` must be set, or `get_neo4j_schema` sends `sample: None`.
Remove the patch when upstream fixes it. Worth reporting upstream.

**Verified after the patch** (`docker/neo4j-mcp/smoke_test.py`, re-run after any image change):
tools = `get_neo4j_schema`, `read_neo4j_cypher` only; schema + read OK; data write rejected
by the pre-check; schema write rejected by Neo4j (AccessMode); `apoc.load.json` not registered
(allowlist works, built-in `db.index.vector.*` still available); `write_neo4j_cypher` unknown;
foreign Host header → HTTP 400; nothing left in the DB. Vector index round-trip works (cosine,
exact match 1.0). The MCP server still answers after `docker restart neo4j` (driver reconnects).

**Note for Phase 1/2:** the MCP read path is now safe on its own, but the chat agent should
still validate LLM-written Cypher itself (defence in depth). `studio_area_snapshot` already has
~8.9M rows: the forecast agent must query it with the `DISTINCT ON` freshest-row pattern
(see C12), and probably needs an index.

### Phase 1a: Neo4j crime graph LOADED and verified (2026-12-08)

User decisions: **source = Postgres `crime_incidents`** (not Silver); graph design approved
as proposed; block/location description are Crime properties, not nodes.

**Loader:** `airflow/chicago_crime_scripts/gold/neo4j_crime_graph.py` (plain Python: psycopg2
+ neo4j driver, runs in the Airflow image; full model in its docstring). Subcommands
`schema | reference | backfill | incremental --since --until | prune | adjacency | verify`.
Key choices:
- **Crime key = `INCIDENT_ID`.** It is unique in 2021+ data; `CASE_NUMBER` has 182 collisions,
  so the old Spark loader (`build_gold_neo4j_nodes_edges.py`, left unused) would have merged
  distinct incidents.
- Area ids normalised to int (`016`/`16` → 16). Ids missing from the lookup tables (district
  31/61, community area 0, ward 0) get no area link; type/date links stay.
- `Beat-[:PART_OF]->District` uses `beat // 100` (only 129 of 1.41M rows disagree); each
  crime's own `IN_DISTRICT` uses its recorded district.
- Upserts MERGE on id and delete/recreate the classification links: fully idempotent.
- Window = Jan 1 of (Chicago year − 5) onward → 2021-01-01 today; `prune` is a no-op until
  2027-01-01.
- ADJACENT_TO from MinIO boundary GeoJSON (`area_num_1` / `ward` / `dist_num`), projected to
  metres; neighbours = borders shared for ≥30 m within 15 m tolerance (no corner-only
  touches). Edges carry `shared_border_m`.

**Loaded:** 1,409,629 Crime (2021-01-01 … 2026-11-27), 2,156 Date, 276 Beat, 77 CommunityArea,
50 Ward, 31 CrimeType, 23 District, 7 CrimeCategory; 8,458,000 relationships; ADJACENT_TO
190 / 122 / 47 pairs (community area / ward / district, none isolated). Lincoln Park's
neighbours = North Center, Lake View, Near North Side, West Town, Logan Square (correct).
930 MB on disk. Load speed ~2,500–3,000 crimes/s (2021 in 82 s; 2022→today in 6.5 min).
**`verify` = ALL OK**: counts by year, crime type, community area, district and arrest match
Postgres exactly (15 s). Sample "thefts in Lincoln Park 2023" = 1,656 in both, 0.28 s.

**Nightly DAG:** `airflow/chicago_crime_neo4j_dag.py`, 02:30 UTC: `wait_for_bronze` (sensor
on `load_to_postgres` at 01:30; a skipped bronze load counts as done) → `upsert_new_crimes`
(PROCESS_DATE in [D−17, D−10]: bronze run D loads PROCESS_DATE = D−10, and PROCESS_DATE is
the incident date; the 7-day lookback heals missed runs) → `prune_old_crimes` →
`refresh_adjacency` → `verify_against_postgres` (fails the run on any mismatch). Credentials
via Airflow Variables from Vault: PG_USER, PG_PASSWORD, MINIO_*, and **NEO4J_PASSWORD, which
does not exist yet** (user adds it). The DAG is registered with no import errors and is
**paused** until then.

Ops notes: the one-off runs used scratchpad helpers that pipe credentials into
`docker exec -i airflow_scheduler` (read-only `ai_agent` for Postgres), never via argv. Running
the module under the `airflow` CLI context swallows its INFO logs (Airflow configures logging
first); query Neo4j to confirm results.

Next: **Phase 1b**, the knowledge corpus + Neo4j vector index (Mistral embeddings): glossary,
area profiles, verified example question→Cypher pairs.

### Phase 1b: knowledge corpus (2026-12-08). Built and verified; embedding BLOCKED on Mistral billing

- `chicago_crime_neo4j_dag` **unpaused**. `NEO4J_PASSWORD` is now an Airflow Variable (user
  copied it from `secret/data/neo4j/admin`); verified Airflow authenticates to Neo4j with it.
- **New project `rag/`** (uv, Python 3.12, src layout, package `chicago_crime_rag`); this is
  where the Phase 2 chat service will live. For now it holds `knowledge/`:
  - `examples.yaml`: 32 question→Cypher pairs covering counts, top-N, monthly/daily trends,
    year-over-year, neighbours (ADJACENT_TO), arrest rates, hour/day-of-week, location types,
    wards by number, beats-in-district, "last N days" relative to the latest data date, YTD vs
    same period last year, district↔community-area overlap. **All 32 run in READ mode**
    (most < 0.6 s, slowest 2.2 s); 3 cross-checked against Postgres and they match exactly
    (Austin 49 homicides 2024; narcotics 2024 5,990 / 5,771 arrests; Ward 28 domestic
    batteries 2023 = 1,181).
  - `glossary.yaml`: 20 entries (data source, reported ≠ actual, 10-day lag, graph window vs
    SQL, project category taxonomy incl. its quirks (Other Offense = Property, Liquor Law
    Violation = Drug), arrest/domestic flags, homicides counted per victim, 00:00 and
    1st-of-month artifacts, the partial-load days, incident id vs case number, geographies,
    neighbour definition, counts-not-rates, forecasts). `{latest_date}` etc. are filled from the
    graph at build time.
  - `aliases.yaml`: 56 neighbourhood/landmark names → community area(s). **Drafted from general
    knowledge: the user should review it.** The build fails on any area name that doesn't exist.
  - `build.py`: `--verify-examples`, `--dry-run`, full build. Labels `ExampleQuery` (embeds the
    question only), `GlossaryEntry`, `AreaProfile` (150: 77 + 50 + 23, generated from the graph:
    aliases, neighbours, overlapping other-area types (≥10% of crimes), latest full year's
    total + rank + arrest rate + top 3 types, "built from data through" stamp),
    `(:AreaProfile)-[:DESCRIBES]->(area)`. One cosine vector index per label (1024 dims,
    `mistral-embed`); stored `text_hash` means only changed docs get re-embedded. The dry run
    produced 202 documents.
- **BLOCKER:** Mistral `/v1/embeddings` → HTTP 402 `billing_no_api_budget_configured` ("You
  need a subscription to access this API"). `/v1/models` works, which is why the key looked
  valid before. The user must activate a plan for the workspace in the Mistral console; then
  run the full build.
- Host runner: scratchpad `run_knowledge.py` sets credentials in-process from the rendered
  Vault files (bolt://localhost:9537), run via `uv run python run_knowledge.py [--dry-run]`.

### Embeddings: switching to a LOCAL model (decided 2026-12-08)

User decisions: run embeddings **locally in a separate embedding container**, capped at about 1
CPU core; **English only** (no multilingual model); **keep the Mistral secret** in Vault (and
its template lines). Gemini was considered (`gemini-embedding-2`: GA Apr 2026, 128–3072 dims
via MRL, no task_type, multiple inputs → ONE combined embedding) and dropped in favour of local.
Local also avoids sending visitors' questions to an outside embedding API.

**Benchmark** (scratchpad `embed_bench/`: fastembed ONNX, `threads=1`, 202 corpus docs, 32
hand-written visitor-style questions with expected docs, per-label cosine retrieval):

| model | dims | hit@1 | hit@3 | MRR | query median | corpus (202 docs) | peak RSS |
|---|---|---|---|---|---|---|---|
| BAAI/bge-small-en-v1.5 | 384 | 20/32 | 27/32 | 0.746 | 17 ms | 22 s | 392 MB |
| **BAAI/bge-base-en-v1.5** | 768 | **22/32** | **29/32** | **0.806** | 59 ms | 74 s | 968 MB |
| nomic-ai/nomic-embed-text-v1.5 | 768 | 19/32 | 25/32 | 0.707 | 74 ms | 96 s | 1,437 MB |

Caveat: fastembed's bge models are Qdrant's *quantized* ONNX exports; a server running full
weights may score slightly differently, so re-run the same test set against the deployed
container. Main failure pattern for every model: **neighbourhood names → area profile**
("Streeterville", "Gold Coast", "University of Chicago") often rank a ward or another area
first, because ward names are neighbourhood lists. Proposed fix: resolve place names with a
deterministic lookup (area names + ward names + aliases.yaml, fuzzy match) and use vectors for
glossary/examples. Example retrieval should pass the top 3 (hit@3 = 29/32 for bge-base).
Awaiting user's choice of model and server.

### Phase 1 COMPLETE (2026-12-08): local embeddings deployed, corpus embedded, retrieval verified

User approved: **BAAI/bge-base-en-v1.5**, served by **Hugging Face TEI (CPU)** in its own
container; place names resolved by **lookup first**, vectors for meaning; retrieval test kept
in the repo.

- **`docker/embeddings-docker.yaml`** (compose project `embeddings`, container `embeddings`):
  `ghcr.io/huggingface/text-embeddings-inference:cpu-1.10.1` (digest-pinned), model revision
  pinned `a5beb1e3…`, `cpus: 1.0`, `mem_limit: 2g` (uses ~500 MB), `RAYON/MKL/OMP_NUM_THREADS=1`
  (image default RAYON 8 would thrash one core), `restart: unless-stopped`, healthcheck,
  127.0.0.1:9538 + `http://embeddings:80` on data-infra-network. ~90 ms per query over HTTP.
  Startup log noise, harmless: ONNX download fails (CDN), so it falls back to the candle
  backend (fp32, CLS pooling, correct for bge); GeLU-tanh approximation warning (consistent
  for docs and queries); max_batch_requests forced to 4.
- **`knowledge/build.py`** now embeds via TEI (Mistral code removed; the Mistral *secret* stays
  in Vault per user). It refuses to run if `/info` reports a model or revision other than the
  pinned one. Text hash = model@revision + text, so a rebuild re-embeds only changed docs
  (second run: "0 of 202"). `QUERY_PREFIX` (bge retrieval instruction) is for questions only.
  It also sets `CommunityArea.aliases` and creates FULLTEXT index **`area_name_lookup`** on
  CommunityArea|Ward|District [name, aliases].
- **`knowledge/lookup.py` `resolve_place()`**: "Ward N" / "District N" by regex, otherwise
  Lucene (boosted exact phrase OR each word with ~1 fuzziness for words of 3+ letters). It takes
  the best hit per kind and makes the primary CommunityArea > District > Ward (unless the CA
  hit is < 30% of the top score). The candidates list keeps the ward too, since ward names
  legitimately contain neighbourhoods.
- **`knowledge/eval_retrieval.py` + `retrieval_testset.json`** (35 cases): production path
  (TEI → Neo4j vector index / full-text lookup). **Vector hit@1 21/32, hit@3 29/32, MRR 0.777;
  lookup 14/14** (incl. typos "wicker prk" → West Town, "Englewod" → Englewood). Exits
  non-zero if hit@3 < 0.85. Re-run after any model/corpus/alias/lookup change.
- Neo4j now also holds 32 ExampleQuery, 20 GlossaryEntry, 150 AreaProfile (+DESCRIBES) and
  indexes `example_query_embedding`, `glossary_entry_embedding`, `area_profile_embedding`
  (768-d cosine), `area_name_lookup`, all ONLINE.
- **Open:** corpus refresh cadence. Glossary text embeds `{latest_date}`, so a daily rebuild
  re-embeds ~2 docs; profiles change once a year. Not scheduled yet; candidate for Phase 4
  (needs the build to run where it reaches both TEI and Neo4j, e.g. the chat image).
- `chicago_crime_neo4j_dag`'s first scheduled run is 2026-12-09 02:30 UTC (start_date
  2026-12-08 means the first interval closes then). Not yet observed.

## Session 21b (2026-12-08): Phase 2 design APPROVED; build started

`rag/DESIGN.md` approved with all defaults:
1. Move Groq to the Developer plan before a public announcement; build and test on the free tier
   (published free limits for gpt-oss-120b: 30 RPM / 1K RPD / 8K TPM / 200K TPD, shared with
   text2sql).
2. The chart decision lives in the answer call (no separate chart LLM call); Vega-Lite is
   assembled in code.
3. Anonymous visitor id in localStorage for Langfuse `user_id` (mirrors sql_chatbot).
4. 2 follow-up suggestions per answer.
5. sql_chatbot's SQL prompt copied **verbatim**, despite its int-vs-text id inaccuracies.
6. If Neo4j/MCP is down, data questions fall back to SQL.
7. The chat service goes in `backend/docker-compose.yml`.
8. Raise MCP `NEO4J_RESPONSE_TOKEN_LIMIT` from 3000 to ~40000.
Max 3 LLM calls per question (plan → query → answer); everything else is code.

### Phase 2 build: service running (2026-12-08)

**Code (`rag/src/chicago_crime_rag/`):** `config.py` (pydantic-settings), `tools/neo4j_mcp.py`
(ALL Neo4j access via the MCP read tool; the service holds no Neo4j credentials),
`tools/guards.py` (Cypher: write/admin keywords, CALL only `db.index.{vector,fulltext}.queryNodes`
or `{}` subqueries, single statement, RETURN required, LIMIT 1000 appended; SQL: sql_chatbot's
DML regex + sqlglot single read-only SELECT), `tools/postgres.py` (ai_agent pools for
chicago_crime_new / chicago_crime_analytics, sql_chatbot-style `fetch_schema` + `EXPLAIN`
validation, `fetchmany` cap), `tools/forecast.py` (fixed queries; predictions mapping
community_area→'district', district→'police_district'; studio freshest row via DISTINCT ON;
studio crime types UPPERCASE, categories → `*_count` rollups), `tools/retrieval.py` (TEI + vector
search via MCP; checks the pinned model at startup), `charts.py` (Vega-Lite from the LLM's
encoding + real rows; invalid → no chart), `llm.py` (ChatGroq, `max_retries=0`, one wait on 429
if retry-after ≤ 20 s, else `RateLimited`), `prompts/` (`sql_system_prompt.txt` = sql_chatbot
SYSTEM_PROMPT **verbatim**, extracted programmatically from commit bb1c024, 2,348 chars),
`agent.py` (LangGraph: plan → route → graph_analyst|sql_analyst|forecast_analyst|knowledge →
answer; plan uses `with_structured_output(json_schema, strict)`; answer streams tokens and ends
with `<<<META>>>{json}` holding the chart encoding + 2 suggestions, held back from the
stream), `api.py` (FastAPI under `/rag-api`: SSE `/chat`, `/feedback`, `/health`; each turn runs
in a background task inside one Langfuse trace; trace tags `outcome:*`, `route:*`; threads
table + sweeper deletes checkpoints idle > 24 h). `knowledge/lookup.py` refactored: pure
helpers + sync `resolve_place` (scripts) + async `aresolve_place(run, …)` (service).
Library versions: langgraph 1.2.25, langgraph-checkpoint-postgres 3.2.1, langchain-groq 1.2.1,
mcp 2.3.0 (`streamable_http_client` yields `(read, write)`), langfuse 5.3.0
(`propagate_attributes`, `create_score(score_id=…)`), fastapi 0.165.2, sqlglot 30.39.

**Deploy:** `rag/Dockerfile` (python:3.12-slim + uv 0.12.17, `uv sync --frozen`, non-root uid
10001), service `rag` in `backend/docker-compose.yml` (image `chicago-crime-rag:latest`,
container `chicago_crime_rag`, env_file `../../docker/vault/rendered/rag.env`, networks
data-infra + observability, healthcheck on /rag-api/health, no host port). Started with
`docker compose up -d --no-deps rag` (other services untouched). MCP
`NEO4J_RESPONSE_TOKEN_LIMIT` 3000 → 40000 (smoke test re-run: all pass).
`frontend/nginx.conf`: live `location /rag-api/` (SSE: buffering/cache/gzip off, 300 s read)
using `resolver 127.0.0.11` + a variable upstream, so nginx still STARTS if the chat container
is down (a literal upstream host would take the whole dashboard down). `nginx -t` OK; **not
yet deployed** (needs a frontend image rebuild).

**Verified:** 25 offline unit tests (`rag/tests/test_offline.py`) pass. Health: postgres,
memory, graph, embeddings all OK. First end-to-end question "How many thefts were there in
Wicker Park in 2024?" → West Town, correct Cypher on attempt 1, **2,661 (matches Postgres)**,
3.6 s total, first token 3.5 s. Langfuse (server **4.91**: the v1 `/api/public/traces` API is
gone, use `/api/public/v2/observations?traceId=…&fields=core,basic,usage,model,metadata`):
the trace has root `chat` (agent) → LangGraph nodes → 3 ChatGroq generations;
session/user/env/metadata (route, outcome, attempts) set; **3,594 tokens for the whole
question** (~2 questions/min on the free tier). Cost is empty: Langfuse has no price for
`openai/gpt-oss-120b` (a custom model definition in the UI would fix that).

### Phase 2 COMPLETE (2026-12-08): end-to-end verified, API live at /rag-api/

**E2E results** (every number cross-checked against Postgres / the graph): graph route (thefts in
Wicker Park 2024 → West Town 2,661; monthly homicides 2023, all 12 months exact; top-5 robbery
areas 2025 exact; district burglaries 2025 → Near West 881), SQL route for pre-window (burglaries
2015 = 13,184 exact), forecast route (Lincoln Park next week, values = `predictions`), definition
route (domestic flag, from the glossary), off-topic (weather → polite scope reply), charts
(line for trends, bar for rankings; built from the real rows), 2 suggestions per answer.
Typical: 3 LLM calls, ~3,600 tokens, first token ~2.5–3.5 s, total ~3–4 s.

**Bugs found by E2E and fixed:**
1. Follow-up "now only for Austin" was classified **off_topic** (the planner read Austin as
   Austin, TX), although memory worked (it rewrote it as "...for Austin"). Fix: the planner
   prompt says every place is in Chicago unless stated otherwise and places are extracted for
   every intent; plus a code safety net in `route_node`: off_topic + a place that resolves to
   a Chicago area → data. "Austin, Texas" doesn't resolve, so it stays off-topic.
2. **The LLM did arithmetic and got it wrong:** it summed the 2023 monthly homicides to "735";
   the truth is **638**. Fix: `agent.summarize()` computes exact total/average/max/min (+ where)
   over ALL rows (not just the 30 shown) and lists zero months/hours (missing rows in count
   series); the answer prompt forbids any arithmetic. Re-test: "638", correct extremes. Unit
   test added.
3. Answers repeated the whole result table in Markdown → the prompt now says summarise (the UI
   shows table/chart/query), ≤ ~5 numbers, no trailing "---" (also stripped in code).
4. Forecast values unrounded → `round(...,1)` in SQL.

**SQL fallback verified** with a throwaway container whose MCP URL was unreachable: health
`degraded` (graph false), the question was answered via SQL, 2,044 thefts in Lincoln Park 2024
(graph gives the same 2,044); container removed.

**Deployed:** frontend image rebuilt with the `/rag-api/` nginx route; `up -d --no-deps
frontend`. Dashboard `/`, `/analytics`, `/api/*` and `/rag-api/health` all 200 locally and
publicly. **SSE through Cloudflare verified** on the public URL (`cf-cache: DYNAMIC`; status
events arrive progressively at 0.3 / 1.3 / 3.0 s, so nothing buffers).
⚠️ The chat API is now **publicly reachable with no rate limit** (user decision), even before the
`/chat` page exists; anyone can spend the shared Groq quota.

Tests: `rag/tests/test_offline.py` 26 passing; ruff clean. Dev client: `rag/scripts/ask.py`.
Dev traffic used thread ids `devtest-*` (expire after 24 h) and Langfuse sessions `devtest-*`.
Nothing committed (branch `feat/rag-chatbot`).

**Next: Phase 3**, the `/chat` page (SSE client, streamed answer, chart card + side panel via
vega-embed, table/query views, suggestions, 👍/👎 → /rag-api/feedback, New chat, per-tab
thread id in sessionStorage + anonymous user id in localStorage, privacy note).

### Commit 189979d (2026-12-08): Phases 1-2 committed on `feat/rag-chatbot` (not pushed)

Excluded the user's own untracked `backend/test.py`. Staged-diff secret scan was clean.
⚠️ **Pre-existing exposure, not fixed:** the committed CLAUDE.md has contained the real Postgres
admin password in plain text (11 occurrences) since commit `21fd73c` (2026-11-20); remote =
github.com/Vigneshwarr3/chicago_crime_project, visibility not checked (no `gh`). If pushed and
public: rotate the password and scrub history. User to decide.
Docker/Vault/Airflow changes (neo4j + embeddings stacks, MCP patch image, templates, Neo4j DAG
and loader) live OUTSIDE this repo (`/home/vicky/vscode_storage/{docker,airflow}`), unversioned.

## Phase 3 COMPLETE (2026-12-08): /chat page live

**Frontend** (`frontend/src`): `chat/types.ts`, `chat/storage.ts` (thread id + transcript in
sessionStorage (survive reload, gone when the tab closes; stored rows capped at 200); anonymous
user id in localStorage), `chat/stream.ts` (fetch + ReadableStream SSE parser, since EventSource
can't POST; `sendFeedback`), `components/chat/VegaChart.tsx` (lazy `import('vega-embed')`, dark
theme from the CSS tokens, svg renderer, title dropped because the card/panel header shows it),
`ResultViews.tsx` (table + query), `ChartPanel.tsx` (side panel with Chart/Table/Query tabs,
download menu, Esc closes; full-screen sheet ≤960px), `AssistantMessage.tsx` (react-markdown,
which never renders raw HTML; step indicator; chart card + Expand; "Data & query" disclosure;
source + data-through footnote; SVG thumbs 👍/👎 → /rag-api/feedback; suggestion chips on the
last answer), `pages/ChatPage.tsx` (empty-state hero + 6 example questions, Enter to send /
Shift+Enter newline, 1000-char cap, Stop (AbortController), "+ New chat" → new thread id, AI +
anonymous-logging privacy note). `App.tsx`: nav "Ask" → `/chat`, page **lazy-loaded**. Deps:
vega 6.4.0, vega-lite 6.5.0, vega-embed 7.4.1, react-markdown 10.1.0 (no new audit findings).
Chunks: ChatPage 42 KB gz, vega-embed 282 KB gz, loaded only on /chat. Dashboard pages unchanged.
Pre-existing audit finding NOT fixed: react-router 6.x high (CVE-2025-68470 bypass, open redirect
via backslash in <Link>/useNavigate); the fix is a breaking v7 upgrade; the app doesn't navigate to
user-controlled URLs.

**Backend tweaks from UI testing:** `summarize()` averages now include zero-count periods (11
monthly rows = 12 months, one zero; min = 0 at the missing month). Chart month axis shows
Jan..Dec horizontally (labelAngle 0 + labelExpr, only for ordinal 1-12; guarded). The answer
prompt forbids enumerating every value. 28 unit tests pass.

**Fixed regressions:** the third nav link made the header overlap the wordmark at 390px →
≤560px: wordmark 20px, star 16.25px (keeps the 0.8125 cap-height lockup), nav gap 12px/13px
font. Emoji thumbs showed as boxes without an emoji font → inline SVG.

**Verified in headless Chrome** (puppeteer-core + /usr/bin/google-chrome 135, scratchpad
`ui/chat_ui_test.mjs`): empty state + 6 chips; example → step indicator → answer in 4.3 s
("638 homicides", exact) + line chart + suggestions; panel tabs (12-row table, Cypher), Esc
closes; 👍 → feedback 200; typed follow-up "now only for Austin" → 48, "low of 0 (September)",
chart; reload keeps 4 messages + 2 charts; 390px: no horizontal overflow, panel 390×844
full-screen; `/` and `/analytics` render; **zero console errors**. Deployed: frontend + rag
images rebuilt, `up -d --no-deps rag frontend`. Public `/chat` 200.
