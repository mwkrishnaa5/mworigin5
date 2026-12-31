"""seller-configured payments, order complaints and private evidence

Revision ID: checkout001
Revises: 667daf571701
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = "checkout001"
down_revision: Union[str, None] = "667daf571701"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("seller_websites") as batch:
        batch.alter_column(
            "require_login",
            existing_type=sa.Boolean(),
            server_default=sa.false(),
        )
        batch.add_column(
            sa.Column("accept_cod", sa.Boolean(), nullable=False, server_default=sa.true())
        )
        batch.add_column(
            sa.Column("upi_id", sa.String(length=120), nullable=False, server_default="")
        )
        batch.add_column(
            sa.Column("manual_payment_instructions", sa.Text(), nullable=False, server_default="")
        )

    with op.batch_alter_table("orders") as batch:
        batch.add_column(
            sa.Column("payment_reference", sa.String(length=120), nullable=False, server_default="")
        )
        batch.add_column(
            sa.Column("payment_reference_submitted_at", sa.DateTime(timezone=True), nullable=True)
        )

    op.create_table(
        "order_complaints",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("order_id", sa.String(length=36), nullable=False),
        sa.Column("category", sa.String(length=30), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False, server_default="open"),
        sa.Column("resolution_note", sa.Text(), nullable=False, server_default=""),
        sa.Column("evidence_keys", sa.JSON(), nullable=False, server_default=sa.text("'[]'")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["order_id"], ["orders.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_order_complaints_order", "order_complaints", ["order_id", "created_at"])
    op.create_index("ix_order_complaints_status", "order_complaints", ["status", "created_at"])


def downgrade() -> None:
    op.drop_index("ix_order_complaints_status", table_name="order_complaints")
    op.drop_index("ix_order_complaints_order", table_name="order_complaints")
    op.drop_table("order_complaints")
    with op.batch_alter_table("orders") as batch:
        batch.drop_column("payment_reference_submitted_at")
        batch.drop_column("payment_reference")
    with op.batch_alter_table("seller_websites") as batch:
        batch.drop_column("manual_payment_instructions")
        batch.drop_column("upi_id")
        batch.drop_column("accept_cod")
        batch.alter_column(
            "require_login",
            existing_type=sa.Boolean(),
            server_default=sa.false(),
        )
