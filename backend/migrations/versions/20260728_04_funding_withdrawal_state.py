"""Persist read-only funding rates and safe withdrawal-review state.

Revision ID: 20260728_04
Revises: 20260728_03
Create Date: 2026-07-28
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "20260728_04"
down_revision: str | None = "20260728_03"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "funding_rates",
        sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column("exchange", sa.Text(), nullable=False),
        sa.Column("symbol", sa.Text(), nullable=False),
        sa.Column("rate", sa.Numeric(38, 18), nullable=False),
        sa.Column("interval_seconds", sa.Integer(), nullable=False),
        sa.Column("next_funding_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("mark_price", sa.Numeric(38, 18), nullable=False),
        sa.Column("index_price", sa.Numeric(38, 18), nullable=False),
        sa.Column("basis_pct", sa.Numeric(38, 18), nullable=False),
        sa.Column("annualized_rate_pct", sa.Numeric(38, 18), nullable=False),
        sa.Column("collected_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("status", sa.Text(), nullable=False),
    )
    op.create_index(
        "ix_funding_rates_exchange_symbol_collected_at",
        "funding_rates",
        ["exchange", "symbol", sa.text("collected_at DESC")],
    )
    op.create_table(
        "withdrawal_requests",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("source_exchange", sa.Text(), nullable=False),
        sa.Column("destination_exchange", sa.Text(), nullable=False),
        sa.Column("asset", sa.Text(), nullable=False),
        sa.Column("network", sa.Text(), nullable=False),
        sa.Column("amount", sa.Numeric(38, 18), nullable=False),
        sa.Column("whitelist_id", sa.Text(), nullable=False),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("fee", sa.Numeric(38, 18), nullable=False),
        sa.Column("net_amount", sa.Numeric(38, 18), nullable=False),
        sa.Column("txid", sa.Text(), nullable=True),
        sa.Column("failure_reason", sa.Text(), nullable=True),
        sa.Column("approval_expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("idempotency_key", sa.Text(), nullable=False, unique=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("amount > 0", name="ck_withdrawal_requests_positive_amount"),
    )
    op.create_table(
        "withdrawal_events",
        sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column(
            "withdrawal_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("withdrawal_requests.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("event_index", sa.Integer(), nullable=False),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("detail", postgresql.JSONB(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("withdrawal_id", "event_index"),
    )
    op.create_index(
        "ix_withdrawal_events_withdrawal_id", "withdrawal_events", ["withdrawal_id"]
    )
    op.create_table(
        "withdrawal_idempotency",
        sa.Column("operation", sa.Text(), nullable=False),
        sa.Column("idempotency_key", sa.Text(), nullable=False),
        sa.Column(
            "withdrawal_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("withdrawal_requests.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("operation", "idempotency_key"),
    )


def downgrade() -> None:
    op.drop_table("withdrawal_idempotency")
    op.drop_index("ix_withdrawal_events_withdrawal_id", table_name="withdrawal_events")
    op.drop_table("withdrawal_events")
    op.drop_table("withdrawal_requests")
    op.drop_index("ix_funding_rates_exchange_symbol_collected_at", table_name="funding_rates")
    op.drop_table("funding_rates")
