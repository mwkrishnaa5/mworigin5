"""Smart QR Shop racks, product QR identities and scan events.

Revision ID: smartqr001
Revises: 667daf571701, channel001
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "smartqr001"
down_revision: Union[str, None] = ("667daf571701", "channel001")
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "shop_racks",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("seller_id", sa.String(length=36), sa.ForeignKey("sellers.id", ondelete="CASCADE"), nullable=False),
        sa.Column("name", sa.String(length=100), nullable=False),
        sa.Column("description", sa.String(length=500), nullable=False, server_default=""),
        sa.Column("public_token_hash", sa.String(length=64), nullable=False, unique=True),
        sa.Column("status", sa.String(length=20), nullable=False, server_default="active"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_shop_racks_seller_status", "shop_racks", ["seller_id", "status"])

    op.create_table(
        "shop_rack_items",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("rack_id", sa.String(length=36), sa.ForeignKey("shop_racks.id", ondelete="CASCADE"), nullable=False),
        sa.Column("product_id", sa.String(length=36), sa.ForeignKey("products.id", ondelete="CASCADE"), nullable=False),
        sa.Column("product_variant_id", sa.String(length=36), sa.ForeignKey("product_variants.id", ondelete="CASCADE")),
        sa.Column("sort_order", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("rack_id", "product_id", "product_variant_id", name="uq_shop_rack_product_variant"),
    )
    op.create_index("ix_shop_rack_items_product", "shop_rack_items", ["product_id", "active"])

    op.create_table(
        "product_qr_identities",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("seller_id", sa.String(length=36), sa.ForeignKey("sellers.id", ondelete="CASCADE"), nullable=False),
        sa.Column("product_id", sa.String(length=36), sa.ForeignKey("products.id", ondelete="CASCADE"), nullable=False),
        sa.Column("product_variant_id", sa.String(length=36), sa.ForeignKey("product_variants.id", ondelete="CASCADE")),
        sa.Column("public_token_hash", sa.String(length=64), nullable=False, unique=True),
        sa.Column("status", sa.String(length=20), nullable=False, server_default="active"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_product_qr_seller_product", "product_qr_identities", ["seller_id", "product_id", "status"])

    op.create_table(
        "shop_qr_events",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("seller_id", sa.String(length=36), sa.ForeignKey("sellers.id", ondelete="CASCADE"), nullable=False),
        sa.Column("rack_id", sa.String(length=36), sa.ForeignKey("shop_racks.id", ondelete="SET NULL")),
        sa.Column("product_id", sa.String(length=36), sa.ForeignKey("products.id", ondelete="SET NULL")),
        sa.Column("product_variant_id", sa.String(length=36), sa.ForeignKey("product_variants.id", ondelete="SET NULL")),
        sa.Column("event_type", sa.String(length=40), nullable=False),
        sa.Column("anonymous_session_hash", sa.String(length=64)),
        sa.Column("source", sa.String(length=20), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_shop_qr_events_seller_time", "shop_qr_events", ["seller_id", "created_at"])
    op.create_index("ix_shop_qr_events_rack_time", "shop_qr_events", ["seller_id", "rack_id", "created_at"])
    op.create_index("ix_shop_qr_events_product_time", "shop_qr_events", ["seller_id", "product_id", "created_at"])


def downgrade() -> None:
    op.drop_index("ix_shop_qr_events_product_time", table_name="shop_qr_events")
    op.drop_index("ix_shop_qr_events_rack_time", table_name="shop_qr_events")
    op.drop_index("ix_shop_qr_events_seller_time", table_name="shop_qr_events")
    op.drop_table("shop_qr_events")
    op.drop_index("ix_product_qr_seller_product", table_name="product_qr_identities")
    op.drop_table("product_qr_identities")
    op.drop_index("ix_shop_rack_items_product", table_name="shop_rack_items")
    op.drop_table("shop_rack_items")
    op.drop_index("ix_shop_racks_seller_status", table_name="shop_racks")
    op.drop_table("shop_racks")
