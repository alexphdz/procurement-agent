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
    """The company this installation works for (several companies come with login)."""
    return os.environ.get("PROCURE_ORGANIZATION", DEFAULT_ORGANIZATION)


@cache
def get_engine(url: str) -> Engine:
    return create_engine(url, pool_pre_ping=True, future=True)
