-- Aggregate cube behind the dashboard's Analytics page.
--
-- Run once by hand against the chicago_crime_new database:
--   sudo docker exec -i postgres_db psql -U admin -d chicago_crime_new \
--     -f - < backend/src/chicago_crime_backend/sql/temporal_crime_stats.sql
--
-- Deliberately NOT an Alembic migration: it's derived from crime_incidents,
-- which is owned by the Airflow ETL and kept out of Alembic's autogenerate
-- scope entirely (see models/existing.py's module docstring). Alembic manages
-- the app's own tables; this view sits on the ETL side of that line.
--
-- Why it exists: crime_incidents (1.58M rows) has no indexes, so the
-- Analytics page's aggregations cost ~500-800ms each against it -- and
-- filtering to a single year + crime type does NOT help, because without an
-- index Postgres scans every row regardless of how selective the filter is.
-- This cube is ~43k rows and answers the same questions in single-digit ms.
--
-- Refreshed nightly by chicago_crime_bronze_etl_dag's
-- refresh_temporal_crime_stats task, right after the day's rows land.

CREATE MATERIALIZED VIEW IF NOT EXISTS temporal_crime_stats AS
SELECT
    "YEAR"::int                             AS year,
    "CRIME_TYPE_CLEAN"                      AS crime_type,
    EXTRACT(DOW  FROM "INCIDENT_DATE")::int AS day_of_week,  -- 0=Sunday .. 6=Saturday
    EXTRACT(HOUR FROM "INCIDENT_DATE")::int AS hour,         -- 0-23
    "ARREST"                                AS arrest,
    COUNT(*)::int                           AS incident_count
FROM crime_incidents
WHERE "CRIME_TYPE_CLEAN" IS NOT NULL
  AND "INCIDENT_DATE" IS NOT NULL
GROUP BY 1, 2, 3, 4, 5;

-- Required for REFRESH MATERIALIZED VIEW CONCURRENTLY, which is what keeps the
-- view readable by the live API while the nightly refresh rebuilds it. Must
-- cover every row uniquely, hence the full grain.
CREATE UNIQUE INDEX IF NOT EXISTS temporal_crime_stats_grain_uidx
    ON temporal_crime_stats (year, crime_type, day_of_week, hour, arrest);
