from datetime import UTC, datetime
from decimal import Decimal
from enum import StrEnum
from uuid import UUID, uuid4

from arbiscope.models import AlertRule, ApiModel, ArbitrageOpportunity


class AlertStatus(StrEnum):
    PENDING = "PENDING"
    SENT = "SENT"
    RETRYING = "RETRYING"
    FAILED = "FAILED"
    SUPPRESSED = "SUPPRESSED"


class AlertHistory(ApiModel):
    id: UUID
    rule_id: UUID
    opportunity_id: UUID
    duplicate_key: str
    status: AlertStatus
    profit_pct: Decimal
    sent_at: datetime | None
    failure_reason: str | None
    message: str


def evaluate_alerts(
    *,
    rules: list[AlertRule],
    opportunities: list[ArbitrageOpportunity],
    history: list[AlertHistory],
    now: datetime,
    telegram_enabled: bool,
) -> list[AlertHistory]:
    decisions: list[AlertHistory] = []
    for rule in rules:
        for opportunity in opportunities:
            if not _matches_rule(rule=rule, opportunity=opportunity, now=now):
                continue
            decisions.append(
                _decision_for(
                    rule=rule,
                    opportunity=opportunity,
                    history=history + decisions,
                    now=now,
                    telegram_enabled=telegram_enabled,
                ),
            )
    return decisions


def _matches_rule(*, rule: AlertRule, opportunity: ArbitrageOpportunity, now: datetime) -> bool:
    age_seconds = (now - opportunity.detected_at).total_seconds()
    return (
        rule.enabled
        and opportunity.valid
        and rule.symbol == opportunity.symbol
        and opportunity.estimated_profit_pct >= rule.min_profit_pct
        and age_seconds >= rule.min_duration_seconds
    )


def _decision_for(
    *,
    rule: AlertRule,
    opportunity: ArbitrageOpportunity,
    history: list[AlertHistory],
    now: datetime,
    telegram_enabled: bool,
) -> AlertHistory:
    duplicate_key = _duplicate_key(opportunity)
    previous = _latest_sent(history=history, duplicate_key=duplicate_key)
    if previous is not None and previous.sent_at is not None:
        age_seconds = (now - previous.sent_at).total_seconds()
        improvement = opportunity.estimated_profit_pct - previous.profit_pct
        if age_seconds < rule.cooldown_seconds and improvement < rule.improvement_threshold_pct:
            return _history(
                rule=rule,
                opportunity=opportunity,
                duplicate_key=duplicate_key,
                status=AlertStatus.SUPPRESSED,
                sent_at=None,
                failure_reason="DUPLICATE_SUPPRESSED",
            )
    if not telegram_enabled or not rule.telegram_enabled:
        return _history(
            rule=rule,
            opportunity=opportunity,
            duplicate_key=duplicate_key,
            status=AlertStatus.SUPPRESSED,
            sent_at=None,
            failure_reason="TELEGRAM_DISABLED",
        )
    return _history(
        rule=rule,
        opportunity=opportunity,
        duplicate_key=duplicate_key,
        status=AlertStatus.PENDING,
        sent_at=None,
        failure_reason=None,
    )


def _latest_sent(*, history: list[AlertHistory], duplicate_key: str) -> AlertHistory | None:
    sent = [
        item
        for item in history
        if item.duplicate_key == duplicate_key and item.status == AlertStatus.SENT
    ]
    return max(
        sent,
        key=lambda item: item.sent_at or datetime.min.replace(tzinfo=UTC),
        default=None,
    )


def _history(
    *,
    rule: AlertRule,
    opportunity: ArbitrageOpportunity,
    duplicate_key: str,
    status: AlertStatus,
    sent_at: datetime | None,
    failure_reason: str | None,
) -> AlertHistory:
    return AlertHistory(
        id=uuid4(),
        rule_id=rule.id,
        opportunity_id=opportunity.id,
        duplicate_key=duplicate_key,
        status=status,
        profit_pct=opportunity.estimated_profit_pct,
        sent_at=sent_at,
        failure_reason=failure_reason,
        message=_message(opportunity),
    )


def _duplicate_key(opportunity: ArbitrageOpportunity) -> str:
    return (
        f"{opportunity.symbol}:{opportunity.buy_exchange}:"
        f"{opportunity.sell_exchange}:{opportunity.strategy_type}"
    )


def _message(opportunity: ArbitrageOpportunity) -> str:
    networks = ",".join(opportunity.common_networks) or "none"
    return (
        f"{opportunity.symbol} {opportunity.buy_exchange}->{opportunity.sell_exchange} "
        f"{opportunity.strategy_type} amount={opportunity.trade_amount} "
        f"net={opportunity.estimated_profit_pct}% networks={networks}"
    )
