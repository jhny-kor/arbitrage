"""Enforce append-only withdrawal review timelines.

Revision ID: 20260728_05
Revises: 20260728_04
Create Date: 2026-07-28
"""

from collections.abc import Sequence

from alembic import op

revision: str = "20260728_05"
down_revision: str | None = "20260728_04"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        """
        CREATE FUNCTION forbid_withdrawal_event_mutation() RETURNS trigger AS $$
        BEGIN
            RAISE EXCEPTION 'withdrawal_events is append-only';
        END;
        $$ LANGUAGE plpgsql;
        """
    )
    op.execute(
        """
        CREATE TRIGGER withdrawal_events_append_only
        BEFORE UPDATE OR DELETE ON withdrawal_events
        FOR EACH ROW EXECUTE FUNCTION forbid_withdrawal_event_mutation();
        """
    )


def downgrade() -> None:
    op.execute("DROP TRIGGER withdrawal_events_append_only ON withdrawal_events")
    op.execute("DROP FUNCTION forbid_withdrawal_event_mutation()")
