"""Merge CRM and App Ecosystem migration heads

Revision ID: 667daf571701
Revises: crm003, ecosystem002
Create Date: 2026-12-26 07:41:36.399832
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = '667daf571701'
down_revision: Union[str, None] = ('crm003', 'ecosystem002')
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
