from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import NAMESPACE_URL, uuid4, uuid5

from arbiscope.alerts import AlertHistory, AlertStatus, evaluate_alerts
from arbiscope.models import (
    AlertRule,
    ArbitrageOpportunity,
    CostBreakdown,
)


def _opportunity(*, profit_pct: str, detected_at: datetime) -> ArbitrageOpportunity:
    return ArbitrageOpportunity(
        id=uuid5(NAMESPACE_URL, f"alert-test:{profit_pct}:{detected_at.isoformat()}"),
        symbol="BTC/USDT",
        trade_amount=Decimal(1000),
        buy_exchange="binance",
        sell_exchange="okx",
        strategy_type="TRANSFER",
        buy_vwap=Decimal(100),
        sell_vwap=Decimal(101),
        gross_spread_pct=Decimal("1.0"),
        costs=CostBreakdown(
            buy_fee=Decimal(1),
            sell_fee=Decimal(1),
            slippage=Decimal("0.5"),
            withdrawal=Decimal(0),
            fx=Decimal(0),
            safety_margin=Decimal(1),
        ),
        estimated_profit=Decimal(3),
        estimated_profit_pct=Decimal(profit_pct),
        common_networks=["BTC"],
        fx_rate=None,
        valid=True,
        invalid_reason=None,
        estimated_fields=["buy_fee", "sell_fee"],
        detected_at=detected_at,
    )


def _rule() -> AlertRule:
    return AlertRule(
        id=uuid4(),
        name="BTC spread",
        symbol="BTC/USDT",
        min_profit_pct=Decimal("0.20"),
        min_duration_seconds=10,
        cooldown_seconds=60,
        improvement_threshold_pct=Decimal("0.05"),
        telegram_enabled=True,
        enabled=True,
    )


def test_evaluate_alerts_when_profit_is_below_threshold() -> None:
    # Given: an enabled rule and an opportunity below the configured net-profit threshold.
    now = datetime(2026, 6, 13, 3, 1, tzinfo=UTC)

    # When: alert evaluation runs.
    opportunity = _opportunity(
        profit_pct="0.10",
        detected_at=now - timedelta(seconds=20),
    )
    decisions = evaluate_alerts(
        rules=[_rule()],
        opportunities=[opportunity],
        history=[],
        now=now,
        telegram_enabled=True,
    )

    # Then: no alert is sent.
    assert decisions == []


def test_evaluate_alerts_when_cooldown_is_active_without_improvement() -> None:
    # Given: the same route already sent inside the cooldown window.
    now = datetime(2026, 6, 13, 3, 1, tzinfo=UTC)
    rule = _rule()
    previous = AlertHistory(
        id=uuid4(),
        rule_id=rule.id,
        opportunity_id=uuid4(),
        duplicate_key="BTC/USDT:binance:okx:TRANSFER",
        status=AlertStatus.SENT,
        profit_pct=Decimal("0.21"),
        sent_at=now - timedelta(seconds=20),
        failure_reason=None,
        message="previous",
    )

    # When: the route improves less than the configured threshold.
    opportunity = _opportunity(
        profit_pct="0.23",
        detected_at=now - timedelta(seconds=20),
    )
    decisions = evaluate_alerts(
        rules=[rule],
        opportunities=[opportunity],
        history=[previous],
        now=now,
        telegram_enabled=True,
    )

    # Then: the duplicate is suppressed and recorded.
    assert len(decisions) == 1
    assert decisions[0].status == AlertStatus.SUPPRESSED
    assert decisions[0].failure_reason == "DUPLICATE_SUPPRESSED"


def test_evaluate_alerts_when_profit_improves_enough() -> None:
    # Given: the same route already sent inside cooldown.
    now = datetime(2026, 6, 13, 3, 1, tzinfo=UTC)
    rule = _rule()
    previous = AlertHistory(
        id=uuid4(),
        rule_id=rule.id,
        opportunity_id=uuid4(),
        duplicate_key="BTC/USDT:binance:okx:TRANSFER",
        status=AlertStatus.SENT,
        profit_pct=Decimal("0.21"),
        sent_at=now - timedelta(seconds=20),
        failure_reason=None,
        message="previous",
    )

    # When: the new opportunity exceeds the improvement threshold.
    opportunity = _opportunity(
        profit_pct="0.30",
        detected_at=now - timedelta(seconds=20),
    )
    decisions = evaluate_alerts(
        rules=[rule],
        opportunities=[opportunity],
        history=[previous],
        now=now,
        telegram_enabled=True,
    )

    # Then: a new alert is queued for the Telegram delivery layer.
    assert len(decisions) == 1
    assert decisions[0].status == AlertStatus.PENDING
    assert decisions[0].failure_reason is None
