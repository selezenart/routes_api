"""add monthly_stats and retention_state: raw stop_events older than 14 days rolled up

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-09 15:00:00
"""
from __future__ import annotations

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0004"
down_revision: Union[str, None] = "0003"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "monthly_stats",
        sa.Column("month", sa.Date(), nullable=False),
        sa.Column("eva", sa.String(length=16), nullable=False),
        sa.Column("line", sa.String(length=32), nullable=False),
        sa.Column("hour_berlin", sa.SmallInteger(), nullable=False),
        sa.Column("day_type", sa.String(length=8), nullable=False),
        sa.Column("station", sa.String(length=128), nullable=False),
        sa.Column("stops", sa.Integer(), nullable=False),
        sa.Column("cancelled", sa.Integer(), nullable=False),
        sa.Column("judged", sa.Integer(), nullable=False),
        sa.Column("on_time", sa.Integer(), nullable=False),
        sa.Column("delay_sum", sa.Integer(), nullable=False),
        sa.Column("delay_count", sa.Integer(), nullable=False),
        sa.PrimaryKeyConstraint("month", "eva", "line", "hour_berlin", "day_type"),
    )
    op.create_table(
        "retention_state",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("rolled_until", sa.Date(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )


def downgrade() -> None:
    op.drop_table("retention_state")
    op.drop_table("monthly_stats")
