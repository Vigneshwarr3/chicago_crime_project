"""Fixed, parameterised forecast queries (no LLM-written SQL).

Two sources:
- `chicago_crime_new.predictions`: total daily crimes per area (LightGBM). NAMING TRAP:
  geography_type 'district' means COMMUNITY AREA; 'police_district' means police district.
  Rows on or before the latest data date are backtests (predicted vs actual is possible).
- `chicago_crime_analytics.studio_area_snapshot`: per crime type per area with a likely range
  (XGBoost). Batches overlap, so take the freshest row per (area, target_date, crime_type):
  DISTINCT ON ... ORDER BY process_date DESC (index idx_studio_area_snapshot_lookup).
"""

from __future__ import annotations

import datetime as dt

from chicago_crime_rag.config import settings
from chicago_crime_rag.tools.postgres import connection, fetch

# our area_type -> predictions.geography_type / studio_area_snapshot.area_type
PREDICTIONS_GEO = {"community_area": "district", "ward": "ward", "district": "police_district"}
STUDIO_AREA = {"community_area": "community_area", "ward": "ward", "district": "police_district"}
# graph crime categories -> studio rollup rows
STUDIO_ROLLUPS = {"Violent": "violent_count", "Property": "property_count",
                  "Drug": "drug_count", "Weapons": "weapon_count"}


def studio_crime_type(name: str) -> str:
    """Graph Title Case ('Motor Vehicle Theft') -> studio UPPER CASE ('MOTOR VEHICLE THEFT')."""
    return STUDIO_ROLLUPS.get(name, name.upper())


async def total_forecast(area: dict | None, start: dt.date, end: dt.date):
    """Daily predicted totals for one area, or citywide (sum of community areas)."""
    if area:
        sql = """
            SELECT p.date, round(p.predicted_count::numeric, 1) AS predicted_crimes
            FROM predictions p
            WHERE p.geography_type = %(geo)s AND p.geography_id = %(gid)s
              AND p.date BETWEEN %(start)s AND %(end)s
            ORDER BY p.date"""
        params = {"geo": PREDICTIONS_GEO[area["area_type"]], "gid": str(area["id"]),
                  "start": start, "end": end}
    else:
        sql = """
            SELECT p.date, round(sum(p.predicted_count)::numeric, 1) AS predicted_crimes
            FROM predictions p
            WHERE p.geography_type = 'district' AND p.date BETWEEN %(start)s AND %(end)s
            GROUP BY p.date ORDER BY p.date"""
        params = {"start": start, "end": end}
    async with connection() as conn:
        return await fetch(conn, sql, params)


async def crime_type_forecast(area: dict | None, crime_types: list[str],
                              start: dt.date, end: dt.date):
    """Per-crime-type forecasts with a likely range (freshest batch per target date)."""
    types = [studio_crime_type(t) for t in crime_types] or ["total_count"]
    area_type = STUDIO_AREA[area["area_type"]] if area else "community_area"
    area_filter = "AND s.area_id = %(aid)s" if area else ""
    inner = f"""
        SELECT DISTINCT ON (s.area_id, s.target_date, s.crime_type)
               s.area_id, s.area_name, s.target_date, s.crime_type,
               s.predicted_count, s.predicted_count_low, s.predicted_count_high
        FROM studio_area_snapshot s
        WHERE s.area_type = %(atype)s AND s.crime_type = ANY(%(types)s)
          AND s.target_date BETWEEN %(start)s AND %(end)s {area_filter}
        ORDER BY s.area_id, s.target_date, s.crime_type, s.process_date DESC"""
    if area:
        sql = f"""
            SELECT target_date AS date, crime_type, round(predicted_count::numeric, 1) AS predicted,
                   round(predicted_count_low::numeric, 1) AS low,
                   round(predicted_count_high::numeric, 1) AS high
            FROM ({inner}) f ORDER BY date, crime_type"""
    else:  # citywide: sum over community areas (ranges are not additive -> omitted)
        sql = f"""
            SELECT target_date AS date, crime_type, round(sum(predicted_count)::numeric, 1) AS predicted
            FROM ({inner}) f GROUP BY target_date, crime_type ORDER BY date, crime_type"""
    params = {"atype": area_type, "types": types, "start": start, "end": end,
              "aid": area["id"] if area else None}
    async with connection(settings().pg_analytics_db) as conn:
        return await fetch(conn, sql, params)


async def forecast_coverage():
    """Date range the forecasts currently cover (for clamping and telling the user)."""
    async with connection() as conn:
        _, rows, _ = await fetch(conn, "SELECT min(date) AS first, max(date) AS last "
                                       "FROM predictions WHERE geography_type = 'district'")
    r = rows[0]
    return dt.date.fromisoformat(r["first"]), dt.date.fromisoformat(r["last"])
