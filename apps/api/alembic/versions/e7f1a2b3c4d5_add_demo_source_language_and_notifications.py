"""add demo source, buyer preferred_language, and notifications table

Revision ID: e7f1a2b3c4d5
Revises: d4a9e2c7f1b5
Create Date: 2026-11-12 09:56:00.000000

Adds:
- case_messages.source ("live" | "scripted" | "system")
- buyers.preferred_language ("en" | "hi" | "hinglish")
- notifications table for persistent buyer and seller notifications
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "e7f1a2b3c4d5"
down_revision = "d4a9e2c7f1b5"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "case_messages",
        sa.Column(
            "source",
            sa.String(length=16),
            server_default="live",
            nullable=False,
        ),
    )
    op.add_column(
        "buyers",
        sa.Column(
            "preferred_language",
            sa.String(length=16),
            server_default="en",
            nullable=False,
        ),
    )

    op.create_table(
        "notifications",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("user_id", sa.String(length=36), nullable=False),
        sa.Column("seller_id", sa.String(length=36), nullable=True),
        sa.Column("case_id", sa.String(length=36), nullable=True),
        sa.Column("event_type", sa.String(length=64), nullable=False),
        sa.Column("title", sa.String(length=255), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("source", sa.String(length=16), server_default="live", nullable=False),
        sa.Column("is_demo", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column("read_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("CURRENT_TIMESTAMP"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("CURRENT_TIMESTAMP"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name="fk_notifications_user_id_users",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["seller_id"],
            ["sellers.id"],
            name="fk_notifications_seller_id_sellers",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["case_id"],
            ["cases.id"],
            name="fk_notifications_case_id_cases",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_notifications"),
    )
    op.create_index("ix_notifications_id", "notifications", ["id"], unique=False)
    op.create_index("ix_notifications_user_id", "notifications", ["user_id"], unique=False)
    op.create_index("ix_notifications_seller_id", "notifications", ["seller_id"], unique=False)
    op.create_index("ix_notifications_case_id", "notifications", ["case_id"], unique=False)
    op.create_index("ix_notifications_event_type", "notifications", ["event_type"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_notifications_event_type", table_name="notifications")
    op.drop_index("ix_notifications_case_id", table_name="notifications")
    op.drop_index("ix_notifications_seller_id", table_name="notifications")
    op.drop_index("ix_notifications_user_id", table_name="notifications")
    op.drop_index("ix_notifications_id", table_name="notifications")
    op.drop_table("notifications")

    with op.batch_alter_table("buyers") as batch:
        batch.drop_column("preferred_language")

    with op.batch_alter_table("case_messages") as batch:
        batch.drop_column("source")

