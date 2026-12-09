"""add leg_services and leg_build_state: precomputed legs for the connection search

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-09 17:00:00
"""
from __future__ import annotations

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0005"
down_revision: Union[str, None] = "0004"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "leg_services",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("line", sa.String(length=32), nullable=False),
        sa.Column("from_eva", sa.String(length=16), nullable=False),
        sa.Column("to_eva", sa.String(length=16), nullable=False),
        sa.Column("dep_min", sa.SmallInteger(), nullable=False),
        sa.Column("arr_wall", sa.SmallInteger(), nullable=False),
        sa.Column("duration", sa.SmallInteger(), nullable=False),
        sa.Column("day_type", sa.String(length=8), nullable=False),
        sa.Column("passed", sa.Text(), nullable=False),
        sa.Column("runs", sa.Text(), nullable=False),
        sa.Column("last_date", sa.Date(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "line", "from_eva", "to_eva", "dep_min", "arr_wall", "day_type", name="uq_leg_services_key"
        ),
    )
    op.create_index("ix_leg_services_from", "leg_services", ["from_eva", "day_type"])
    op.create_index("ix_leg_services_to", "leg_services", ["to_eva", "day_type"])
    op.create_table(
        "leg_build_state",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("built_until", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )


def downgrade() -> None:
    op.drop_table("leg_build_state")
    op.drop_index("ix_leg_services_to", table_name="leg_services")
    op.drop_index("ix_leg_services_from", table_name="leg_services")
    op.drop_table("leg_services")
