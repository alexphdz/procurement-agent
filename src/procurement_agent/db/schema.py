"""Database schema (Phase 18). Every table carries organization_id (several companies later).
Cases keep their full content as JSONB (the Pydantic model stays the boundary); the columns
next to it are what we filter and sort by."""

from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    Column,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    MetaData,
    String,
    Table,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB

metadata = MetaData()
Json = JSON().with_variant(JSONB(), "postgresql")


def _org() -> Column:
    return Column("organization_id", String(64), ForeignKey("organizations.id"), nullable=False)


organizations = Table(
    "organizations",
    metadata,
    Column("id", String(64), primary_key=True),
    Column("name", String(200), nullable=False),
    Column("settings", Json, nullable=False, server_default="{}"),
    Column("created_at", DateTime(timezone=True), server_default=func.now(), nullable=False),
    Column("mailbox", String(64), unique=True),  # V1-04: its inbound address, e.g. pa-acme
    Column("active", Boolean, nullable=False, server_default="true"),
)

users = Table(  # one row per company member (V1-04)
    "users",
    metadata,
    Column("id", BigInteger, primary_key=True, autoincrement=True),
    _org(),
    Column("email", String(320), nullable=False),
    Column("name", String(200), nullable=False),
    Column("role", String(32), nullable=False, server_default="buyer"),
    Column("active", Boolean, nullable=False, server_default="true"),
    Column("created_at", DateTime(timezone=True), server_default=func.now(), nullable=False),
    UniqueConstraint("organization_id", "email"),
)

cases = Table(
    "cases",
    metadata,
    _org(),
    Column("case_id", String(100), nullable=False),
    Column("state", String(40), nullable=False),
    Column("next_action", String(40), nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("updated_at", DateTime(timezone=True), server_default=func.now(), nullable=False),
    Column("data", Json, nullable=False),  # the full Case (Pydantic JSON)
    UniqueConstraint("organization_id", "case_id"),
)
Index("ix_cases_org_state", cases.c.organization_id, cases.c.state)

audit_events = Table(  # append-only
    "audit_events",
    metadata,
    Column("id", BigInteger, primary_key=True, autoincrement=True),
    _org(),
    Column("event_key", String(64), nullable=False),  # content hash: imports never duplicate
    Column("at", DateTime(timezone=True), nullable=False),
    Column("case_id", String(100), nullable=False),
    Column("actor", String(320), nullable=False),
    Column("event", String(80), nullable=False),
    Column("details", Json, nullable=False),
    UniqueConstraint("organization_id", "event_key"),
)
Index("ix_audit_org_case", audit_events.c.organization_id, audit_events.c.case_id)

email_messages = Table(  # every email in and out, kept internally
    "email_messages",
    metadata,
    Column("id", BigInteger, primary_key=True, autoincrement=True),
    _org(),
    Column("message_key", String(300), nullable=False),  # Message-Id or our own key
    Column("direction", String(8), nullable=False),  # in / out
    Column("kind", String(30), nullable=False),  # request, quote, answer, rfq, po, questions…
    Column("case_id", String(100)),
    Column("supplier_id", String(60)),
    Column("at", DateTime(timezone=True), nullable=False),
    Column("from_address", String(320), nullable=False),
    Column("to_addresses", Json, nullable=False),
    Column("subject", Text, nullable=False, server_default=""),
    Column("body", Text, nullable=False, server_default=""),
    Column("headers", Json, nullable=False, server_default="{}"),
    Column("attachments", Json, nullable=False, server_default="[]"),  # name, type, size, path
    Column("status", String(40), nullable=False, server_default="stored"),
    Column("detail", Text, nullable=False, server_default=""),
    UniqueConstraint("organization_id", "direction", "message_key"),
)
Index("ix_email_org_case", email_messages.c.organization_id, email_messages.c.case_id)

chat_messages = Table(
    "chat_messages",
    metadata,
    Column("id", String(40), primary_key=True),
    _org(),
    Column("user_id", BigInteger, ForeignKey("users.id")),  # null until login exists
    Column("at", DateTime(timezone=True), nullable=False),
    Column("role", String(10), nullable=False),
    Column("text", Text, nullable=False, server_default=""),
    Column("focus", String(100)),
    Column("proposal", Json),  # the card (action, decision, files) and its status
)
Index("ix_chat_org_at", chat_messages.c.organization_id, chat_messages.c.at)

usage_records = Table(
    "usage_records",
    metadata,
    Column("id", BigInteger, primary_key=True, autoincrement=True),
    _org(),
    Column("record_key", String(64), nullable=False),
    Column("type", String(10), nullable=False),  # call / link
    Column("at", DateTime(timezone=True), nullable=False),
    Column("model", String(100)),
    Column("purpose", String(80)),
    Column("case_id", String(100)),
    Column("scope", String(40)),
    Column("run", String(100)),
    Column("input_tokens", Integer),
    Column("output_tokens", Integer),
    Column("cache_read_tokens", Integer),
    Column("cache_write_tokens", Integer),
    Column("cost_usd", Float),
    Column("cost_estimated", Boolean),
    Column("latency_ms", Float),
    Column("request_id", String(120)),
    UniqueConstraint("organization_id", "record_key"),
)

requesters = Table(
    "requesters",
    metadata,
    _org(),
    Column("requester_key", String(200), nullable=False),  # requester or department, lowercase
    Column("email", String(320), nullable=False),
    Column("updated_at", DateTime(timezone=True), server_default=func.now(), nullable=False),
    UniqueConstraint("organization_id", "requester_key"),
)

suppliers = Table(  # Phase 19: the supplier directory
    "suppliers",
    metadata,
    _org(),
    Column("supplier_id", String(60), nullable=False),
    Column("name", String(300), nullable=False),
    Column("email", String(320), nullable=False),
    Column("country", String(2), nullable=False),
    Column("city", String(200), nullable=False),
    Column("categories", Json, nullable=False),
    Column("serves_countries", Json, nullable=False),
    Column("lead_time_days", Integer, nullable=False),
    Column("currency", String(3), nullable=False),
    Column("default_incoterm", String(3)),
    Column("active", Boolean, nullable=False, server_default="true"),
    Column("source", String(20), nullable=False, server_default="manual"),  # seed/import/manual
    Column("updated_at", DateTime(timezone=True), server_default=func.now(), nullable=False),
    UniqueConstraint("organization_id", "supplier_id"),
)

price_history = Table(  # Phase 20: purchase memory
    "price_history",
    metadata,
    Column("id", BigInteger, primary_key=True, autoincrement=True),
    _org(),
    Column("source", String(10), nullable=False),  # quote / po / import / demo
    Column("source_ref", String(300), nullable=False),
    Column("case_id", String(100)),
    Column("supplier_id", String(60)),
    Column("supplier_name", String(300), nullable=False),
    Column("description", Text, nullable=False),
    Column("specifications", Text, nullable=False, server_default=""),
    Column("quantity", Float),
    Column("unit", String(30), nullable=False),
    Column("unit_price", Float, nullable=False),
    Column("currency", String(3), nullable=False),
    Column("at", Date, nullable=False),
    Column("awarded", Boolean, nullable=False, server_default="false"),
    Column("embedding", Vector(1024), nullable=False),
    Column("embedding_model", String(100), nullable=False),
    UniqueConstraint("organization_id", "source_ref"),
)

login_links = Table(  # V1-04: single-use sign-in links (only the token hash is stored)
    "login_links",
    metadata,
    Column("token_hash", String(64), primary_key=True),
    Column("email", String(320), nullable=False, index=True),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("expires_at", DateTime(timezone=True), nullable=False),
    Column("used_at", DateTime(timezone=True)),
)

sessions = Table(  # V1-04: signed-in browsers (only the token hash is stored)
    "sessions",
    metadata,
    Column("token_hash", String(64), primary_key=True),
    Column("user_id", BigInteger, ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
    Column("created_at", DateTime(timezone=True), server_default=func.now(), nullable=False),
    Column("expires_at", DateTime(timezone=True), nullable=False),
)
