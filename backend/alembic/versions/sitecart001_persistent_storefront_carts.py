"""Persist customer carts for published storefronts.

Revision ID: sitecart001
Revises: site004
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "sitecart001"
down_revision: Union[str, None] = "site004"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "site_carts",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column(
            "website_id",
            sa.String(length=36),
            sa.ForeignKey("seller_websites.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "seller_id",
            sa.String(length=36),
            sa.ForeignKey("sellers.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "customer_user_id",
            sa.String(length=36),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=True,
        ),
        sa.Column("cart_key_hash", sa.String(length=64), nullable=False),
        sa.Column("items", sa.JSON(), nullable=False, server_default=sa.text("'[]'")),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("website_id", "cart_key_hash", name="uq_site_carts_website_key"),
    )
    op.create_index("ix_site_carts_customer", "site_carts", ["website_id", "customer_user_id"])
    op.create_index("ix_site_carts_expiry", "site_carts", ["expires_at"])


def downgrade() -> None:
    op.drop_index("ix_site_carts_expiry", table_name="site_carts")
    op.drop_index("ix_site_carts_customer", table_name="site_carts")
    op.drop_table("site_carts")
