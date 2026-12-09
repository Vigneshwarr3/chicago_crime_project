"""Boundary GeoJSON (police districts / wards / community areas) lives in
MinIO as static reference data that changes on the order of once a decade
(Chicago redrawing ward lines), not per-request. Fetching it from MinIO on
every /api/map/ call would be pure waste and adds MinIO as a failure mode
to a request that doesn't need it — instead this is loaded once into a
module-level cache from the FastAPI lifespan on startup (see main.py)."""

import json
import logging
import time

import boto3
from botocore.config import Config

from chicago_crime_backend.core.config import get_settings

log = logging.getLogger(__name__)

_BOUNDARY_KEYS: dict[str, str] = {
    "district": "boundaries/community_areas.geojson",
    "ward": "boundaries/wards.geojson",
    "police_district": "boundaries/police_districts.geojson",
}

# A file that failed to load is retried on a later request, at most this often. Failures are
# never cached: on 2026-12-05 the backend started 71 ms before MinIO after a host restart, the
# first file (community areas) got "connection refused", and the cached empty result left that
# map blank for four days until the container was restarted.
RETRY_AFTER_S = 30.0

_cache: dict[str, dict] = {}
_last_attempt: dict[str, float] = {}


def _client():
    settings = get_settings()
    return boto3.client(
        "s3",
        endpoint_url=settings.minio_endpoint,
        aws_access_key_id=settings.minio_access_key,
        aws_secret_access_key=settings.minio_secret_key,
        # Keep a retry during a MinIO outage short: it runs inside a request.
        config=Config(connect_timeout=3, read_timeout=10, retries={"max_attempts": 2}),
    )


def _load_one(client, granularity: str) -> bool:
    _last_attempt[granularity] = time.monotonic()
    key = _BOUNDARY_KEYS[granularity]
    try:
        obj = client.get_object(Bucket=get_settings().minio_boundaries_bucket, Key=key)
        _cache[granularity] = json.loads(obj["Body"].read())
        return True
    except Exception:
        log.exception(
            "Failed to load boundary file %s for %r; will retry on a later request",
            key,
            granularity,
        )
        return False


def load_boundaries() -> None:
    client = _client()
    for granularity in _BOUNDARY_KEYS:
        _load_one(client, granularity)


def get_boundary_features(granularity: str) -> list[dict]:
    if granularity not in _cache and granularity in _BOUNDARY_KEYS:
        last = _last_attempt.get(granularity)
        if last is None or time.monotonic() - last >= RETRY_AFTER_S:
            if _load_one(_client(), granularity):
                log.info("Loaded boundary file for %r on retry", granularity)
    return _cache.get(granularity, {}).get("features", [])
