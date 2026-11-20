from datetime import date

from chicago_crime_backend.db.models import Prediction
from chicago_crime_backend.services import map_service
from chicago_crime_backend.services.map_service import (
    get_crime_counts_geojson,
    get_map_geojson,
    get_predictions_geojson,
)


async def test_get_crime_counts_geojson_merges_counts_and_names(
    sqlite_session, sample_boundary_features, monkeypatch
):
    monkeypatch.setattr(
        map_service.boundary_service, "get_boundary_features", lambda g: sample_boundary_features
    )

    fc = await get_crime_counts_geojson(sqlite_session, "police_district")

    by_id = {f.properties["geography_id"]: f.properties for f in fc.features}
    assert by_id["7"]["crime_count"] == 2  # both "007" theft rows
    assert by_id["7"]["name"] == "Bureau of Investigative Services"
    assert by_id["7"]["source"] == "historical"
    assert by_id["4"]["crime_count"] == 1  # the "004" battery row
    assert by_id["4"]["name"] is None  # no district_names row for "004" in fixtures
    assert fc.features[0].geometry["type"] == "Polygon"


async def test_get_crime_counts_geojson_zero_count_area_still_included(sqlite_session, monkeypatch):
    boundary_with_no_crimes = [
        {
            "type": "Feature",
            "geometry": {"type": "Polygon", "coordinates": []},
            "properties": {"dist_num": "99"},
        }
    ]
    monkeypatch.setattr(
        map_service.boundary_service, "get_boundary_features", lambda g: boundary_with_no_crimes
    )

    fc = await get_crime_counts_geojson(sqlite_session, "police_district")

    assert len(fc.features) == 1
    assert fc.features[0].properties["crime_count"] == 0


async def test_get_predictions_geojson_returns_none_when_no_predictions_for_date(sqlite_session):
    result = await get_predictions_geojson(sqlite_session, "police_district", date(2099, 1, 1))
    assert result is None


async def test_get_predictions_geojson_returns_predictions_when_present(
    sqlite_session, sample_boundary_features, monkeypatch
):
    monkeypatch.setattr(
        map_service.boundary_service, "get_boundary_features", lambda g: sample_boundary_features
    )
    target_date = date(2026, 9, 23)
    sqlite_session.add(
        Prediction(
            date=target_date,
            geography_id="7",
            geography_type="police_district",
            predicted_count=12.5,
            model_name="gbm_v1",
        )
    )
    await sqlite_session.commit()

    fc = await get_predictions_geojson(sqlite_session, "police_district", target_date)

    assert fc is not None
    by_id = {f.properties["geography_id"]: f.properties for f in fc.features}
    assert by_id["7"]["crime_count"] == 12.5
    assert by_id["7"]["source"] == "prediction"
    assert by_id["4"]["crime_count"] == 0  # boundary feature with no prediction row


async def test_get_map_geojson_falls_back_to_historical_without_a_date(
    sqlite_session, sample_boundary_features, monkeypatch
):
    monkeypatch.setattr(
        map_service.boundary_service, "get_boundary_features", lambda g: sample_boundary_features
    )

    fc = await get_map_geojson(sqlite_session, "police_district", None)

    assert fc.features[0].properties["source"] == "historical"


async def test_get_map_geojson_falls_back_to_historical_when_no_prediction_for_date(
    sqlite_session, sample_boundary_features, monkeypatch
):
    monkeypatch.setattr(
        map_service.boundary_service, "get_boundary_features", lambda g: sample_boundary_features
    )

    fc = await get_map_geojson(sqlite_session, "police_district", date(2099, 1, 1))

    assert fc.features[0].properties["source"] == "historical"


async def test_get_map_geojson_uses_predictions_when_available(sqlite_session, monkeypatch):
    boundary = [
        {
            "type": "Feature",
            "geometry": {"type": "Polygon", "coordinates": []},
            "properties": {"dist_num": "7"},
        }
    ]
    monkeypatch.setattr(map_service.boundary_service, "get_boundary_features", lambda g: boundary)
    target_date = date(2026, 9, 23)
    sqlite_session.add(
        Prediction(
            date=target_date,
            geography_id="7",
            geography_type="police_district",
            predicted_count=9.0,
            model_name="gbm_v1",
        )
    )
    await sqlite_session.commit()

    fc = await get_map_geojson(sqlite_session, "police_district", target_date)

    assert fc.features[0].properties["source"] == "prediction"
    assert fc.features[0].properties["crime_count"] == 9.0
