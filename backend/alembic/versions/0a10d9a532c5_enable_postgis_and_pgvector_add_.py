"""enable postgis and pgvector, add predictions table

Revision ID: 0a10d9a532c5
Revises:
Create Date: 2026-09-22 02:25:20.165177

Idempotent: every statement uses IF NOT EXISTS, so this is safe to re-run.
Does NOT touch/recreate the existing crime_incidents table.

The postgis/vector extension *binaries* aren't installed on the current
postgres:15 image (docker/postgres-docker.yaml) — deliberately not fixed
yet (deferred until real geospatial/RAG work needs them; see CLAUDE.md).
Each CREATE EXTENSION below runs in its own SAVEPOINT and is skipped with a
warning if unavailable, so that gap doesn't block the predictions table
this session actually needs. Re-running this migration after the image is
eventually fixed will pick up the extensions with no other changes needed.
"""

import logging
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

log = logging.getLogger("alembic.runtime.migration")

# revision identifiers, used by Alembic.
revision: str = "0a10d9a532c5"
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _try_create_extension(name: str) -> None:
    connection = op.get_bind()
    try:
        with connection.begin_nested():  # SAVEPOINT: isolate the failure
            connection.execute(sa.text(f"CREATE EXTENSION IF NOT EXISTS {name}"))
    except sa.exc.DBAPIError:
        log.warning("Extension %r is not available on this server — skipping.", name)


def upgrade() -> None:
    _try_create_extension("postgis")
    _try_create_extension("vector")

    op.execute("""
        CREATE TABLE IF NOT EXISTS predictions (
            id SERIAL PRIMARY KEY,
            date DATE NOT NULL,
            geography_id VARCHAR(10) NOT NULL,
            geography_type VARCHAR(20) NOT NULL,
            predicted_count DOUBLE PRECISION NOT NULL,
            model_name VARCHAR(100) NOT NULL,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            CONSTRAINT predictions_geography_type_check
                CHECK (geography_type IN ('district', 'ward', 'police_district'))
        )
        """)
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_predictions_date_geography "
        "ON predictions (date, geography_type, geography_id)"
    )


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS predictions")
    # Extensions are left installed on downgrade: dropping postgis/vector
    # could break other schema objects created after this migration ran,
    # and CREATE EXTENSION IF NOT EXISTS makes re-running upgrade() safe
    # regardless.
