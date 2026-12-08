"""Alembic environment: schema from db/schema.py, URL from DATABASE_URL (or -x url=...)."""

from alembic import context
from sqlalchemy import create_engine

from procurement_agent.db.engine import database_url
from procurement_agent.db.schema import metadata

url = context.get_x_argument(as_dictionary=True).get("url") or database_url()
if not url:
    raise SystemExit("DATABASE_URL is not set")

with create_engine(url).connect() as connection:
    context.configure(connection=connection, target_metadata=metadata, compare_type=True)
    with context.begin_transaction():
        context.run_migrations()
