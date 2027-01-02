"""Bind checkout handoffs and orders to immutable quotation totals.

Revision ID: commerce005
Revises: sitecart001
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "commerce005"
down_revision: Union[str, tuple[str, ...], None] = ("reelio008", "sitecart001")
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("enquiry_handoffs") as batch:
        batch.add_column(
            sa.Column(
                "quotation_id",
                sa.String(length=36),
                sa.ForeignKey("quotations.id", ondelete="SET NULL"),
                nullable=True,
            )
        )
    with op.batch_alter_table("orders") as batch:
        batch.add_column(
            sa.Column(
                "quotation_id",
                sa.String(length=36),
                sa.ForeignKey("quotations.id", ondelete="SET NULL"),
                nullable=True,
            )
        )
        batch.add_column(
            sa.Column("tax_paise", sa.Integer(), nullable=False, server_default="0")
        )
    op.create_index("ix_orders_quotation", "orders", ["quotation_id"])


def downgrade() -> None:
    op.drop_index("ix_orders_quotation", table_name="orders")
    with op.batch_alter_table("orders") as batch:
        batch.drop_column("tax_paise")
        batch.drop_column("quotation_id")
    with op.batch_alter_table("enquiry_handoffs") as batch:
        batch.drop_column("quotation_id")
