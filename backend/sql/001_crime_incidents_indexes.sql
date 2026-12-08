-- Indexes on chicago_crime_new.crime_incidents (8.7M rows, 4.2 GB, previously no indexes at all).
--
-- Why: every query against this table was a full sequential scan of all 8.7M rows
-- (1.3-2.7 s each, regardless of how few rows matched). That hurt the dashboard
-- (/api/stats/summary, /api/trend) and would hurt the RAG chatbot's text-to-SQL path,
-- which answers questions about years outside the Neo4j graph's 5-year window.
--
-- Chosen for the filters that actually occur:
--   INCIDENT_DATE                  date ranges, max(date): trend endpoint, stats, agent
--   YEAR, CRIME_TYPE               the sql agent's prompt steers to "YEAR" = n and "CRIME_TYPE" = '...'
--   CRIME_TYPE_CLEAN               /api/stats/summary top-offense GROUP BY (index-only scan)
--   COMMUNITY_AREA/DISTRICT/WARD   "crime in <area>" questions, plus a date range
--   PROCESS_DATE::date             the bronze DAG's nightly delete-before-insert
--
-- Write cost: the nightly bronze load appends ~1k rows/day (to_sql append), so the
-- extra index maintenance is negligible.
--
-- CONCURRENTLY: builds without blocking writes. It cannot run inside a transaction
-- block, so run each statement on its own (psql -f is fine; do NOT wrap in BEGIN).
-- IF NOT EXISTS makes the file safe to re-run. If a concurrent build is interrupted it
-- leaves an INVALID index: drop it and re-run.

CREATE INDEX CONCURRENTLY IF NOT EXISTS idx_ci_incident_date
    ON crime_incidents ("INCIDENT_DATE");

CREATE INDEX CONCURRENTLY IF NOT EXISTS idx_ci_year_crime_type
    ON crime_incidents ("YEAR", "CRIME_TYPE");

CREATE INDEX CONCURRENTLY IF NOT EXISTS idx_ci_crime_type_clean
    ON crime_incidents ("CRIME_TYPE_CLEAN");

CREATE INDEX CONCURRENTLY IF NOT EXISTS idx_ci_community_area_date
    ON crime_incidents ("COMMUNITY_AREA", "INCIDENT_DATE");

CREATE INDEX CONCURRENTLY IF NOT EXISTS idx_ci_district_date
    ON crime_incidents ("DISTRICT", "INCIDENT_DATE");

CREATE INDEX CONCURRENTLY IF NOT EXISTS idx_ci_ward_date
    ON crime_incidents ("WARD", "INCIDENT_DATE");

-- Expression index for the bronze DAG's idempotent pre-insert delete, which filters on
-- "PROCESS_DATE"::date (chicago_crime_bronze_etl_dag.py, load_to_postgres). A plain index
-- on "PROCESS_DATE" would NOT be used, because the cast changes the expression. Without
-- this index that nightly DELETE scans the whole table.
CREATE INDEX CONCURRENTLY IF NOT EXISTS idx_ci_process_date_day
    ON crime_incidents (("PROCESS_DATE"::date));

-- Refresh planner statistics and the visibility map (the latter enables index-only scans).
-- PARALLEL 0: postgres_db runs with Docker's default 64 MB /dev/shm. A parallel vacuum
-- over 7 indexes needs a bigger dynamic shared-memory segment and fails with
-- "could not resize shared memory segment ... No space left on device" (that is /dev/shm,
-- not the disk). Hit for real on 2026-12-08.
VACUUM (ANALYZE, PARALLEL 0) crime_incidents;
