"""Persist order book depth so slippage can be replayed at different trade sizes.

`market_snapshots` keeps only the best bid and ask with their quantities. That answers "does the
top level cover my size" but not "what would my average fill price have been at 5,000 USDT".
The full book existed only in memory and was discarded every cycle.

Levels are stored as JSONB — one row per book rather than one row per level — and sampled on a
slower cadence than the quotes, because characterising depth does not need every second.

Revision ID: 20260812_08
Revises: 20260801_07
Create Date: 2026-08-12 00:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "20260812_08"
down_revision: str | None = "20260801_07"
branch_labels: Sequence[str] | None = None
depends_on: Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "order_book_depth",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), primary_key=True),
        sa.Column("exchange_id", sa.Uuid(), sa.ForeignKey("exchanges.id"), nullable=False),
        sa.Column("symbol_id", sa.Uuid(), sa.ForeignKey("exchange_symbols.id"), nullable=False),
        # [[price, quantity], ...] best-first, as strings to keep Decimal precision intact.
        sa.Column("bids", postgresql.JSONB(), nullable=False),
        sa.Column("asks", postgresql.JSONB(), nullable=False),
        sa.Column("source_timestamp", sa.DateTime(timezone=True), nullable=False),
        sa.Column("received_timestamp", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index(
        "ix_order_book_depth_exchange_symbol_received",
        "order_book_depth",
        ["exchange_id", "symbol_id", "received_timestamp"],
    )


def downgrade() -> None:
    op.drop_index(
        "ix_order_book_depth_exchange_symbol_received",
        table_name="order_book_depth",
    )
    op.drop_table("order_book_depth")
