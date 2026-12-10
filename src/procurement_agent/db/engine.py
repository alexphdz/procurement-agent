"""Database connection (Phase 18). PostgreSQL 16 + pgvector; DATABASE_URL from the environment
(.env). Without DATABASE_URL the app keeps using the JSON files in runtime/ (tests do too)."""

import os
from functools import cache

from dotenv import load_dotenv
from sqlalchemy import Engine, create_engine

DEFAULT_ORGANIZATION = "default"


def database_url() -> str | None:
    load_dotenv()
    return os.environ.get("DATABASE_URL") or None


def organization_id() -> str:
    """The company of the current request/job (V1-04), else PROCURE_ORGANIZATION, else default."""
    from procurement_agent.tenancy import current_organization

    return current_organization()


@cache
def get_engine(url: str) -> Engine:
    return create_engine(url, pool_pre_ping=True, future=True)
