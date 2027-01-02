"""Snapshot HSN/SAC and GST rate on order lines.

Revision ID: provider004
Revises: provider003
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "provider004"
down_revision: Union[str, Sequence[str], None] = "provider003"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("order_items", sa.Column("hsn_sac_code", sa.String(length=20), nullable=False, server_default=""))
    op.add_column("order_items", sa.Column("gst_rate", sa.Float(), nullable=False, server_default="0"))
    op.add_column("order_items", sa.Column("tax_paise", sa.Integer(), nullable=False, server_default="0"))


def downgrade() -> None:
    op.drop_column("order_items", "tax_paise")
    op.drop_column("order_items", "gst_rate")
    op.drop_column("order_items", "hsn_sac_code")
