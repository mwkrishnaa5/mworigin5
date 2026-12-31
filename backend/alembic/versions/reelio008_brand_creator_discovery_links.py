"""add Brand and Creator public discovery fields

Revision ID: reelio008
Revises: bizverify002
Create Date: 2026-12-31
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "reelio008"
down_revision: Union[str, None] = "bizverify002"
branch_labels: Union[str, Sequence[str]] = None
depends_on: Union[str, Sequence[str]] = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)

    def columns(table: str) -> set[str]:
        return {item["name"] for item in inspector.get_columns(table)}

    brand_columns = columns("brand_accounts")
    with op.batch_alter_table("brand_accounts", recreate="never") as batch_op:
        if "secondary_categories" not in brand_columns:
            batch_op.add_column(
                sa.Column("secondary_categories", sa.JSON(), nullable=False, server_default=sa.text("'[]'"))
            )
        if "service_areas" not in brand_columns:
            batch_op.add_column(
                sa.Column("service_areas", sa.JSON(), nullable=False, server_default=sa.text("'[]'"))
            )

    creator_columns = columns("creator_profiles")
    with op.batch_alter_table("creator_profiles", recreate="never") as batch_op:
        if "secondary_categories" not in creator_columns:
            batch_op.add_column(
                sa.Column("secondary_categories", sa.JSON(), nullable=False, server_default=sa.text("'[]'"))
            )

    campaign_columns = columns("brand_campaigns")
    with op.batch_alter_table("brand_campaigns", recreate="never") as batch_op:
        if "target_service_areas" not in campaign_columns:
            batch_op.add_column(
                sa.Column("target_service_areas", sa.JSON(), nullable=False, server_default=sa.text("'[]'"))
            )
        if "compensation_type" not in campaign_columns:
            batch_op.add_column(
                sa.Column("compensation_type", sa.String(length=20), nullable=False, server_default=sa.text("'paid'"))
            )
        if "application_deadline" not in campaign_columns:
            batch_op.add_column(sa.Column("application_deadline", sa.DateTime(timezone=True)))
        if "terms_and_conditions" not in campaign_columns:
            batch_op.add_column(
                sa.Column("terms_and_conditions", sa.Text(), nullable=False, server_default=sa.text("''"))
            )

    post_columns = columns("creator_posts")
    if bind.dialect.name == "sqlite":
        with op.batch_alter_table("creator_posts", recreate="always") as batch_op:
            if "brand_id" not in post_columns:
                batch_op.add_column(
                    sa.Column(
                        "brand_id",
                        sa.String(length=36),
                        sa.ForeignKey(
                            "brand_accounts.id",
                            ondelete="SET NULL",
                            name="fk_creator_posts_brand_id_brand_accounts",
                        ),
                    )
                )
            if "seller_id" not in post_columns:
                batch_op.add_column(
                    sa.Column(
                        "seller_id",
                        sa.String(length=36),
                        sa.ForeignKey(
                            "sellers.id",
                            ondelete="SET NULL",
                            name="fk_creator_posts_seller_id_sellers",
                        ),
                    )
                )
            if "product_id" not in post_columns:
                batch_op.add_column(
                    sa.Column(
                        "product_id",
                        sa.String(length=36),
                        sa.ForeignKey(
                            "products.id",
                            ondelete="SET NULL",
                            name="fk_creator_posts_product_id_products",
                        ),
                    )
                )
            if "campaign_id" not in post_columns:
                batch_op.add_column(
                    sa.Column(
                        "campaign_id",
                        sa.String(length=36),
                        sa.ForeignKey(
                            "brand_campaigns.id",
                            ondelete="SET NULL",
                            name="fk_creator_posts_campaign_id_brand_campaigns",
                        ),
                    )
                )
            if "hashtags" not in post_columns:
                batch_op.add_column(
                    sa.Column("hashtags", sa.JSON(), nullable=False, server_default=sa.text("'[]'"))
                )
    else:
        if "brand_id" not in post_columns:
            op.add_column(
                "creator_posts",
                sa.Column(
                    "brand_id",
                    sa.String(length=36),
                    sa.ForeignKey(
                        "brand_accounts.id",
                        ondelete="SET NULL",
                        name="fk_creator_posts_brand_id_brand_accounts",
                    ),
                ),
            )
        if "seller_id" not in post_columns:
            op.add_column(
                "creator_posts",
                sa.Column(
                    "seller_id",
                    sa.String(length=36),
                    sa.ForeignKey(
                        "sellers.id",
                        ondelete="SET NULL",
                        name="fk_creator_posts_seller_id_sellers",
                    ),
                ),
            )
        if "product_id" not in post_columns:
            op.add_column(
                "creator_posts",
                sa.Column(
                    "product_id",
                    sa.String(length=36),
                    sa.ForeignKey(
                        "products.id",
                        ondelete="SET NULL",
                        name="fk_creator_posts_product_id_products",
                    ),
                ),
            )
        if "campaign_id" not in post_columns:
            op.add_column(
                "creator_posts",
                sa.Column(
                    "campaign_id",
                    sa.String(length=36),
                    sa.ForeignKey(
                        "brand_campaigns.id",
                        ondelete="SET NULL",
                        name="fk_creator_posts_campaign_id_brand_campaigns",
                    ),
                ),
            )
        if "hashtags" not in post_columns:
            op.add_column(
                "creator_posts",
                sa.Column("hashtags", sa.JSON(), nullable=False, server_default=sa.text("'[]'")),
            )

    inspector = sa.inspect(bind)
    post_indexes = {item["name"] for item in inspector.get_indexes("creator_posts")}
    for name, column in (
        ("ix_creator_posts_brand_id", "brand_id"),
        ("ix_creator_posts_seller_id", "seller_id"),
        ("ix_creator_posts_product_id", "product_id"),
        ("ix_creator_posts_campaign_id", "campaign_id"),
    ):
        if name not in post_indexes:
            op.create_index(name, "creator_posts", [column])

    op.create_index(
        "ix_creator_posts_public_discovery",
        "creator_posts",
        ["status", "visibility", "content_type", "created_at"],
    )
    op.create_index(
        "ix_brand_accounts_public_discovery",
        "brand_accounts",
        ["status", "verification_status", "category"],
    )
    op.create_index(
        "ix_brand_campaigns_public_discovery",
        "brand_campaigns",
        ["status", "target_category", "target_city", "starts_at", "ends_at"],
    )


def downgrade() -> None:
    op.drop_index("ix_brand_campaigns_public_discovery", table_name="brand_campaigns")
    op.drop_index("ix_brand_accounts_public_discovery", table_name="brand_accounts")
    op.drop_index("ix_creator_posts_public_discovery", table_name="creator_posts")
    for name in (
        "ix_creator_posts_campaign_id",
        "ix_creator_posts_product_id",
        "ix_creator_posts_seller_id",
        "ix_creator_posts_brand_id",
    ):
        op.drop_index(name, table_name="creator_posts")
    with op.batch_alter_table("creator_posts") as batch_op:
        batch_op.drop_column("hashtags")
        batch_op.drop_column("campaign_id")
        batch_op.drop_column("product_id")
        batch_op.drop_column("seller_id")
        batch_op.drop_column("brand_id")
    with op.batch_alter_table("brand_campaigns") as batch_op:
        batch_op.drop_column("terms_and_conditions")
        batch_op.drop_column("application_deadline")
        batch_op.drop_column("compensation_type")
        batch_op.drop_column("target_service_areas")
    with op.batch_alter_table("creator_profiles") as batch_op:
        batch_op.drop_column("secondary_categories")
    with op.batch_alter_table("brand_accounts") as batch_op:
        batch_op.drop_column("service_areas")
        batch_op.drop_column("secondary_categories")
