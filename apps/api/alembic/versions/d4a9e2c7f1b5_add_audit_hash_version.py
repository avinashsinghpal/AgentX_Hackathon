"""add hash_version to audit_logs

Revision ID: d4a9e2c7f1b5
Revises: b7e3f1c9d2a8
Create Date: 2026-11-11 21:30:00.000000

Adds hash_version (default 1) to audit_logs to distinguish legacy unkeyed SHA-256
entries (v1) from new keyed HMAC-SHA256 entries (v2).
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "d4a9e2c7f1b5"
down_revision = "b7e3f1c9d2a8"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "audit_logs",
        sa.Column(
            "hash_version",
            sa.Integer(),
            server_default=sa.text("1"),
            nullable=False,
        ),
    )


def downgrade() -> None:
    with op.batch_alter_table("audit_logs") as batch:
        batch.drop_column("hash_version")

