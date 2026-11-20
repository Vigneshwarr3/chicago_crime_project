from datetime import date, datetime

from chicago_crime_backend.db.models import Prediction
from chicago_crime_backend.models.existing import crime_incidents
from chicago_crime_backend.services.trend_service import get_trend

# conftest's latest incident is 2025-02-14 (with NULL geography columns).
EXTRA_INCIDENTS = [
    {"INCIDENT_DATE": datetime(2025, 2, 13, 9), "WARD": "16"},
    {"INCIDENT_DATE": datetime(2025, 2, 13, 22), "WARD": "16"},
    {"INCIDENT_DATE": datetime(2025, 2, 13, 23), "WARD": "7"},
]


async def _seed(session):
    await session.execute(crime_incidents.insert(), EXTRA_INCIDENTS)
    session.add_all(
        [
            Prediction(
                date=date(2025, 2, 15),
                geography_id="16",
                geography_type="ward",
                predicted_count=2.5,
                model_name="m",
            ),
            Prediction(
                date=date(2025, 2, 15),
                geography_id="7",
                geography_type="ward",
                predicted_count=1.0,
                model_name="m",
            ),
            Prediction(
                date=date(2025, 2, 15),
                geography_id="7",
                geography_type="police_district",
                predicted_count=9.0,
                model_name="m",
            ),
        ]
    )
    await session.commit()


async def test_citywide_trend_fills_zero_days_and_sums_predictions(sqlite_session):
    await _seed(sqlite_session)

    trend = await get_trend(sqlite_session, "ward", days=7)

    assert trend.last_actual_date == date(2025, 2, 14)
    assert [p.date for p in trend.actual][0] == date(2025, 2, 8)
    assert len(trend.actual) == 7
    counts = {p.date: p.count for p in trend.actual}
    assert counts[date(2025, 2, 13)] == 3
    assert counts[date(2025, 2, 14)] == 0  # the only incident that day has no ward
    assert [(p.date, p.count) for p in trend.predicted] == [(date(2025, 2, 15), 3.5)]


async def test_trend_for_one_geography(sqlite_session):
    await _seed(sqlite_session)

    trend = await get_trend(sqlite_session, "ward", days=7, geography_id=16)

    counts = {p.date: p.count for p in trend.actual}
    assert counts[date(2025, 2, 13)] == 2
    assert [(p.date, p.count) for p in trend.predicted] == [(date(2025, 2, 15), 2.5)]
