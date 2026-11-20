"""Two test styles, deliberately different tradeoffs:

- Service-layer tests (test_stats_service.py, test_map_service.py) run the
  real SQL query logic against a seeded in-memory SQLite database, via the
  `sqlite_session` fixture below. Fast, hermetic, no Docker/network needed,
  good for CI. The tradeoff: SQLite isn't Postgres — it won't catch
  Postgres-specific SQL issues. Today's queries are plain COUNT/GROUP BY/
  MIN/MAX/CAST, which are portable, so this is a safe bet for now. Once
  PostGIS/pgvector queries show up, those need a real Postgres fixture
  (e.g. testcontainers) — SQLite can't fake those extensions.

- Router-layer tests (test_stats_router.py, test_map_router.py) don't touch
  a database at all: they monkeypatch the service functions and assert on
  HTTP status/response shape via the `client` fixture. This is what "test
  against fixtures" means for the router layer — the service call is a
  fixture (canned data), not a database.
"""

from collections.abc import AsyncGenerator
from datetime import datetime

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from chicago_crime_backend.db.async_session import get_async_db
from chicago_crime_backend.db.models import Base as predictions_base
from chicago_crime_backend.main import app
from chicago_crime_backend.models.existing import existing_metadata

FIXTURE_ROWS = [
    {
        "INCIDENT_DATE": datetime(2024, 1, 5),
        "CRIME_TYPE_CLEAN": "Theft",
        "DISTRICT": "007",
        "WARD": "16",
        "COMMUNITY_AREA": "67",
    },
    {
        "INCIDENT_DATE": datetime(2024, 3, 20),
        "CRIME_TYPE_CLEAN": "Theft",
        "DISTRICT": "007",
        "WARD": "16",
        "COMMUNITY_AREA": "67",
    },
    {
        "INCIDENT_DATE": datetime(2023, 6, 1),
        "CRIME_TYPE_CLEAN": "Battery",
        "DISTRICT": "004",
        "WARD": "7",
        "COMMUNITY_AREA": "51",
    },
    {
        "INCIDENT_DATE": datetime(2025, 2, 14),
        "CRIME_TYPE_CLEAN": None,
        "DISTRICT": None,
        "WARD": None,
        "COMMUNITY_AREA": None,
    },
]

LOOKUP_ROWS = {
    "district_names": [{"district_id": "007", "district_name": "Bureau of Investigative Services"}],
    "ward_names": [{"ward_id": "16", "ward_name": "Ward 16"}],
    "community_area_names": [{"community_area_id": "67", "community_area_name": "West Englewood"}],
}


@pytest_asyncio.fixture
async def sqlite_session() -> AsyncGenerator[AsyncSession, None]:
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(existing_metadata.create_all)
        # predictions lives on a separate MetaData in production (see
        # models/existing.py's docstring for why) — both are fine to create
        # side by side in one ephemeral test database, since no Alembic
        # autogenerate ever runs against it.
        await conn.run_sync(predictions_base.metadata.create_all)

    session_factory = async_sessionmaker(engine, expire_on_commit=False)
    async with session_factory() as session:
        for table in existing_metadata.tables.values():
            # .get, not [...]: not every mapped table needs seed rows (e.g.
            # temporal_crime_stats, the analytics cube) — those are created
            # empty, and tests that need them seed them themselves.
            rows = FIXTURE_ROWS if table.name == "crime_incidents" else LOOKUP_ROWS.get(table.name)
            if rows:
                await session.execute(table.insert(), rows)
        await session.commit()
        yield session

    await engine.dispose()


@pytest_asyncio.fixture
async def client() -> AsyncGenerator[AsyncClient, None]:
    async def _override_get_async_db():
        yield None

    app.dependency_overrides[get_async_db] = _override_get_async_db
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        yield ac
    app.dependency_overrides.clear()


@pytest.fixture
def sample_boundary_features() -> list[dict]:
    return [
        {
            "type": "Feature",
            "geometry": {"type": "Polygon", "coordinates": [[[0, 0], [1, 0], [1, 1], [0, 0]]]},
            "properties": {"dist_num": "7", "dist_label": "007TH"},
        },
        {
            "type": "Feature",
            "geometry": {"type": "Polygon", "coordinates": [[[2, 2], [3, 2], [3, 3], [2, 2]]]},
            "properties": {"dist_num": "4", "dist_label": "004TH"},
        },
    ]
