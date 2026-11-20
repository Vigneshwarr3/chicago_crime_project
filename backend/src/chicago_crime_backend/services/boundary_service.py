"""Boundary GeoJSON (police districts / wards / community areas) lives in
MinIO as static reference data that changes on the order of once a decade
(Chicago redrawing ward lines), not per-request. Fetching it from MinIO on
every /api/map/ call would be pure waste and adds MinIO as a failure mode
to a request that doesn't need it — instead this is loaded once into a
module-level cache from the FastAPI lifespan on startup (see main.py)."""

import json
import logging

import boto3

from chicago_crime_backend.core.config import get_settings

log = logging.getLogger(__name__)

_BOUNDARY_KEYS: dict[str, str] = {
    "district": "boundaries/community_areas.geojson",
    "ward": "boundaries/wards.geojson",
    "police_district": "boundaries/police_districts.geojson",
}

_cache: dict[str, dict] = {}


def load_boundaries() -> None:
    settings = get_settings()
    client = boto3.client(
        "s3",
        endpoint_url=settings.minio_endpoint,
        aws_access_key_id=settings.minio_access_key,
        aws_secret_access_key=settings.minio_secret_key,
    )
    for granularity, key in _BOUNDARY_KEYS.items():
        try:
            obj = client.get_object(Bucket=settings.minio_boundaries_bucket, Key=key)
            _cache[granularity] = json.loads(obj["Body"].read())
        except Exception:
            log.exception("Failed to load boundary file %s for %r", key, granularity)
            _cache[granularity] = {"type": "FeatureCollection", "features": []}


def get_boundary_features(granularity: str) -> list[dict]:
    return _cache.get(granularity, {}).get("features", [])
