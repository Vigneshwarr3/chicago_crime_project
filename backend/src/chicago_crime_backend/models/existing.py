"""Read-only references to tables owned by the Airflow ETL pipeline
(crime_incidents, district_names, ward_names, community_area_names).

Deliberately built on a standalone MetaData(), NOT db.models.Base.metadata.
alembic/env.py sets target_metadata = Base.metadata for autogenerate — if
these tables shared that metadata, they'd only be partially mapped here
(just the columns this API needs), and `alembic revision --autogenerate`
would see "columns in the DB that aren't in the model" and could propose
dropping them. Keeping this on its own MetaData makes that impossible:
Alembic never sees these tables at all. The API only ever SELECTs from
them, never migrates them.
"""

from sqlalchemy import TIMESTAMP, BigInteger, Boolean, Column, Integer, MetaData, Table, Text

existing_metadata = MetaData()

crime_incidents = Table(
    "crime_incidents",
    existing_metadata,
    Column("INCIDENT_DATE", TIMESTAMP),
    Column("CRIME_TYPE_CLEAN", Text),
    Column("DISTRICT", Text),
    Column("WARD", Text),
    Column("COMMUNITY_AREA", Text),
    Column("ARREST", Boolean),
    Column("YEAR", BigInteger),
)

# Aggregate cube over crime_incidents (year x crime_type x day_of_week x hour
# x arrest -> count), ~43k rows vs. the source table's 1.58M. A Postgres
# MATERIALIZED VIEW, created by hand (see the CREATE statement in
# sql/temporal_crime_stats.sql) and refreshed nightly by
# chicago_crime_bronze_etl_dag's refresh_temporal_crime_stats task.
#
# It exists because crime_incidents has no indexes at all: aggregating it live
# costs ~500-800ms per query even when filtered down to one year and one crime
# type (there's no index to seek into, so Postgres scans all 1.58M rows
# regardless of how selective the WHERE clause is). The Analytics page changes
# those filters interactively, so every change would pay that cost. The same
# queries against this view run in single-digit ms.
#
# Mapped here rather than in db/models.py for the same reason as the tables
# above: Alembic must never see it (it's DDL we own manually, not migrations).
temporal_crime_stats = Table(
    "temporal_crime_stats",
    existing_metadata,
    Column("year", Integer),
    Column("crime_type", Text),
    Column("day_of_week", Integer),  # Postgres EXTRACT(DOW): 0=Sunday .. 6=Saturday
    Column("hour", Integer),  # 0-23
    Column("arrest", Boolean),
    Column("incident_count", Integer),
)

district_names = Table(
    "district_names",
    existing_metadata,
    Column("district_id", Text),
    Column("district_name", Text),
)

ward_names = Table(
    "ward_names",
    existing_metadata,
    Column("ward_id", Text),
    Column("ward_name", Text),
)

community_area_names = Table(
    "community_area_names",
    existing_metadata,
    Column("community_area_id", Text),
    Column("community_area_name", Text),
)
