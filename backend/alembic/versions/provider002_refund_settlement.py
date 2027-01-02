"""Persist provider refund identity and settlement state.

Revision ID: provider002
Revises: provider001
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "provider002"
down_revision: Union[str, Sequence[str], None] = "provider001"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "orders",
        sa.Column("provider_refund_id", sa.String(length=120), nullable=False, server_default=""),
    )


def downgrade() -> None:
    op.drop_column("orders", "provider_refund_id")
