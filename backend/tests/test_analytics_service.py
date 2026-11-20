from chicago_crime_backend.models.existing import temporal_crime_stats
from chicago_crime_backend.services.analytics_service import (
    MIN_VOLUME_FOR_RATE_RANKING,
    get_analytics,
)

# day_of_week uses Postgres EXTRACT(DOW): 0=Sunday .. 6=Saturday.
CUBE_ROWS = [
    # Theft: busy Friday (5) evening, high volume, low arrest rate.
    {
        "year": 2023,
        "crime_type": "Theft",
        "day_of_week": 5,
        "hour": 20,
        "arrest": False,
        "incident_count": 100,
    },
    {
        "year": 2023,
        "crime_type": "Theft",
        "day_of_week": 5,
        "hour": 20,
        "arrest": True,
        "incident_count": 10,
    },
    {
        "year": 2023,
        "crime_type": "Theft",
        "day_of_week": 1,
        "hour": 9,
        "arrest": False,
        "incident_count": 40,
    },
    # Narcotics: lower volume, very high arrest rate.
    {
        "year": 2023,
        "crime_type": "Narcotics",
        "day_of_week": 1,
        "hour": 9,
        "arrest": True,
        "incident_count": 45,
    },
    {
        "year": 2023,
        "crime_type": "Narcotics",
        "day_of_week": 1,
        "hour": 9,
        "arrest": False,
        "incident_count": 5,
    },
    # A different year, to prove the year filter bites.
    {
        "year": 2024,
        "crime_type": "Theft",
        "day_of_week": 3,
        "hour": 2,
        "arrest": False,
        "incident_count": 999,
    },
    # Below the ranking floor: 100% arrest rate but must not win the headline.
    {
        "year": 2023,
        "crime_type": "Arson",
        "day_of_week": 2,
        "hour": 3,
        "arrest": True,
        "incident_count": 2,
    },
]


async def _seed(session):
    await session.execute(temporal_crime_stats.insert(), CUBE_ROWS)
    await session.commit()


async def test_year_range_filters_and_totals(sqlite_session):
    await _seed(sqlite_session)

    result = await get_analytics(sqlite_session, 2023, 2023, None)

    # 2024's 999 incidents must be excluded entirely.
    assert result.pattern_insights.total_incidents == 202
    assert result.start_year == 2023 and result.end_year == 2023
    assert result.crime_types == ["Arson", "Narcotics", "Theft"]


async def test_pattern_insights_peaks(sqlite_session):
    await _seed(sqlite_session)

    insights = (await get_analytics(sqlite_session, 2023, 2023, None)).pattern_insights

    # Friday 20:00 is the single busiest slot (100 + 10 = 110).
    assert (insights.peak_slot_day, insights.peak_slot_hour) == (5, 20)
    assert insights.peak_slot_count == 110
    assert insights.peak_hour == 20
    assert insights.peak_day == 5


async def test_crime_type_filter_scopes_heatmap_but_not_kpis(sqlite_session):
    await _seed(sqlite_session)

    unfiltered = await get_analytics(sqlite_session, 2023, 2023, None)
    filtered = await get_analytics(sqlite_session, 2023, 2023, "Narcotics")

    # The heatmap narrows to Narcotics' single slot...
    assert filtered.pattern_insights.total_incidents == 50
    assert filtered.pattern_insights.total_incidents != unfiltered.pattern_insights.total_incidents
    # ...but the cross-type comparisons deliberately do not change.
    assert filtered.kpis == unfiltered.kpis
    assert filtered.arrest_by_crime_type == unfiltered.arrest_by_crime_type
    # The dropdown still offers every type, not just the selected one.
    assert filtered.crime_types == unfiltered.crime_types


async def test_kpis_and_rate_ranking_floor(sqlite_session):
    await _seed(sqlite_session)

    kpis = (await get_analytics(sqlite_session, 2023, 2023, None)).kpis

    # 10 (Theft) + 45 (Narcotics) + 2 (Arson) arrests out of 202 incidents.
    assert kpis.total_arrests == 57
    assert kpis.no_arrest_count == 145
    assert kpis.overall_arrest_rate == round(100 * 57 / 202, 2)

    # Arson is 100% but only 2 incidents — below the floor, so Narcotics wins.
    assert CUBE_ROWS[-1]["incident_count"] < MIN_VOLUME_FOR_RATE_RANKING
    assert kpis.highest_arrest_type is not None
    assert kpis.highest_arrest_type.crime_type == "Narcotics"
    assert kpis.highest_arrest_type.arrest_rate == 90.0
    assert kpis.lowest_arrest_type is not None
    assert kpis.lowest_arrest_type.crime_type == "Theft"


async def test_arrest_chart_sorted_by_volume(sqlite_session):
    await _seed(sqlite_session)

    chart = (await get_analytics(sqlite_session, 2023, 2023, None)).arrest_by_crime_type

    assert [row.crime_type for row in chart] == ["Theft", "Narcotics", "Arson"]
    theft = chart[0]
    assert (theft.arrests, theft.no_arrests) == (10, 140)


async def test_empty_range_does_not_crash(sqlite_session):
    await _seed(sqlite_session)

    result = await get_analytics(sqlite_session, 1999, 1999, None)

    assert result.heatmap == []
    assert result.pattern_insights.total_incidents == 0
    assert result.kpis.overall_arrest_rate == 0.0
    assert result.kpis.highest_arrest_type is None
