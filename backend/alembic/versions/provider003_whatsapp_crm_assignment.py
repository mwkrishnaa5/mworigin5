"""Add assignment to channel conversations.

Revision ID: provider003
Revises: provider002
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "provider003"
down_revision: Union[str, Sequence[str], None] = "provider002"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "channel_conversations",
        sa.Column("assigned_user_id", sa.String(length=36), nullable=True),
    )
    op.create_foreign_key(
        "fk_channel_conversations_assigned_user_id_users",
        "channel_conversations", "users", ["assigned_user_id"], ["id"], ondelete="SET NULL",
    )
    op.create_index(
        "ix_channel_conversations_assigned_status",
        "channel_conversations", ["seller_id", "assigned_user_id", "status"],
    )


def downgrade() -> None:
    op.drop_index("ix_channel_conversations_assigned_status", table_name="channel_conversations")
    op.drop_constraint(
        "fk_channel_conversations_assigned_user_id_users",
        "channel_conversations", type_="foreignkey",
    )
    op.drop_column("channel_conversations", "assigned_user_id")
