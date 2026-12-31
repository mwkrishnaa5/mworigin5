"""Merge business verification and checkout migration branches.

Revision ID: merge002
Revises: bizverify001, checkout001
"""
from typing import Sequence, Union


revision: str = "merge002"
down_revision: Union[str, tuple[str, ...]] = ("bizverify001", "checkout001")
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
