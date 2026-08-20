"""Create the per-minute premium rollup.

The premium is reconstructed from `market_snapshots`, which are purged after 7 days. The
question the observation phase exists to answer — is a premium spike routine or exceptional —
needs weeks, so the answer would be deleted before it could be given.

One row per minute per base asset is ~1,440 rows/day against ~190,000 raw snapshot rows, so the
rollup can be kept for a year while the raw snapshots keep rolling off on their short window.

Revision ID: 20260801_07
Revises: 20260730_06
Create Date: 2026-08-01 00:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "20260801_07"
down_revision: str | None = "20260730_06"
branch_labels: Sequence[str] | None = None
depends_on: Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "premium_minutes",
        sa.Column("bucket", sa.DateTime(timezone=True), primary_key=True),
        sa.Column("base_asset", sa.Text(), primary_key=True),
        sa.Column("premium_pct", sa.Numeric(38, 18), nullable=False),
        sa.Column("buy_exchange", sa.Text(), nullable=False),
        sa.Column("sell_exchange", sa.Text(), nullable=False),
        sa.Column("krw_per_usdt", sa.Numeric(38, 18), nullable=False),
        sa.Column("computed_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index(
        "ix_premium_minutes_asset_bucket",
        "premium_minutes",
        ["base_asset", "bucket"],
    )


def downgrade() -> None:
    op.drop_index("ix_premium_minutes_asset_bucket", table_name="premium_minutes")
    op.drop_table("premium_minutes")
