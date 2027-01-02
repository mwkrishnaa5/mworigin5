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

# SQLite batch mode reflects existing foreign keys while rebuilding the tables.
# A naming convention gives any legacy unnamed constraints stable names so
# Alembic can preserve them while adding the quotation foreign keys.
BATCH_NAMING_CONVENTION = {
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
}


def upgrade() -> None:
    with op.batch_alter_table(
        "enquiry_handoffs", naming_convention=BATCH_NAMING_CONVENTION
    ) as batch:
        batch.add_column(sa.Column("quotation_id", sa.String(length=36), nullable=True))
        batch.create_foreign_key(
            "fk_enquiry_handoffs_quotation_id", "quotations", ["quotation_id"], ["id"], ondelete="SET NULL"
        )
    with op.batch_alter_table(
        "orders", naming_convention=BATCH_NAMING_CONVENTION
    ) as batch:
        batch.add_column(sa.Column("quotation_id", sa.String(length=36), nullable=True))
        batch.create_foreign_key(
            "fk_orders_quotation_id", "quotations", ["quotation_id"], ["id"], ondelete="SET NULL"
        )
        batch.add_column(
            sa.Column("tax_paise", sa.Integer(), nullable=False, server_default="0")
        )
    op.create_index("ix_orders_quotation", "orders", ["quotation_id"])


def downgrade() -> None:
    op.drop_index("ix_orders_quotation", table_name="orders")
    with op.batch_alter_table(
        "orders", naming_convention=BATCH_NAMING_CONVENTION
    ) as batch:
        batch.drop_constraint("fk_orders_quotation_id", type_="foreignkey")
        batch.drop_column("tax_paise")
        batch.drop_column("quotation_id")
    with op.batch_alter_table(
        "enquiry_handoffs", naming_convention=BATCH_NAMING_CONVENTION
    ) as batch:
        batch.drop_constraint("fk_enquiry_handoffs_quotation_id", type_="foreignkey")
        batch.drop_column("quotation_id")
