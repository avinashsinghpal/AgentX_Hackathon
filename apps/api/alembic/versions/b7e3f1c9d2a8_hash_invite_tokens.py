"""hash invite tokens and add revocation

Revision ID: b7e3f1c9d2a8
Revises: f5a8b2c1d9e4
Create Date: 2026-11-11 21:00:00.000000

Replaces plaintext invite_token with SHA-256 invite_token_hash, adds revoked_at column,
and revokes any pre-existing pending plaintext invites.
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "b7e3f1c9d2a8"
down_revision = "f5a8b2c1d9e4"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("seller_customer_links") as batch:
        batch.add_column(sa.Column("invite_token_hash", sa.String(length=64), nullable=True))
        batch.add_column(sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True))
        batch.create_index("ix_seller_customer_links_invite_token_hash", ["invite_token_hash"], unique=True)
        batch.drop_index("ix_seller_customer_links_invite_token")
        batch.drop_column("invite_token")

    # Invalidate any pre-existing pending plaintext invites after adding revoked_at
    bind = op.get_bind()
    bind.execute(
        sa.text(
            """
            UPDATE seller_customer_links
            SET invite_status = 'revoked', revoked_at = CURRENT_TIMESTAMP
            WHERE invite_status = 'pending'
            """
        )
    )


def downgrade() -> None:
    with op.batch_alter_table("seller_customer_links") as batch:
        batch.add_column(sa.Column("invite_token", sa.String(length=128), nullable=True))
        batch.create_index("ix_seller_customer_links_invite_token", ["invite_token"], unique=True)
        batch.drop_index("ix_seller_customer_links_invite_token_hash")
        batch.drop_column("revoked_at")
        batch.drop_column("invite_token_hash")
