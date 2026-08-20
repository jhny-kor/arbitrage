"""Create the P0 market reference and history tables.

Revision ID: 20260728_01
Revises:
Create Date: 2026-07-28 00:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "20260728_01"
down_revision: str | None = None
branch_labels: Sequence[str] | None = None
depends_on: Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "exchanges",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("code", sa.Text(), nullable=False, unique=True),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column(
            "market_data_enabled", sa.Boolean(), nullable=False, server_default=sa.true()
        ),
        sa.Column("trading_enabled", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column(
            "withdrawal_enabled", sa.Boolean(), nullable=False, server_default=sa.false()
        ),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("last_latency_ms", sa.Integer(), nullable=True),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
    )
    op.create_table(
        "exchange_symbols",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("exchange_id", sa.Uuid(), sa.ForeignKey("exchanges.id"), nullable=False),
        sa.Column("canonical_symbol", sa.Text(), nullable=False),
        sa.Column("exchange_symbol", sa.Text(), nullable=False),
        sa.Column("base_asset", sa.Text(), nullable=False),
        sa.Column("quote_asset", sa.Text(), nullable=False),
        sa.Column("active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.UniqueConstraint("exchange_id", "canonical_symbol"),
    )
    op.create_table(
        "market_snapshots",
        sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column("exchange_id", sa.Uuid(), sa.ForeignKey("exchanges.id"), nullable=False),
        sa.Column("symbol_id", sa.Uuid(), sa.ForeignKey("exchange_symbols.id"), nullable=False),
        sa.Column("bid", sa.Numeric(38, 18), nullable=False),
        sa.Column("bid_qty", sa.Numeric(38, 18), nullable=False),
        sa.Column("ask", sa.Numeric(38, 18), nullable=False),
        sa.Column("ask_qty", sa.Numeric(38, 18), nullable=False),
        sa.Column("last", sa.Numeric(38, 18), nullable=True),
        sa.Column("volume_24h", sa.Numeric(38, 18), nullable=True),
        sa.Column("source_timestamp", sa.DateTime(timezone=True), nullable=False),
        sa.Column("received_timestamp", sa.DateTime(timezone=True), nullable=False),
        sa.Column("latency_ms", sa.Integer(), nullable=False),
        sa.Column("status", sa.Text(), nullable=False),
    )
    op.create_index(
        "ix_market_snapshots_exchange_symbol_received",
        "market_snapshots",
        ["exchange_id", "symbol_id", "received_timestamp"],
    )


def downgrade() -> None:
    op.drop_index("ix_market_snapshots_exchange_symbol_received", table_name="market_snapshots")
    op.drop_table("market_snapshots")
    op.drop_table("exchange_symbols")
    op.drop_table("exchanges")
