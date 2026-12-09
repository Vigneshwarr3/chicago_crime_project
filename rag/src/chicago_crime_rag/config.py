"""Service settings, read from the environment (Vault-rendered rag.env + compose `environment`)."""

from __future__ import annotations

from datetime import date, datetime
from functools import lru_cache
from zoneinfo import ZoneInfo

from pydantic_settings import BaseSettings, SettingsConfigDict

CHICAGO_TZ = ZoneInfo("America/Chicago")
WINDOW_YEARS = 5  # must match airflow/chicago_crime_scripts/gold/neo4j_crime_graph.py


class Settings(BaseSettings):
    model_config = SettingsConfigDict(extra="ignore")

    # LLM
    groq_api_key: str
    groq_model: str = "openai/gpt-oss-120b"
    llm_timeout_s: float = 60.0
    rate_limit_max_wait_s: float = 20.0  # honour Groq's retry-after up to this, once

    # Neo4j: ONLY through the read-only MCP server (the service holds no Neo4j credentials)
    neo4j_mcp_url: str = "http://neo4j-mcp:8000/mcp/"

    # Postgres, read-only role ai_agent (SELECT-only, statement_timeout=15s)
    pg_host: str = "postgres_db"
    pg_port: int = 5432
    agent_pg_user: str
    agent_pg_password: str
    pg_crime_db: str = "chicago_crime_new"
    pg_analytics_db: str = "chicago_crime_analytics"

    # LangGraph checkpoints (role chat_checkpointer, DB chicago_crime_chat)
    checkpoint_postgres_uri: str
    thread_ttl_hours: int = 24
    thread_sweep_interval_s: int = 900

    # Local embeddings (TEI)
    embeddings_url: str = "http://embeddings:80"

    # Limits
    max_message_chars: int = 1000
    max_result_rows: int = 1000  # rows fetched / sent to the browser
    llm_rows: int = 30  # rows the LLM sees
    history_turns: int = 5  # earlier turns given to the planner / SQL writer
    max_query_attempts: int = 3

    # Langfuse (SDK reads LANGFUSE_* itself; these only gate behaviour)
    langfuse_public_key: str | None = None
    langfuse_secret_key: str | None = None
    langfuse_tracing_environment: str = "production"


@lru_cache
def settings() -> Settings:
    return Settings()  # type: ignore[call-arg]


def today_chicago() -> date:
    return datetime.now(CHICAGO_TZ).date()


def window_start(today: date | None = None) -> date:
    """First date held in the graph: Jan 1 of (current Chicago year - WINDOW_YEARS)."""
    today = today or today_chicago()
    return date(today.year - WINDOW_YEARS, 1, 1)
