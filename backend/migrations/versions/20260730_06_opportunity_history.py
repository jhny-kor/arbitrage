"""Create the arbitrage opportunity history table.

Only valid opportunities are recorded, so the premium trend can be charted without storing
every rejected combination on every calculation cycle.

Revision ID: 20260730_06
Revises: 20260728_05
Create Date: 2026-07-30 00:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "20260730_06"
down_revision: str | None = "20260728_05"
branch_labels: Sequence[str] | None = None
depends_on: Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "arbitrage_opportunities",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("symbol", sa.Text(), nullable=False),
        sa.Column("trade_amount", sa.Numeric(38, 18), nullable=False),
        sa.Column("buy_exchange", sa.Text(), nullable=False),
        sa.Column("sell_exchange", sa.Text(), nullable=False),
        sa.Column("strategy_type", sa.Text(), nullable=False),
        sa.Column("buy_vwap", sa.Numeric(38, 18), nullable=False),
        sa.Column("sell_vwap", sa.Numeric(38, 18), nullable=False),
        sa.Column("gross_spread_pct", sa.Numeric(38, 18), nullable=False),
        sa.Column("costs", postgresql.JSONB(), nullable=False),
        sa.Column("estimated_profit", sa.Numeric(38, 18), nullable=False),
        sa.Column("estimated_profit_pct", sa.Numeric(38, 18), nullable=False),
        sa.Column("common_networks", postgresql.JSONB(), nullable=True),
        sa.Column("fx_pair", sa.Text(), nullable=True),
        sa.Column("fx_rate", sa.Numeric(38, 18), nullable=True),
        sa.Column("fx_source", sa.Text(), nullable=True),
        sa.Column("fx_as_of", sa.DateTime(timezone=True), nullable=True),
        sa.Column("estimated_fields", postgresql.JSONB(), nullable=True),
        sa.Column("calculation_version", sa.Text(), nullable=False),
        sa.Column("detected_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index(
        "ix_arbitrage_opportunities_symbol_detected",
        "arbitrage_opportunities",
        ["symbol", "detected_at"],
    )
    op.create_index(
        "ix_arbitrage_opportunities_pair_detected",
        "arbitrage_opportunities",
        ["buy_exchange", "sell_exchange", "detected_at"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_arbitrage_opportunities_pair_detected",
        table_name="arbitrage_opportunities",
    )
    op.drop_index(
        "ix_arbitrage_opportunities_symbol_detected",
        table_name="arbitrage_opportunities",
    )
    op.drop_table("arbitrage_opportunities")
