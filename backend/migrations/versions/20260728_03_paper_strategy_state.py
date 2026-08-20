"""Persist PAPER-only funding and inventory strategy state.

Revision ID: 20260728_03
Revises: 20260728_02
Create Date: 2026-07-28 00:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "20260728_03"
down_revision: str | None = "20260728_02"
branch_labels: Sequence[str] | None = None
depends_on: Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "paper_strategy_state",
        sa.Column("key", sa.Text(), primary_key=True),
        sa.Column("funding_settings", postgresql.JSONB(), nullable=False),
        sa.Column("inventory_settings", postgresql.JSONB(), nullable=False),
        sa.Column("inventory_balances", postgresql.JSONB(), nullable=False),
        sa.Column("inventory_executions", postgresql.JSONB(), nullable=False),
        sa.Column("idempotency_keys", postgresql.JSONB(), nullable=False),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.CheckConstraint("key = 'paper'"),
    )


def downgrade() -> None:
    op.drop_table("paper_strategy_state")
