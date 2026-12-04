"""add customer_email to orders

Revision ID: e2a1b5c8f304
Revises: c4b7e2d9a1f3
Create Date: 2026-11-11 17:00:00.000000

Adds customer_email (nullable, indexed, stored lower-case) to the orders table
to verify buyer order ownership during self-service order linking.
Backfills customer_email from the linked buyer's user email for existing orders.
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "e2a1b5c8f304"
down_revision = "c4b7e2d9a1f3"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "orders",
        sa.Column("customer_email", sa.String(length=255), nullable=True),
    )
    op.create_index(
        "ix_orders_customer_email",
        "orders",
        ["customer_email"],
        unique=False,
    )

    bind = op.get_bind()
    bind.execute(
        sa.text(
            """
            UPDATE orders
            SET customer_email = LOWER((
                SELECT users.email
                FROM buyers
                JOIN users ON users.id = buyers.user_id
                WHERE buyers.id = orders.buyer_id
            ))
            WHERE orders.buyer_id IS NOT NULL
            """
        )
    )


def downgrade() -> None:
    op.drop_index(
        "ix_orders_customer_email",
        table_name="orders",
    )
    with op.batch_alter_table("orders") as batch:
        batch.drop_column("customer_email")

