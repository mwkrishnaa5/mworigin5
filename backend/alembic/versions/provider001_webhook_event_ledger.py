"""Persist authenticated external provider webhook events.

Revision ID: provider001
Revises: commerce005
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "provider001"
down_revision: Union[str, Sequence[str], None] = "commerce005"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("orders", sa.Column("provider_order_id", sa.String(length=120), nullable=False, server_default=""))
    op.add_column("whatsapp_connections", sa.Column("provider_phone_number_id", sa.String(length=80), nullable=False, server_default=""))
    op.add_column("whatsapp_connections", sa.Column("provider_access_token_encrypted", sa.Text(), nullable=False, server_default=""))
    op.add_column("orders", sa.Column("provider_shipment_id", sa.String(length=120), nullable=False, server_default=""))
    op.add_column("orders", sa.Column("provider_return_id", sa.String(length=120), nullable=False, server_default=""))
    op.create_table(
        "provider_webhook_events",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("provider", sa.String(length=30), nullable=False),
        sa.Column("provider_event_id", sa.String(length=160), nullable=False),
        sa.Column("event_type", sa.String(length=100), nullable=False, server_default=""),
        sa.Column("payload", sa.JSON(), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False, server_default="received"),
        sa.Column("order_id", sa.String(length=36), nullable=True),
        sa.Column("error", sa.String(length=400), nullable=False, server_default=""),
        sa.Column("received_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("processed_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["order_id"], ["orders.id"], ondelete="SET NULL"),
        sa.UniqueConstraint("provider", "provider_event_id", name="uq_provider_webhook_event"),
    )
    op.create_index(
        "ix_provider_webhook_status",
        "provider_webhook_events",
        ["provider", "status", "received_at"],
    )


def downgrade() -> None:
    op.drop_column("whatsapp_connections", "provider_access_token_encrypted")
    op.drop_column("whatsapp_connections", "provider_phone_number_id")
    op.drop_column("orders", "provider_return_id")
    op.drop_column("orders", "provider_shipment_id")
    op.drop_column("orders", "provider_order_id")
    op.drop_index("ix_provider_webhook_status", table_name="provider_webhook_events")
    op.drop_table("provider_webhook_events")
