"""Aggregates crime counts by geography and merges them onto boundary
GeoJSON, from one of two sources:

- Predictions (predictions table, written daily by predict_daily.py):
  used when the caller asks for a specific date and a prediction exists
  for it — every day from the last real crime data through
  forecast_days_ahead days past today.
- Historical (crime_incidents, all-time aggregate): the original behavior,
  and the fallback whenever no date is given or no prediction exists for
  the requested date (including any past date — there's no backfill of
  predictions for days that have already happened).

ID matching: crime_incidents.DISTRICT is zero-padded text ("007"), while
the boundary GeoJSON's dist_num is unpadded ("7"); WARD/COMMUNITY_AREA are
already unpadded on both sides. Casting everything to int on both sides
sidesteps the padding mismatch entirely rather than special-casing district.

Features are built from the boundary file, not from the count/prediction
query, so areas with no data in range still appear on the map at 0 instead
of being silently absent from the FeatureCollection.
"""

from dataclasses import dataclass
from datetime import date
from typing import Any

from sqlalchemy import Integer, Table, cast, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from chicago_crime_backend.db.models import Prediction
from chicago_crime_backend.models.existing import (
    community_area_names,
    crime_incidents,
    district_names,
    ward_names,
)
from chicago_crime_backend.schemas.geojson import Feature, FeatureCollection
from chicago_crime_backend.services import boundary_service


@dataclass(frozen=True)
class GranularityConfig:
    column: str  # crime_incidents column to group by
    boundary_id_field: str  # property key identifying each area in the boundary GeoJSON
    name_table: Table
    name_id_col: str
    name_col: str


GRANULARITY_CONFIG: dict[str, GranularityConfig] = {
    "district": GranularityConfig(
        "COMMUNITY_AREA",
        "area_num_1",
        community_area_names,
        "community_area_id",
        "community_area_name",
    ),
    "ward": GranularityConfig("WARD", "ward", ward_names, "ward_id", "ward_name"),
    "police_district": GranularityConfig(
        "DISTRICT", "dist_num", district_names, "district_id", "district_name"
    ),
}


async def _get_names_by_id(session: AsyncSession, config: GranularityConfig) -> dict[int, str]:
    names_rows = await session.execute(
        select(config.name_table.c[config.name_id_col], config.name_table.c[config.name_col])
    )
    names_by_id: dict[int, str] = {}
    for raw_id, name in names_rows:
        try:
            names_by_id[int(raw_id)] = name
        except (TypeError, ValueError):
            continue
    return names_by_id


def _build_feature_collection(
    granularity: str,
    counts_by_id: dict[int, float],
    names_by_id: dict[int, str],
    source: str,
) -> FeatureCollection:
    config = GRANULARITY_CONFIG[granularity]
    features: list[Feature] = []
    for boundary_feature in boundary_service.get_boundary_features(granularity):
        raw_id: Any = boundary_feature.get("properties", {}).get(config.boundary_id_field)
        try:
            geo_id = int(raw_id)
        except (TypeError, ValueError):
            continue
        features.append(
            Feature(
                geometry=boundary_feature["geometry"],
                properties={
                    "geography_id": str(geo_id),
                    "geography_type": granularity,
                    "name": names_by_id.get(geo_id),
                    "crime_count": counts_by_id.get(geo_id, 0),
                    "source": source,
                },
            )
        )
    return FeatureCollection(features=features)


async def get_crime_counts_geojson(session: AsyncSession, granularity: str) -> FeatureCollection:
    """All-time historical aggregate — the original behavior, and the
    fallback when no prediction is available for the requested date."""
    config = GRANULARITY_CONFIG[granularity]
    col = crime_incidents.c[config.column]
    id_expr = cast(col, Integer)

    counts_rows = await session.execute(
        select(id_expr.label("geo_id"), func.count().label("count"))
        .where(col.is_not(None))
        .group_by(id_expr)
    )
    counts_by_id: dict[int, float] = {row.geo_id: row.count for row in counts_rows}

    names_by_id = await _get_names_by_id(session, config)
    return _build_feature_collection(granularity, counts_by_id, names_by_id, source="historical")


async def get_predictions_geojson(
    session: AsyncSession, granularity: str, target_date: date
) -> FeatureCollection | None:
    """Returns None (not an empty FeatureCollection) when no prediction row
    exists for this date/granularity, so the caller can distinguish "no
    prediction yet, fall back" from "predicted zero everywhere"."""
    config = GRANULARITY_CONFIG[granularity]

    rows = await session.execute(
        select(Prediction.geography_id, Prediction.predicted_count).where(
            Prediction.geography_type == granularity, Prediction.date == target_date
        )
    )
    counts_by_id: dict[int, float] = {}
    for geo_id_str, predicted_count in rows:
        try:
            counts_by_id[int(geo_id_str)] = predicted_count
        except (TypeError, ValueError):
            continue

    if not counts_by_id:
        return None

    names_by_id = await _get_names_by_id(session, config)
    return _build_feature_collection(granularity, counts_by_id, names_by_id, source="prediction")


async def get_map_geojson(
    session: AsyncSession, granularity: str, target_date: date | None
) -> FeatureCollection:
    """Reads from the predictions table when a prediction exists for the
    requested date; falls back to all-time historical counts otherwise —
    no date given, a past date (predictions are never backfilled), or a
    future date predict_daily_dag hasn't reached yet."""
    if target_date is not None:
        predicted = await get_predictions_geojson(session, granularity, target_date)
        if predicted is not None:
            return predicted
    return await get_crime_counts_geojson(session, granularity)
