from datetime import UTC, datetime
from decimal import Decimal
from uuid import uuid4

from arbiscope.alerts import AlertHistory, AlertStatus
from arbiscope.audit import AuditLog
from arbiscope.models import AlertRule
from arbiscope.store import InMemoryStore


def test_store_restores_alert_history_and_append_only_audit_sequence() -> None:
    # Given: a persisted disabled rule, one suppressed history entry, and audit log id 9.
    recorded_at = datetime(2026, 7, 28, 0, 0, tzinfo=UTC)
    rule = AlertRule(
        id=uuid4(),
        name="Restored rule",
        symbol="BTC/USDT",
        min_profit_pct=Decimal("0.70"),
        min_duration_seconds=10,
        cooldown_seconds=300,
        improvement_threshold_pct=Decimal("0.20"),
        telegram_enabled=False,
        enabled=False,
    )
    history = AlertHistory(
        id=uuid4(),
        rule_id=rule.id,
        opportunity_id=uuid4(),
        duplicate_key="BTC/USDT:binance:okx:TRANSFER",
        status=AlertStatus.SUPPRESSED,
        profit_pct=Decimal("0.90"),
        sent_at=None,
        failure_reason="TELEGRAM_DISABLED",
        message="restored",
    )
    audit = AuditLog(
        id=9,
        actor="local-operator",
        actor_role="OPERATOR",
        action="settings.update",
        resource_type="system_settings",
        resource_id="runtime",
        request_id="restore-check",
        before=None,
        after={"market_stale_ms": "3000"},
        created_at=recorded_at,
    )
    store = InMemoryStore()

    # When: application state is restored at startup.
    store.replace_persisted_application_state(
        settings=None,
        alert_rules=[rule],
        alert_history=[history],
        audit_logs=[audit],
    )
    next_audit = store.audit.append(
        action="exchange.update",
        resource_type="exchange",
        resource_id="binance",
        request_id="restore-next",
    )

    # Then: restored rules are available and audit ids continue monotonically.
    assert store.alert_rules() == [rule]
    assert next_audit.id == 10
    assert store.audit.items()[0] == next_audit
