from functools import lru_cache
from urllib.parse import quote_plus

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Env var names mirror what airflow/chicago_crime_bronze_etl_dag.py already reads
    (PG_*, MINIO_*) so a single .env can be shared with the pipeline if needed."""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    pg_host: str = "localhost"
    pg_port: int = 5432
    pg_user: str = "admin"
    pg_password: str = ""
    pg_db: str = "chicago_crime_new"

    # Separate database holding the gold_ml serving table
    # (studio_area_snapshot), written by the Spark pipeline's
    # load_studio_postgres.py. Same server, different DB — hence its own
    # engine in db/analytics_session.py rather than a second schema.
    chicago_analytics_db: str = "chicago_crime_analytics"

    minio_endpoint: str = "http://localhost:9500"
    minio_access_key: str = ""
    minio_secret_key: str = ""
    minio_bucket: str = "chicago-crime-data-nlp"
    # Boundary GeoJSON (police_districts/wards/community_areas), under
    # boundaries/ in the same bucket as the raw/processed crime data.
    # Previously a separate "chicago-crime-data" bucket; consolidated here so
    # the old bucket has no live dependents.
    minio_boundaries_bucket: str = "chicago-crime-data-nlp"

    cors_origins: str = "http://localhost:3000"

    mlflow_tracking_uri: str = "http://localhost:5000"

    # How many days past today (Chicago time) predict_daily.py forecasts.
    # The source feed lags ~10 days, so the days between the last real data
    # and today are forecast too, as stepping stones. Override per run with
    # the FORECAST_DAYS_AHEAD env var.
    forecast_days_ahead: int = Field(default=7, ge=1)

    @property
    def database_url(self) -> str:
        # quote_plus: pg_password may contain characters like '@' that are
        # not valid unescaped inside a URL's userinfo segment (this DB's
        # actual password does, e.g. "admin@123" — unescaped it gets parsed
        # as part of the host instead of the password).
        user = quote_plus(self.pg_user)
        password = quote_plus(self.pg_password)
        return f"postgresql+psycopg://{user}:{password}@{self.pg_host}:{self.pg_port}/{self.pg_db}"

    @property
    def chicago_analytics_database_url(self) -> str:
        user = quote_plus(self.pg_user)
        password = quote_plus(self.pg_password)
        return (
            f"postgresql+psycopg://{user}:{password}"
            f"@{self.pg_host}:{self.pg_port}/{self.chicago_analytics_db}"
        )


@lru_cache
def get_settings() -> Settings:
    return Settings()
