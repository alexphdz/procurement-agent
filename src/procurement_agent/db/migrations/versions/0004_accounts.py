"""accounts: company mailbox, login links, sessions (V1-04)

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-09 19:30:00
"""

import sqlalchemy as sa
from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("organizations", sa.Column("mailbox", sa.String(length=64), nullable=True))
    op.add_column(
        "organizations",
        sa.Column("active", sa.Boolean(), server_default="true", nullable=False),
    )
    op.create_unique_constraint("organizations_mailbox_key", "organizations", ["mailbox"])
    op.create_table(
        "login_links",
        sa.Column("token_hash", sa.String(length=64), nullable=False),
        sa.Column("email", sa.String(length=320), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("used_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("token_hash"),
    )
    op.create_index("ix_login_links_email", "login_links", ["email"])
    op.create_table(
        "sessions",
        sa.Column("token_hash", sa.String(length=64), nullable=False),
        sa.Column("user_id", sa.BigInteger(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("token_hash"),
    )


def downgrade() -> None:
    op.drop_table("sessions")
    op.drop_index("ix_login_links_email", table_name="login_links")
    op.drop_table("login_links")
    op.drop_constraint("organizations_mailbox_key", "organizations", type_="unique")
    op.drop_column("organizations", "active")
    op.drop_column("organizations", "mailbox")
