"""Analytics page queries, all served from the `temporal_crime_stats`
materialized view rather than `crime_incidents` directly.

The view is an aggregate cube (year x crime_type x day_of_week x hour x
arrest -> count), ~43k rows against the source table's 1.58M. That matters
because `crime_incidents` has no indexes: aggregating it live costs ~500-800ms
per query even filtered to one year and one crime type, since without an index
Postgres scans every row no matter how selective the filter. This page changes
those filters interactively, so it would pay that cost on every interaction.
Against the view the same queries run in single-digit ms.
"""

from sqlalchemy import Integer, case, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from chicago_crime_backend.models.existing import temporal_crime_stats as tcs
from chicago_crime_backend.schemas.analytics import (
    AnalyticsResponse,
    ArrestByCrimeType,
    CrimeTypeArrestRate,
    HeatmapCell,
    KpiSummary,
    PatternInsights,
)

# Crime types with fewer incidents than this are excluded from the
# highest/lowest arrest-rate ranking. Without a floor, a type with 2 incidents
# and 2 arrests reports a 100% arrest rate and takes the headline away from a
# meaningful one.
MIN_VOLUME_FOR_RATE_RANKING = 30

# How many crime types the arrest chart shows, largest by total volume. The
# full list is ~33; beyond ~15 the bars get too thin to read.
TOP_CRIME_TYPES = 15


async def get_analytics(
    session: AsyncSession,
    start_year: int,
    end_year: int,
    crime_type: str | None,
) -> AnalyticsResponse:
    in_range = tcs.c.year.between(start_year, end_year)

    # --- Filter options -----------------------------------------------------
    # Scoped by year but NOT by crime_type: the dropdown must keep offering
    # every type, otherwise selecting one would prune the list to just itself.
    crime_types = list(
        (
            await session.execute(
                select(tcs.c.crime_type).where(in_range).distinct().order_by(tcs.c.crime_type)
            )
        ).scalars()
    )

    # --- Heatmap + pattern insights ----------------------------------------
    # These two DO respect the crime-type filter.
    heatmap_where = [in_range]
    if crime_type:
        heatmap_where.append(tcs.c.crime_type == crime_type)

    heatmap_rows = (
        await session.execute(
            select(
                tcs.c.day_of_week,
                tcs.c.hour,
                func.sum(tcs.c.incident_count).label("count"),
            )
            .where(*heatmap_where)
            .group_by(tcs.c.day_of_week, tcs.c.hour)
        )
    ).all()

    heatmap = [
        HeatmapCell(day_of_week=row.day_of_week, hour=row.hour, count=row.count)
        for row in heatmap_rows
    ]
    pattern_insights = _build_pattern_insights(heatmap)

    # --- KPIs + arrest-by-crime-type ---------------------------------------
    # Deliberately NOT filtered by crime_type. Both are cross-type
    # comparisons ("which type has the highest arrest rate", "arrests per
    # type"); narrowing them to a single type would compare it against itself
    # and leave the chart with one bar. The UI says so, so the numbers not
    # reacting to that filter doesn't read as a bug.
    arrest_rows = (
        await session.execute(
            select(
                tcs.c.crime_type,
                func.sum(case((tcs.c.arrest.is_(True), tcs.c.incident_count), else_=0))
                .cast(Integer)
                .label("arrests"),
                func.sum(tcs.c.incident_count).cast(Integer).label("total"),
            )
            .where(in_range)
            .group_by(tcs.c.crime_type)
        )
    ).all()

    return AnalyticsResponse(
        start_year=start_year,
        end_year=end_year,
        crime_type=crime_type,
        crime_types=crime_types,
        heatmap=heatmap,
        pattern_insights=pattern_insights,
        kpis=_build_kpis(arrest_rows),
        arrest_by_crime_type=_build_arrest_chart(arrest_rows),
    )


def _build_pattern_insights(heatmap: list[HeatmapCell]) -> PatternInsights:
    """Peak hour / day / single slot, from the (at most 168) heatmap cells.

    Done in Python rather than as three more SQL round trips: the rows are
    already in hand and there are never more than 7 x 24 of them.
    """
    if not heatmap:
        return PatternInsights(
            total_incidents=0,
            peak_hour=0,
            peak_hour_count=0,
            peak_day=0,
            peak_day_count=0,
            peak_slot_day=0,
            peak_slot_hour=0,
            peak_slot_count=0,
        )

    by_hour: dict[int, int] = {}
    by_day: dict[int, int] = {}
    for cell in heatmap:
        by_hour[cell.hour] = by_hour.get(cell.hour, 0) + cell.count
        by_day[cell.day_of_week] = by_day.get(cell.day_of_week, 0) + cell.count

    peak_hour, peak_hour_count = max(by_hour.items(), key=lambda kv: kv[1])
    peak_day, peak_day_count = max(by_day.items(), key=lambda kv: kv[1])
    peak_slot = max(heatmap, key=lambda c: c.count)

    return PatternInsights(
        total_incidents=sum(cell.count for cell in heatmap),
        peak_hour=peak_hour,
        peak_hour_count=peak_hour_count,
        peak_day=peak_day,
        peak_day_count=peak_day_count,
        peak_slot_day=peak_slot.day_of_week,
        peak_slot_hour=peak_slot.hour,
        peak_slot_count=peak_slot.count,
    )


def _build_kpis(arrest_rows) -> KpiSummary:
    total_incidents = sum(row.total for row in arrest_rows)
    total_arrests = sum(row.arrests for row in arrest_rows)

    ranked = [
        CrimeTypeArrestRate(
            crime_type=row.crime_type,
            arrest_rate=round(100 * row.arrests / row.total, 2),
            arrests=row.arrests,
            total=row.total,
        )
        for row in arrest_rows
        if row.total >= MIN_VOLUME_FOR_RATE_RANKING
    ]

    return KpiSummary(
        overall_arrest_rate=(
            round(100 * total_arrests / total_incidents, 2) if total_incidents else 0.0
        ),
        total_arrests=total_arrests,
        no_arrest_count=total_incidents - total_arrests,
        highest_arrest_type=max(ranked, key=lambda r: r.arrest_rate) if ranked else None,
        lowest_arrest_type=min(ranked, key=lambda r: r.arrest_rate) if ranked else None,
    )


def _build_arrest_chart(arrest_rows) -> list[ArrestByCrimeType]:
    top = sorted(arrest_rows, key=lambda row: row.total, reverse=True)[:TOP_CRIME_TYPES]
    return [
        ArrestByCrimeType(
            crime_type=row.crime_type,
            arrests=row.arrests,
            no_arrests=row.total - row.arrests,
        )
        for row in top
    ]
