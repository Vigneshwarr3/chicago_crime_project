from datetime import date
from typing import Literal

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from chicago_crime_backend.db.async_session import get_async_db
from chicago_crime_backend.schemas.geojson import FeatureCollection
from chicago_crime_backend.services import map_service

router = APIRouter(prefix="/api/map", tags=["map"])

# district = community areas, police_district = the DISTRICT column/boundary
# file. See CLAUDE.md "Granularity mapping" decision.
Granularity = Literal["district", "ward", "police_district"]


@router.get("/{granularity}", response_model=FeatureCollection)
async def get_map(
    granularity: Granularity,
    date: date | None = Query(
        default=None,
        description=(
            "If given and a prediction exists for this date, returns predicted "
            "counts (properties.source='prediction'). Otherwise falls back to "
            "all-time historical counts (properties.source='historical')."
        ),
    ),
    session: AsyncSession = Depends(get_async_db),
) -> FeatureCollection:
    return await map_service.get_map_geojson(session, granularity, date)
