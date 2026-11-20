from pydantic import BaseModel


class HeatmapCell(BaseModel):
    day_of_week: int  # 0=Sunday .. 6=Saturday (Postgres EXTRACT(DOW) numbering)
    hour: int  # 0-23
    count: int


class PatternInsights(BaseModel):
    """Headline numbers for the temporal heatmap, over the selected filters."""

    total_incidents: int
    peak_hour: int
    peak_hour_count: int
    peak_day: int
    peak_day_count: int
    peak_slot_day: int
    peak_slot_hour: int
    peak_slot_count: int


class CrimeTypeArrestRate(BaseModel):
    crime_type: str
    arrest_rate: float  # percent, 0-100
    arrests: int
    total: int


class KpiSummary(BaseModel):
    overall_arrest_rate: float  # percent, 0-100
    total_arrests: int
    no_arrest_count: int
    # None when no crime type in range clears MIN_VOLUME_FOR_RATE_RANKING.
    highest_arrest_type: CrimeTypeArrestRate | None
    lowest_arrest_type: CrimeTypeArrestRate | None


class ArrestByCrimeType(BaseModel):
    crime_type: str
    arrests: int
    no_arrests: int


class AnalyticsResponse(BaseModel):
    start_year: int
    end_year: int
    # The crime-type filter, which scopes `heatmap`/`pattern_insights` only —
    # `kpis` and `arrest_by_crime_type` are cross-type comparisons and always
    # cover every type in the year range. See analytics_service for why.
    crime_type: str | None
    crime_types: list[str]  # every type present in the range, for the filter dropdown
    heatmap: list[HeatmapCell]
    pattern_insights: PatternInsights
    kpis: KpiSummary
    arrest_by_crime_type: list[ArrestByCrimeType]  # top N by volume
