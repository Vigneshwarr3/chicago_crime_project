from datetime import date

from chicago_crime_backend.routers import map as map_router
from chicago_crime_backend.schemas.geojson import Feature, FeatureCollection

CANNED_FC = FeatureCollection(
    features=[
        Feature(
            geometry={"type": "Polygon", "coordinates": []},
            properties={"geography_id": "7", "geography_type": "police_district", "crime_count": 5},
        )
    ]
)


async def test_get_map_valid_granularity_no_date(client, monkeypatch):
    async def fake_get_map_geojson(session, granularity, target_date):
        assert granularity == "police_district"
        assert target_date is None
        return CANNED_FC

    monkeypatch.setattr(map_router.map_service, "get_map_geojson", fake_get_map_geojson)

    response = await client.get("/api/map/police_district")

    assert response.status_code == 200
    body = response.json()
    assert body["type"] == "FeatureCollection"
    assert body["features"][0]["properties"]["crime_count"] == 5


async def test_get_map_forwards_date_query_param(client, monkeypatch):
    async def fake_get_map_geojson(session, granularity, target_date):
        assert target_date == date(2026, 9, 23)
        return CANNED_FC

    monkeypatch.setattr(map_router.map_service, "get_map_geojson", fake_get_map_geojson)

    response = await client.get("/api/map/police_district?date=2026-09-23")

    assert response.status_code == 200


async def test_get_map_invalid_granularity_rejected_before_reaching_service(client, monkeypatch):
    async def unexpected_call(session, granularity, target_date):
        raise AssertionError("service should not be called for an invalid granularity")

    monkeypatch.setattr(map_router.map_service, "get_map_geojson", unexpected_call)

    response = await client.get("/api/map/not-a-real-granularity")

    assert response.status_code == 422
