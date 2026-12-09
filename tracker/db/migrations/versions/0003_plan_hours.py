"""add plan_hours: which planned timetable hours were fetched

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-09 10:00:00
"""
from __future__ import annotations

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0003"
down_revision: Union[str, None] = "0002"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "plan_hours",
        sa.Column("eva", sa.String(length=16), nullable=False),
        sa.Column("hour_start", sa.DateTime(timezone=True), nullable=False),
        sa.Column("fetched_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("stops", sa.Integer(), nullable=False),
        sa.PrimaryKeyConstraint("eva", "hour_start"),
    )


def downgrade() -> None:
    op.drop_table("plan_hours")
