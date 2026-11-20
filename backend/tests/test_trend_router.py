from datetime import date

from chicago_crime_backend.routers import trend as trend_router
from chicago_crime_backend.schemas.trend import TrendPoint, TrendResponse

CANNED = TrendResponse(
    granularity="ward",
    geography_id=16,
    last_actual_date=date(2026, 9, 14),
    actual=[TrendPoint(date=date(2026, 9, 14), count=12)],
    predicted=[TrendPoint(date=date(2026, 9, 15), count=11.4)],
)


async def test_get_trend_forwards_query_params(client, monkeypatch):
    async def fake_get_trend(session, granularity, days, geography_id):
        assert (granularity, days, geography_id) == ("ward", 30, 16)
        return CANNED

    monkeypatch.setattr(trend_router.trend_service, "get_trend", fake_get_trend)

    response = await client.get("/api/trend/ward?days=30&geography_id=16")

    assert response.status_code == 200
    body = response.json()
    assert body["last_actual_date"] == "2026-09-14"
    assert body["predicted"] == [{"date": "2026-09-15", "count": 11.4}]


async def test_get_trend_rejects_too_short_window(client, monkeypatch):
    async def unexpected_call(*args, **kwargs):
        raise AssertionError("service should not be called")

    monkeypatch.setattr(trend_router.trend_service, "get_trend", unexpected_call)

    response = await client.get("/api/trend/ward?days=2")

    assert response.status_code == 422
